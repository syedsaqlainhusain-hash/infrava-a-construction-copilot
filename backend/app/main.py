from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.approvals_routes import router as approvals_router
from app.api.auth_routes import router as auth_router
from app.api.materials_routes import router as materials_router
from app.api.overview_routes import router as overview_router
from app.api.people_routes import router as people_router
from app.api.pilots_routes import router as pilots_router
from app.api.planning_routes import router as planning_router
from app.api.projects_routes import router as projects_router
from app.api.reports_routes import router as reports_router
from app.api.routes import router
from app.config import get_settings
from app.llm import LLMError

settings = get_settings()


@asynccontextmanager
async def lifespan(_: FastAPI):
    stop_bot = None
    if settings.run_telegram_bot and settings.telegram_bot_token:
        from app.channels.telegram_poll import start_beside_api

        stop_bot = start_beside_api()
    yield
    if stop_bot:
        stop_bot.set()


app = FastAPI(
    title=settings.app_name,
    description=f"{settings.tagline} Agentic AI copilot for construction teams.",
    version="0.1.0",
    lifespan=lifespan,
)
# The Next.js web app runs on a different origin in development.
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["*"],
    expose_headers=["Content-Disposition"],  # the PDF's file name
)


@app.exception_handler(LLMError)
def llm_error_handler(request: Request, exc: LLMError) -> JSONResponse:
    """A model that is unreachable or misconfigured is not a server bug.

    503 tells the caller the service is temporarily unusable and that retrying
    later may work, which is what an unset key or a provider outage means. The
    message is the one the adapter raised, so an operator sees what to fix
    instead of a bare "Internal Server Error".
    """
    return JSONResponse(status_code=503, content={"detail": str(exc)})


app.include_router(router)
app.include_router(auth_router)
app.include_router(projects_router)
app.include_router(reports_router)
app.include_router(approvals_router)
app.include_router(materials_router)
app.include_router(planning_router)
app.include_router(people_router)
app.include_router(pilots_router)
app.include_router(overview_router)
