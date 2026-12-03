"""Vercel entry point for the signed-in planner and compiled React UI."""

from pathlib import Path

from fastapi.staticfiles import StaticFiles

from planner.api import app

app.mount("/", StaticFiles(directory=Path(__file__).parent / "frontend" / "dist", html=True, check_dir=False),
          name="frontend")
