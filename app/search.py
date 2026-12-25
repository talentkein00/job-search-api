"""Query schema, the recursive query builder, and the search itself."""

from collections import defaultdict
from typing import Literal, Union

from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import and_, false, func, not_, or_, select, true

from app.database import (
    job_functions,
    job_posts,
    job_posts_details,
    job_posts_job_functions,
    job_posts_tech,
    organizations,
    tech,
)

MAX_DEPTH = 10


# --- request schema ----------------------------------------------------------


class Node(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Condition(Node):
    field: Literal["technology", "job_function", "organization"]
    operator: Literal["eq", "in"]
    value: str | list[str]

    @model_validator(mode="after")
    def check_value(self):
        if (self.operator == "in") != isinstance(self.value, list):
            raise ValueError("'eq' needs a string value, 'in' needs a list of strings")
        return self


class And(Node):
    and_: list["Query"] = Field(alias="and")


class Or(Node):
    or_: list["Query"] = Field(alias="or")


class Not(Node):
    not_: "Query" = Field(alias="not")


Query = Union[Condition, And, Or, Not]


def depth(node: Query) -> int:
    if isinstance(node, Condition):
        return 1
    if isinstance(node, Not):
        return 1 + depth(node.not_)
    children = node.and_ if isinstance(node, And) else node.or_
    return 1 + max(map(depth, children), default=0)


class SearchRequest(BaseModel):
    query: Query
    limit: int = Field(10, ge=1, le=100)
    offset: int = Field(0, ge=0)

    @model_validator(mode="after")
    def check_depth(self):
        if depth(self.query) > MAX_DEPTH:
            raise ValueError(f"query is nested deeper than {MAX_DEPTH} levels")
        return self


# --- query builder -----------------------------------------------------------

# field -> (lookup table, junction table, junction column pointing at the lookup)
FIELDS = {
    "organization": (organizations, None, None),
    "technology": (tech, job_posts_tech, "tech_id"),
    "job_function": (job_functions, job_posts_job_functions, "job_function_id"),
}


def build_filter(node: Query):
    """Turn a query tree into one SQLAlchemy WHERE expression, recursively."""
    if isinstance(node, And):  # empty AND matches everything
        return and_(true(), *[build_filter(child) for child in node.and_])
    if isinstance(node, Or):  # empty OR matches nothing
        return or_(false(), *[build_filter(child) for child in node.or_])
    if isinstance(node, Not):
        return not_(build_filter(node.not_))

    # Condition: values match a slug or a name, ignoring case (".net" is stored as ".NET").
    lookup, link, link_column = FIELDS[node.field]
    values = node.value if isinstance(node.value, list) else [node.value]
    values = [value.strip().lower() for value in values]
    ids = select(lookup.c.id).where(
        or_(func.lower(lookup.c.slug).in_(values), func.lower(lookup.c.name).in_(values))
    )
    if link is None:
        return job_posts.c.organization_id.in_(ids)
    # A subquery instead of a join: no duplicate jobs, and two technology
    # conditions under AND are two separate tests that must both pass.
    return job_posts.c.id.in_(select(link.c.job_post_id).where(link.c[link_column].in_(ids)))


# --- search ------------------------------------------------------------------


def search_jobs(conn, request: SearchRequest) -> dict:
    where = build_filter(request.query)
    total = conn.execute(select(func.count()).select_from(job_posts).where(where)).scalar_one()

    # MATERIALIZED keeps LIMIT out of the filter's plan. Without it PostgreSQL
    # picks nested loops on these unindexed tables and deep offsets time out.
    matched = (
        select(job_posts.c.id, job_posts.c.organization_id, job_posts.c.datetime_pulled)
        .where(where)
        .cte("matched")
        .prefix_with("MATERIALIZED")
    )
    page = conn.execute(
        select(matched)
        .order_by(matched.c.datetime_pulled.desc(), matched.c.id.desc())
        .limit(request.limit)
        .offset(request.offset)
    ).all()

    ids = [row.id for row in page]
    details = {
        row.id: row
        for row in conn.execute(select(job_posts_details).where(job_posts_details.c.id.in_(ids)))
    }
    org_names = dict(conn.execute(select(organizations.c.id, organizations.c.name)).all())
    technologies = related_names(conn, ids, job_posts_tech, "tech_id", tech)
    functions = related_names(conn, ids, job_posts_job_functions, "job_function_id", job_functions)

    jobs = [
        {
            "id": row.id,
            "job_title": details[row.id].job_title,
            "location": details[row.id].location,
            "organization": org_names.get(row.organization_id),
            "datetime_pulled": row.datetime_pulled,
            "technologies": technologies[row.id],
            "job_functions": functions[row.id],
        }
        for row in page
    ]
    return {"total": total, "limit": request.limit, "offset": request.offset, "jobs": jobs}


def related_names(conn, job_ids, link, link_column, lookup) -> dict[int, list[str]]:
    """Names of the technologies / job functions of a page of jobs, in one query."""
    rows = conn.execute(
        select(link.c.job_post_id, lookup.c.name)
        .select_from(link.join(lookup, lookup.c.id == link.c[link_column]))
        .where(link.c.job_post_id.in_(job_ids))
        .order_by(lookup.c.name)
    )
    names = defaultdict(list)
    for job_id, name in rows:
        names[job_id].append(name)
    return names
