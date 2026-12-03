"""Vercel entry point for the planner and compiled React UI."""

from pathlib import Path

from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from planner.api import app

frontend = Path(__file__).parent / "frontend" / "dist"


@app.get("/", include_in_schema=False)
def planner_page():
    # A cached HTML shell can point to JavaScript removed by the next deploy.
    return FileResponse(frontend / "index.html", headers={"Cache-Control": "no-store"})


app.mount("/", StaticFiles(directory=frontend, html=True, check_dir=False), name="frontend")
