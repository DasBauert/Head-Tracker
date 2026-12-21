"""FastAPI app: python -m ps3eye serve [--fake] runs it with uvicorn."""

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from ..common.settings_store import NoActiveSetup
from ..setups import SetupError
from .routers import (
    calibration, cameras, demo, dual_tools, events, screens, sessions, settings, setups, status, system, tools,
)
from .state import AppState

# Electron renderer: in dev mode from the Vite server (localhost:<port>), when built
# from file:// (origin "null"). The backend only listens on 127.0.0.1.
ALLOWED_ORIGINS = r"^(https?://(localhost|127\.0\.0\.1)(:\d+)?|null)$"


def create_app(state: AppState | None = None) -> FastAPI:
    state = state or AppState.create()

    @asynccontextmanager
    async def lifespan(_app):
        yield
        state.sessions.shutdown()  # release the cameras, close log files
        state.udp_monitor.stop()

    app = FastAPI(title="Head Tracker", version="0.1.0", lifespan=lifespan)
    app.state.ps3eye = state
    app.add_middleware(
        CORSMiddleware, allow_origin_regex=ALLOWED_ORIGINS, allow_methods=["*"], allow_headers=["*"],
    )
    # Without an active setup nothing can be saved -> 409, invalid setup input -> 422
    @app.exception_handler(NoActiveSetup)
    async def _no_setup(_request, exc):
        return JSONResponse(status_code=409, content={"detail": str(exc)})

    @app.exception_handler(SetupError)
    async def _setup_error(_request, exc):
        return JSONResponse(status_code=422, content={"detail": str(exc)})

    for module in (system, cameras, settings, calibration, sessions, dual_tools, tools, demo, status, setups, screens,
                   events):
        app.include_router(module.router)
    return app
