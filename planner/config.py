import os
from pathlib import Path

from dotenv import load_dotenv


DEFAULT_MODEL = "gpt-4.1-mini"
DEFAULT_DB = ".planner/planner.sqlite3"
DEFAULT_TRACE_DIR = "traces"


def load_settings():
    load_dotenv(dotenv_path=Path(os.getenv("PLANNER_ENV_FILE", ".env")), override=False)
    if not os.getenv("OPENAI_API_KEY") and os.getenv("OPENAI_KEY"):
        os.environ["OPENAI_API_KEY"] = os.environ["OPENAI_KEY"]
