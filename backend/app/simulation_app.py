"""Opt-in API entry point. Importing app.main alone keeps the team's app unchanged."""

from pathlib import Path

from fastapi.staticfiles import StaticFiles

from app.api.routes import router as api_router
from app.main import app
from app.simulation.editor_api import router as editor_router
from app.simulation.web_api import router as web_router

app.include_router(api_router)
app.include_router(editor_router)
app.include_router(web_router)
app.mount(
    "/editor",
    StaticFiles(directory=Path(__file__).parent / "simulation" / "editor", html=True),
    name="simulation-editor",
)
