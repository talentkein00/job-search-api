# Sumble Advanced Job Search API

A REST API that searches job postings in the supplied PostgreSQL database with
nested `AND` / `OR` / `NOT` expressions over `technology`, `job_function` and
`organization`.  

## Run

```bash
docker compose up --build
```

- API: [http://localhost:8000](http://localhost:8000)
- Swagger: [http://localhost:8000/docs](http://localhost:8000/docs)
- Health: [http://localhost:8000/health](http://localhost:8000/health)

The `db` service is the supplied image `nzsne8pttnh8wrpu/p2ckp9ddret2arc2`, used
as-is. The API starts once the database passes its health check. No setup is
needed; to change the password or the database host port, copy `.env.example`
to `.env`.

## Required queries

Measured on the supplied database, unmodified (median of 7 runs):


| Query                                                                             | Jobs |   Time |
| --------------------------------------------------------------------------------- | ---: | -----: |
| A: organization`apple` AND technology `.net`                                      |    3 | 0.13 s |
| B: NOT organization`apple` AND (job_function `statistician` OR technology `psql`) |    3 | 0.22 s |

Ready-to-run commands are in [docs/CURL_EXAMPLES.md](docs/CURL_EXAMPLES.md).

## Endpoints


| Method | Path                  | Purpose                                                             |
| ------ | --------------------- | ------------------------------------------------------------------- |
| GET    | `/`                   | Application information                                             |
| GET    | `/health`             | Checks the application and PostgreSQL (503 if the database is down) |
| POST   | `/api/v1/jobs/search` | Search job postings                                                 |

### Request

```json
{
  "query": {
    "and": [
      {"field": "organization", "operator": "eq", "value": "apple"},
      {"field": "technology", "operator": "eq", "value": ".net"}
    ]
  },
  "limit": 10,
  "offset": 0
}
```

`limit` is 1 to 100 (default 10); `offset` defaults to 0.

A query node is one of:


| Node      | Shape                                                 |
| --------- | ----------------------------------------------------- |
| Condition | `{"field": F, "operator": "eq", "value": "x"}`        |
| Condition | `{"field": F, "operator": "in", "value": ["x", "y"]}` |
| AND       | `{"and": [node, ...]}`                                |
| OR        | `{"or": [node, ...]}`                                 |
| NOT       | `{"not": node}`                                       |

`F` is `technology`, `job_function` or `organization`. Nodes nest up to 10 levels.

- Values match a record's slug or name, ignoring case. The database stores
  ".NET" with slug `net`, so `.net` has to match the name.
- `technology = python AND technology = sql` returns jobs that list both.
- An empty `and` matches every job; an empty `or` matches none.

### Response

```json
{
  "total": 1,
  "limit": 10,
  "offset": 0,
  "jobs": [
    {
      "id": 371692,
      "job_title": "Senior Statistician, Amazon Incubator",
      "location": "Seattle, WA",
      "organization": "Amazon",
      "datetime_pulled": "2022-07-29T00:50:39.404286+00:00",
      "technologies": ["C++", "MXNet", "Python", "R", "Scala", "TensorFlow", "Torch"],
      "job_functions": ["Statistician"]
    }
  ]
}
```

`total` counts all matches, not just the page. Jobs are ordered newest first.

### Errors


| Status | When                                                                                                       |
| ------ | ---------------------------------------------------------------------------------------------------------- |
| 422    | Invalid JSON, unsupported field or operator, invalid structure, more than 10 levels, bad`limit` / `offset` |
| 503    | PostgreSQL is unreachable                                                                                  |

## How it works

```text
app/main.py        FastAPI app and the three endpoints
app/search.py      Pydantic query schema, recursive query builder, search
app/database.py    Engine (from PG* environment variables) and table definitions
tests/test_api.py  Tests against the real database
docs/              Database analysis and curl examples
```

1. Pydantic validates the JSON into a tree of `Condition`, `And`, `Or`, `Not`.
2. `build_filter` walks the tree recursively and returns one SQLAlchemy
   expression. Each condition is a subquery test on a job post, for example:

   ```sql
   job_posts.id IN (SELECT job_post_id FROM job_posts_tech
                     WHERE tech_id IN (SELECT id FROM tech
                                        WHERE lower(slug) IN (:v) OR lower(name) IN (:v)))
   ```

   Nothing is joined into the main query, so jobs are never duplicated and the
   conditions combine under any nesting. Values are always bound parameters, and
   fields are limited to the three in the schema.
3. `search_jobs` runs a count, fetches one page, then loads titles,
   organizations, technologies and job functions for that page only.

The supplied database has no indexes and no statistics. Two details keep it fast
anyway; both are explained in [docs/DATABASE_ANALYSIS.md](docs/DATABASE_ANALYSIS.md):
the filter runs in a `MATERIALIZED` CTE, and the connection sets `work_mem=64MB`.
The database itself is not modified.

## Tests

With the stack running:

```bash
docker compose exec api python -m pytest tests
```

26 test cases against the real database: each field, AND, OR, NOT, nested
expressions, repeated fields, IN, empty groups, both required queries, paging,
invalid requests, nesting depth, and database connection failure. They use only
values the assessment names (apple, amazon, python, sql, .net, psql,
statistician) and check results against plain SQL counts and set identities.

## Troubleshooting


| Symptom                            | Fix                                                                   |
| ---------------------------------- | --------------------------------------------------------------------- |
| Port 5432 already in use           | Set`DB_HOST_PORT=5433` in `.env`                                      |
| `/health` returns 503              | The database is not up:`docker compose ps`, `docker compose logs db`  |
| `curl` rejects the JSON on Windows | See the Windows note in[docs/CURL_EXAMPLES.md](docs/CURL_EXAMPLES.md) |
