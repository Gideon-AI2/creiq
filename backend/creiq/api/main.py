from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from creiq import __version__
from creiq.api.routes import router
from creiq.api.underwriting import router as underwriting_router
from creiq.config import get_settings
from creiq.db import close_pool


@asynccontextmanager
async def lifespan(_app: FastAPI):
    yield
    close_pool()


app = FastAPI(
    title="CREIQ API",
    version=__version__,
    description="Location intelligence for commercial real estate. Every response that contains "
    "an estimate says so and names its method, confidence and sources.",
    lifespan=lifespan,
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=get_settings().cors_origin_list,
    allow_methods=["GET", "POST", "PUT", "DELETE"],
    allow_headers=["*"],
)
app.include_router(router)
app.include_router(underwriting_router)
