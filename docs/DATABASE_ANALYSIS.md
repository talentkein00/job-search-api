# Database analysis

Read from the supplied image `nzsne8pttnh8wrpu/p2ckp9ddret2arc2` with `psql` and
`EXPLAIN ANALYZE`. Timings are from one development machine.

## Summary

- PostgreSQL 14.11, database `sumble_data` (48 MB), schema `public`, 7 tables.
- Organization is a foreign key on the job post. Technologies and job functions
  are many-to-many through junction tables.
- There are no primary keys, foreign keys, indexes or planner statistics.
- The data is stored inside the image at `/data`, so Compose mounts no volume on
  the database (a volume there would replace it with an empty database).

## Tables

| Table | Rows | Columns |
| --- | ---: | --- |
| `job_posts` | 89,397 | `id`, `organization_id`, `country_id`, `datetime_pulled`, `technologies` (text), `job_functions` (text) |
| `job_posts_details` | 89,397 | `id`, `job_title`, `location` |
| `organizations` | 5 | `id`, `slug`, `name`, and 15 descriptive columns |
| `tech` | 9,413 | `id`, `slug`, `name` |
| `job_functions` | 170 | `id`, `name`, `slug`, `total_mentions` |
| `job_posts_tech` | 405,050 | `job_post_id`, `tech_id` |
| `job_posts_job_functions` | 80,811 | `job_post_id`, `job_function_id` |

Ids are `bigint`, names are `text`, `datetime_pulled` is `timestamptz`.

`job_posts.technologies` and `job_posts.job_functions` are Python-dict strings
such as `{'10': 1, '399': 1}`. They repeat the junction tables exactly (checked
for all posts), so the API ignores them.

## Relationships

No foreign keys are declared. These are inferred from the column names and
confirmed: every reference resolves, and there are no duplicate junction pairs.

```mermaid
erDiagram
    organizations ||--o{ job_posts : "organization_id"
    job_posts ||--|| job_posts_details : "id"
    job_posts ||--o{ job_posts_tech : "job_post_id"
    tech ||--o{ job_posts_tech : "tech_id"
    job_posts ||--o{ job_posts_job_functions : "job_post_id"
    job_functions ||--o{ job_posts_job_functions : "job_function_id"
```

| Field | Per job post |
| --- | --- |
| organization | Exactly one |
| technology | 0 to 75 (31,663 posts have none) |
| job_function | 0 or 1 (8,586 posts have none) |

## Sample records

`organizations`:

| id | slug | name | job posts |
| ---: | --- | --- | ---: |
| 1 | `amazon` | Amazon | 38,186 |
| 64 | `jpmorgan-chase` | JPMorgan Chase | 20,851 |
| 2 | `Lockheed-Martin` | Lockheed Martin | 13,699 |
| 5 | `apple` | Apple | 13,330 |
| 27 | `Accenture` | Accenture | 3,331 |

`job_posts` with its `job_posts_details` row:

| id | organization_id | datetime_pulled | job_title | location |
| ---: | ---: | --- | --- | --- |
| 371692 | 1 | 2022-07-29 00:50:39+00 | Senior Statistician, Amazon Incubator | Seattle, WA |

Lookup rows used by the assessment queries:

| Table | id | slug | name |
| --- | ---: | --- | --- |
| tech | 26 | `net` | .NET |
| tech | 2408 | `psql` | PSQL |
| tech | 2 | `python` | Python |
| job_functions | 17 | `statistician` | Statistician |

**Matching.** `.net` matches no slug; it only matches the name `.NET` when case
is ignored. Organization slugs are mixed case (`Lockheed-Martin`). So a value is
compared with both `slug` and `name`, ignoring case. Slugs and names are unique,
so a value identifies at most one record.

## Query strategy

Each condition is a subquery test on a `job_posts` row:

```sql
-- organization
job_posts.organization_id IN (SELECT id FROM organizations WHERE ...)

-- technology (job_function has the same shape)
job_posts.id IN (SELECT job_post_id FROM job_posts_tech
                  WHERE tech_id IN (SELECT id FROM tech WHERE ...))
```

The query builder combines these recursively with `AND`, `OR` and `NOT`.

- Nothing is joined into the main query, so a job never appears twice.
- `technology = python AND technology = sql` is two separate tests, so both must
  hold. A join with `tech IN (python, sql)` would have meant "either".
- `NOT technology = X` also returns jobs that list no technology.
- The subqueries do not reference the outer row, so PostgreSQL evaluates each
  once and hashes it. Without indexes, the alternative is to rescan a
  405,050-row table for every job post.

## Performance considerations

Complete search through the API, median of 7 runs, no database changes:

| Query | Matches | Time |
| --- | ---: | ---: |
| A: apple AND .net | 3 | 0.13 s |
| B: NOT apple AND (statistician OR psql) | 3 | 0.22 s |
| python AND sql AND amazon | 2,725 | 0.20 s |
| NOT apple | 76,067 | 0.10 s |
| NOT technology IN (100 values) | 35,629 | 0.30 s |
| Every job, `limit 100, offset 89000` | 89,397 | 0.28 s |

Query A must finish within 30 seconds. Two things were needed to get these numbers:

1. **Filter in a `MATERIALIZED` CTE.** With `LIMIT` applied directly to the
   filtered query, the planner (which has no statistics) chose nested loops.
   Query A took 0.7 s, and a deep offset did not finish in 25 s. The CTE is
   planned without the `LIMIT` and uses hash joins.
2. **`work_mem=64MB` on the connection.** With the 4 MB default, PostgreSQL would
   not hash larger subqueries, and `NOT technology IN (100 values)` did not
   finish in 60 s. This is a session setting and changes nothing in the database.

Other choices:

- One count query, one page query, then one query each for details,
  organizations, technologies and job functions of the page. No N+1.
- SQLAlchemy Core, not the ORM: the tables have no primary keys, and rows are
  only read.
- **No indexes were added.** I tried six indexes plus `ANALYZE` on a throwaway
  copy: typical queries became 1.3 to 2 times faster, which is not needed at this
  data size, so the supplied database is left untouched.
