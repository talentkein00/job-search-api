"""Sumble advanced job search API."""

from fastapi import FastAPI
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import OperationalError

from app import database
from app.search import SearchRequest, search_jobs

app = FastAPI(title="Sumble Advanced Job Search API", version="1.0.0")


@app.exception_handler(OperationalError)
def database_unavailable(request, exc):
    return JSONResponse(status_code=503, content={"detail": "Database unavailable"})


@app.get("/")
def root():
    return {"name": app.title, "version": app.version, "docs": "/docs"}


@app.get("/health")
def health():
    with database.engine.connect() as conn:
        conn.execute(text("SELECT 1"))
    return {"status": "ok", "database": "ok"}


@app.post("/api/v1/jobs/search")
def search(request: SearchRequest):
    """Search job postings with a nested AND / OR / NOT expression."""
    with database.engine.connect() as conn:
        return search_jobs(conn, request)
