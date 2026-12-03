"""Loopback-only test UI using a separate SQLite database."""

import argparse
from ipaddress import ip_address
from pathlib import Path
from uuid import UUID

from fastapi import Request
from fastapi.responses import PlainTextResponse
from fastapi.staticfiles import StaticFiles
import uvicorn

from .api import create_app, identity
from .chat import ChatRouter
from .config import DEFAULT_TRACE_DIR


LOCAL_WEB_USER = UUID("4d85dd89-6441-4340-a9ce-b396d14b59c7")


def main():
    parser = argparse.ArgumentParser(description="Run the React test UI on localhost.")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--db", default=".planner/web-test.sqlite3", help="Use a separate local SQLite database.")
    parser.add_argument("--live-catalog", action="store_true", help="Use live Columbia and CULPA sources.")
    parser.add_argument("--openai-chat", action="store_true", help="Enable OpenAI for submitted chat messages.")
    args = parser.parse_args()
    app = create_app(
        db_path=args.db,
        trace_dir=DEFAULT_TRACE_DIR,
        live=args.live_catalog,
        router=ChatRouter() if args.openai_chat else ChatRouter(model=""),
    )
    app.dependency_overrides[identity] = lambda: LOCAL_WEB_USER
    allowed_origins = {
        f"http://{host}:{port}" for host in ("127.0.0.1", "localhost") for port in (args.port, 5173)
    }

    @app.middleware("http")
    async def only_local(request: Request, call_next):
        if (request.client is None or not ip_address(request.client.host).is_loopback
                or request.url.hostname not in {"127.0.0.1", "localhost"}):
            return PlainTextResponse("Local test server only.", status_code=403)
        origin = request.headers.get("origin")
        if origin and origin not in allowed_origins:
            return PlainTextResponse("Origin not allowed.", status_code=403)
        if request.url.path.startswith(("/v1/gmail/", "/v1/calendar/", "/v1/email-drafts")):
            return PlainTextResponse("Google integrations require normal sign-in.", status_code=403)
        return await call_next(request)

    dist = Path(__file__).resolve().parents[1] / "frontend" / "dist"
    if dist.is_dir():
        app.mount("/", StaticFiles(directory=dist, html=True), name="frontend")

    uvicorn.run(app, host="127.0.0.1", port=args.port, proxy_headers=False)


if __name__ == "__main__":
    main()
