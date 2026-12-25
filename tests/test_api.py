"""API tests. They run against the real assessment database (see README)."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from app import database
from app.main import app

client = TestClient(app)
URL = "/api/v1/jobs/search"


def eq(field, value):
    return {"field": field, "operator": "eq", "value": value}


def search(query, **paging):
    response = client.post(URL, json={"query": query, **paging})
    assert response.status_code == 200, response.text
    return response.json()


def total(query):
    return search(query)["total"]


def sql_count(sql):
    with database.engine.connect() as conn:
        return conn.execute(text(sql)).scalar_one()


ALL_JOBS = "SELECT count(*) FROM job_posts"
APPLE = eq("organization", "apple")
AMAZON = eq("organization", "amazon")
PYTHON = eq("technology", "python")
SQL = eq("technology", "sql")
STATISTICIAN = eq("job_function", "statistician")
PSQL = eq("technology", "psql")


def test_health():
    assert client.get("/").status_code == 200
    assert client.get("/health").json() == {"status": "ok", "database": "ok"}


# --- single fields -----------------------------------------------------------


def test_organization():
    body = search(APPLE)
    assert body["total"] == sql_count(
        "SELECT count(*) FROM job_posts p JOIN organizations o ON o.id = p.organization_id"
        " WHERE o.slug = 'apple'"
    )
    assert all(job["organization"] == "Apple" for job in body["jobs"])


def test_technology():
    body = search(PYTHON)
    assert body["total"] == sql_count(
        "SELECT count(DISTINCT j.job_post_id) FROM job_posts_tech j JOIN tech t ON t.id = j.tech_id"
        " WHERE t.slug = 'python'"
    )
    assert all("Python" in job["technologies"] for job in body["jobs"])


def test_job_function():
    body = search(STATISTICIAN)
    assert body["total"] == sql_count(
        "SELECT count(DISTINCT j.job_post_id) FROM job_posts_job_functions j"
        " JOIN job_functions f ON f.id = j.job_function_id WHERE f.slug = 'statistician'"
    )
    assert body["total"] > 0
    assert all("Statistician" in job["job_functions"] for job in body["jobs"])


# --- logical operators -------------------------------------------------------


def test_and():
    body = search({"and": [AMAZON, PYTHON]})
    assert 0 < body["total"] < total(PYTHON)
    for job in body["jobs"]:
        assert job["organization"] == "Amazon" and "Python" in job["technologies"]


def test_or():
    # |A or B| = |A| + |B| - |A and B|
    both = total({"and": [AMAZON, PYTHON]})
    assert total({"or": [AMAZON, PYTHON]}) == total(AMAZON) + total(PYTHON) - both


def test_not():
    body = search({"not": APPLE}, limit=100)
    assert body["total"] == sql_count(ALL_JOBS) - total(APPLE)
    assert all(job["organization"] != "Apple" for job in body["jobs"])


def test_nested_and_or():
    query = {"and": [{"or": [APPLE, AMAZON]}, {"or": [PYTHON, SQL]}]}
    by_org = [total({"and": [org, {"or": [PYTHON, SQL]}]}) for org in (APPLE, AMAZON)]
    assert total(query) == sum(by_org) > 0


def test_nested_not_or():
    # De Morgan: NOT (A or B) == NOT A and NOT B
    negated = total({"not": {"or": [APPLE, PYTHON]}})
    assert negated == total({"and": [{"not": APPLE}, {"not": PYTHON}]})
    assert negated == sql_count(ALL_JOBS) - total({"or": [APPLE, PYTHON]})


def test_multiple_technologies_must_all_match():
    body = search({"and": [PYTHON, SQL]}, limit=50)
    assert 0 < body["total"] < min(total(PYTHON), total(SQL))
    for job in body["jobs"]:
        assert "Python" in job["technologies"] and "SQL" in job["technologies"]


def test_multiple_organizations():
    assert total({"or": [APPLE, AMAZON]}) == total(APPLE) + total(AMAZON)
    assert total({"and": [APPLE, AMAZON]}) == 0  # a job has one organization


def test_in_operator():
    query = {"field": "technology", "operator": "in", "value": ["python", "sql"]}
    assert total(query) == total({"or": [PYTHON, SQL]})


def test_empty_expressions():
    assert total({"and": []}) == sql_count(ALL_JOBS)
    assert total({"or": []}) == 0


# --- the two required assessment queries -------------------------------------


def test_query_a_apple_and_dotnet():
    body = search({"and": [APPLE, eq("technology", ".net")]})
    assert body["total"] > 0
    for job in body["jobs"]:
        assert job["organization"] == "Apple" and ".NET" in job["technologies"]


def test_query_b_not_applies_only_to_organization():
    body = search({"and": [{"not": APPLE}, {"or": [STATISTICIAN, PSQL]}]}, limit=100)
    assert body["total"] > 0
    for job in body["jobs"]:
        assert job["organization"] != "Apple"
        assert "Statistician" in job["job_functions"] or "PSQL" in job["technologies"]


# --- paging ------------------------------------------------------------------


def test_limit_and_offset():
    whole = search(PYTHON, limit=20)["jobs"]
    assert len(whole) == 20
    pages = search(PYTHON, limit=10)["jobs"] + search(PYTHON, limit=10, offset=10)["jobs"]
    assert pages == whole


# --- invalid requests --------------------------------------------------------


@pytest.mark.parametrize(
    "body",
    [
        {"query": eq("salary", "100")},  # unsupported field
        {"query": {"field": "technology", "operator": "like", "value": "py"}},  # unsupported operator
        {"query": {"xor": [PYTHON]}},  # invalid structure
        {"query": {"and": PYTHON}},
        {"query": {"field": "technology", "operator": "in", "value": "python"}},
        {},
        {"query": PYTHON, "limit": 0},
        {"query": PYTHON, "offset": -1},
    ],
)
def test_invalid_requests(body):
    assert client.post(URL, json=body).status_code == 422


def test_maximum_nesting_depth():
    query = PYTHON
    for _ in range(9):
        query = {"not": query}
    assert client.post(URL, json={"query": query}).status_code == 200  # depth 10
    assert client.post(URL, json={"query": {"not": query}}).status_code == 422  # depth 11


def test_database_connection_failure(monkeypatch):
    broken = create_engine("postgresql+psycopg://x:x@127.0.0.1:1/x", connect_args={"connect_timeout": 2})
    monkeypatch.setattr(database, "engine", broken)
    assert client.get("/health").status_code == 503
    assert client.post(URL, json={"query": APPLE}).status_code == 503
