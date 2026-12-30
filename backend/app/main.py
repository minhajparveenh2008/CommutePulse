import asyncio
from contextlib import asynccontextmanager
import logging
import sys
from pathlib import Path
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware

BASE_DIR = Path(__file__).resolve().parents[2]
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from app.api.email_routes import router as email_router  # noqa: E402
from app.api.map_routes import router as map_router  # noqa: E402
from app.api.routes import router as api_router  # noqa: E402
from app.api.xray_routes import router as xray_router  # noqa: E402
from app.core.config import get_settings  # noqa: E402
from app.database.init_db import init_db  # noqa: E402
from app.services.map_service import prepare_maps  # noqa: E402
from app.services.trip_emails import run_pre_trip_emails  # noqa: E402
from data_pipeline.schedulers.refresh_scheduler import run_periodic_refresh  # noqa: E402

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("commutepulse")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    settings = get_settings()
    # Ensure DB schema & cached/real data exist without blocking offline tests
    init_db(force_reimport=False, prefer_live=False)

    stop_event = asyncio.Event()
    background: list[asyncio.Task] = []
    if settings.enable_background_scheduler:
        background = [
            asyncio.create_task(run_periodic_refresh(stop_event)),
            asyncio.create_task(run_pre_trip_emails(stop_event)),
            asyncio.create_task(asyncio.to_thread(prepare_maps)),
        ]
    try:
        yield
    finally:
        stop_event.set()
        for task in background:
            task.cancel()
        await asyncio.gather(*background, return_exceptions=True)


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title=settings.app_name,
        version="2.0.0",
        description="CommutePulse Real-Time Chennai Public Transportation Intelligence API",
        lifespan=lifespan,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.add_middleware(GZipMiddleware, minimum_size=2000)
    app.include_router(email_router)
    app.include_router(map_router)
    app.include_router(xray_router)
    app.include_router(api_router)
    return app


app = create_app()
