from __future__ import annotations

from pathlib import Path
from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.core.registry import registry

# Import tool modules so they self-register into `registry`
from app.tools import compare_columns as _compare_columns  # noqa: F401
from app.tools import match_analytes as _match_analytes  # noqa: F401

BASE_DIR = Path(__file__).resolve().parent
STATIC_DIR = BASE_DIR / "static"

app = FastAPI(
    title="fq-import-tools",
    description="Conjunto modular de herramientas para trabajar con datos pegados desde Excel.",
    version="0.1.0",
)

for router in registry.routers:
    app.include_router(router)


@app.get("/api/tools")
def list_tools() -> dict[str, list[dict[str, str]]]:
    return {"tools": [tool.to_dict() for tool in registry.tools]}


app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


@app.get("/")
def serve_index() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")
