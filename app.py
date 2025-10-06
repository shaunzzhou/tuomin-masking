"""FastAPI application entrypoint."""

from src.bootstrap import create_app

app = create_app()

__all__ = ["app", "create_app"]
