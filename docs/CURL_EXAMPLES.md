# Curl examples

Run these against the stack started with `docker compose up --build`. The totals
shown are the real results from the supplied database.

The commands use single quotes (bash, zsh, Git Bash). For PowerShell or
`cmd.exe`, see [Windows](#windows).

## Query A: organization apple AND technology .net

Returns 3 jobs.

```bash
curl -X POST http://localhost:8000/api/v1/jobs/search \
  -H "Content-Type: application/json" \
  -d '{
    "query": {
      "and": [
        {"field": "organization", "operator": "eq", "value": "apple"},
        {"field": "technology", "operator": "eq", "value": ".net"}
      ]
    },
    "limit": 10,
    "offset": 0
  }'
```

Add `-s -w '\n%{time_total}s\n'` to see the response time.

## Query B: NOT organization apple AND (job_function statistician OR technology psql)

Returns 3 jobs, none at Apple. `not` wraps only the organization condition.

```bash
curl -X POST http://localhost:8000/api/v1/jobs/search \
  -H "Content-Type: application/json" \
  -d '{
    "query": {
      "and": [
        {"not": {"field": "organization", "operator": "eq", "value": "apple"}},
        {
          "or": [
            {"field": "job_function", "operator": "eq", "value": "statistician"},
            {"field": "technology", "operator": "eq", "value": "psql"}
          ]
        }
      ]
    },
    "limit": 10,
    "offset": 0
  }'
```

## Info and health

```bash
curl http://localhost:8000/
curl http://localhost:8000/health
```

## Single condition

Jobs at Apple (13,330):

```bash
curl -X POST http://localhost:8000/api/v1/jobs/search \
  -H "Content-Type: application/json" \
  -d '{"query": {"field": "organization", "operator": "eq", "value": "apple"}, "limit": 5}'
```

## AND

Jobs at Amazon that list both Python and SQL (2,725):

```bash
curl -X POST http://localhost:8000/api/v1/jobs/search \
  -H "Content-Type: application/json" \
  -d '{
    "query": {
      "and": [
        {"field": "technology", "operator": "eq", "value": "python"},
        {"field": "technology", "operator": "eq", "value": "sql"},
        {"field": "organization", "operator": "eq", "value": "amazon"}
      ]
    },
    "limit": 5
  }'
```

## OR

Jobs at Accenture or mentioning PSQL (3,332):

```bash
curl -X POST http://localhost:8000/api/v1/jobs/search \
  -H "Content-Type: application/json" \
  -d '{
    "query": {
      "or": [
        {"field": "organization", "operator": "eq", "value": "accenture"},
        {"field": "technology", "operator": "eq", "value": "psql"}
      ]
    },
    "limit": 5
  }'
```

## NOT

Every job not at Apple (76,067):

```bash
curl -X POST http://localhost:8000/api/v1/jobs/search \
  -H "Content-Type: application/json" \
  -d '{"query": {"not": {"field": "organization", "operator": "eq", "value": "apple"}}, "limit": 5}'
```

## IN

Jobs at Apple or Amazon that list any of three technologies (18,517):

```bash
curl -X POST http://localhost:8000/api/v1/jobs/search \
  -H "Content-Type: application/json" \
  -d '{
    "query": {
      "and": [
        {"field": "organization", "operator": "in", "value": ["apple", "amazon"]},
        {"field": "technology", "operator": "in", "value": ["python", "sql", "psql"]}
      ]
    },
    "limit": 5
  }'
```

## Nested

Python jobs that are neither at Amazon nor mention SQL (10,270):

```bash
curl -X POST http://localhost:8000/api/v1/jobs/search \
  -H "Content-Type: application/json" \
  -d '{
    "query": {
      "and": [
        {"field": "technology", "operator": "eq", "value": "python"},
        {
          "not": {
            "or": [
              {"field": "organization", "operator": "eq", "value": "amazon"},
              {"field": "technology", "operator": "eq", "value": "sql"}
            ]
          }
        }
      ]
    },
    "limit": 5,
    "offset": 5
  }'
```

## Invalid request

An unsupported field returns HTTP 422:

```bash
curl -i -X POST http://localhost:8000/api/v1/jobs/search \
  -H "Content-Type: application/json" \
  -d '{"query": {"field": "salary", "operator": "eq", "value": "100"}}'
```

## Windows

PowerShell and `cmd.exe` do not pass single-quoted JSON to `curl` intact. Save
the JSON body to a file and send the file. In PowerShell use `curl.exe`:

```powershell
curl.exe -X POST http://localhost:8000/api/v1/jobs/search -H "Content-Type: application/json" --data-binary "@query_a.json"
```

Swagger UI at <http://localhost:8000/docs> works on any system.
