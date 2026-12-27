"""Serve the built React site and FastAPI together for local review."""

from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.simulation_app import app as backend

dist = Path(__file__).resolve().parents[2] / "frontend" / "simulation" / "dist"
if not (dist / "index.html").is_file():
    raise RuntimeError("Run node simulation/build.mjs inside frontend first.")

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)


@app.get("/")
def website():
    return FileResponse(dist / "index.html")


@app.get("/favicon.svg")
def favicon():
    return FileResponse(dist / "favicon.svg")


app.mount("/assets", StaticFiles(directory=dist / "assets"), name="assets")
app.mount("/", backend)


if __name__ == "__main__":
    import json
    import urllib.request
    import webbrowser
    from threading import Timer

    import uvicorn

    url = "http://127.0.0.1:8017"
    try:
        with urllib.request.urlopen(url + "/api/v1/health", timeout=1) as response:
            running = json.load(response).get("service") == "forksight-api"
    except (OSError, ValueError):
        running = False
    if running:
        webbrowser.open(url + "/#/templates")
    else:
        Timer(1, webbrowser.open, args=[url + "/#/templates"]).start()
        uvicorn.run(app, host="127.0.0.1", port=8017)
