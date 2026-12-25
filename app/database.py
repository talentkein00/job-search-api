"""Database engine and the tables of the supplied sumble_data database."""

import os

from sqlalchemy import URL, column, create_engine, table

engine = create_engine(
    URL.create(
        "postgresql+psycopg",
        username=os.environ.get("PGUSER", "postgres"),
        password=os.environ.get("PGPASSWORD"),
        host=os.environ.get("PGHOST", "127.0.0.1"),
        port=int(os.environ.get("PGPORT", "5432")),
        database=os.environ.get("PGDATABASE", "sumble_data"),
    ),
    pool_pre_ping=True,
    # The database has no indexes or statistics. With the default 4MB work_mem
    # PostgreSQL refuses to hash large subqueries and some searches take minutes.
    connect_args={"connect_timeout": 5, "options": "-c work_mem=64MB"},
)

job_posts = table("job_posts", column("id"), column("organization_id"), column("datetime_pulled"))
job_posts_details = table("job_posts_details", column("id"), column("job_title"), column("location"))
organizations = table("organizations", column("id"), column("slug"), column("name"))
tech = table("tech", column("id"), column("slug"), column("name"))
job_functions = table("job_functions", column("id"), column("slug"), column("name"))
job_posts_tech = table("job_posts_tech", column("job_post_id"), column("tech_id"))
job_posts_job_functions = table(
    "job_posts_job_functions", column("job_post_id"), column("job_function_id")
)
