import asyncio
import logging
from contextlib import asynccontextmanager
from uuid import UUID

import httpx
from fastapi import FastAPI, HTTPException, Query, Response
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from openai import AsyncOpenAI

from .codex_builder import CodexBuilder
from .config import FRONTEND_DIST, Settings
from .demo import DemoResearch
from .geocode import Geocoder
from .live import LiveResearch
from .models import ProjectInput
from .pipeline import run_project
from .prototype import demo_prototype
from .store import RunInProgress, Store

logger = logging.getLogger(__name__)


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings()
    store = Store(settings.research_db)
    tasks: set[asyncio.Task] = set()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        store.initialize()
        store.mark_interrupted()
        app.state.research = None
        app.state.codex_builder = None
        client = None
        codex_client = None
        if settings.research_mode == "demo":
            app.state.research = DemoResearch()
        elif settings.live_configured:
            client = AsyncOpenAI(api_key=settings.openai_api_key.get_secret_value().strip(), max_retries=0, timeout=34)
            app.state.research = LiveResearch(settings, client, Geocoder(settings, store))
        if settings.codex_configured:
            codex_client = httpx.AsyncClient(
                base_url="https://api.openai.com/v1",
                headers={
                    "Authorization": f"Bearer {settings.codex_api_key.get_secret_value().strip()}",
                    "OpenAI-Beta": "agents=v1",
                },
                timeout=httpx.Timeout(65, connect=10),
            )
            app.state.codex_builder = CodexBuilder(codex_client, settings.codex_model)
        try:
            yield
        finally:
            for task in list(tasks):
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            store.mark_interrupted()
            if client:
                await client.close()
            if codex_client:
                await codex_client.aclose()

    app = FastAPI(title="Launch Day Research", lifespan=lifespan)

    @app.middleware("http")
    async def private_api(request, call_next):
        response = await call_next(request)
        if request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        return response

    @app.get("/api/config")
    def config():
        return {
            "mode": settings.research_mode,
            "live_configured": settings.live_configured and settings.research_mode == "live",
            "codex_configured": settings.codex_configured,
            "map_tile_url": settings.map_tile_url,
            "map_tile_attribution": settings.map_tile_attribution,
        }

    @app.get("/api/projects")
    def list_projects(limit: int = Query(25, ge=1, le=50), offset: int = Query(0, ge=0)):
        projects = store.list_projects(limit + 1, offset)
        return {"projects": projects[:limit], "has_more": len(projects) > limit}

    @app.get("/api/projects/{project_id}")
    def get_project(project_id: UUID):
        result = store.get_project(str(project_id))
        if result is None:
            raise HTTPException(404, "Project not found.")
        return result | {"prototype": store.get_prototype(str(project_id))}

    @app.post("/api/projects/{project_id}/prototype", status_code=202)
    async def create_prototype(project_id: UUID):
        key = str(project_id)
        project = store.get_project(key)
        if project is None:
            raise HTTPException(404, "Project not found.")
        existing = store.get_prototype(key)
        if existing and existing["status"] != "failed":
            return existing
        if project["status"] not in {"complete", "partial"} or not any(company["facts"] for company in project["companies"]):
            raise HTTPException(409, "The prototype needs a finished research report with saved findings.")
        codex_builder = app.state.codex_builder
        if project["mode"] == "demo":
            build = demo_prototype
        elif codex_builder is not None:
            build = codex_builder.build
        else:
            raise HTTPException(503, "Live prototype generation requires live mode and CODEX_API_KEY.")
        if store.start_prototype(key):
            async def run_prototype():
                try:
                    site = await asyncio.wait_for(build(project), timeout=75)
                except httpx.HTTPStatusError as error:
                    logger.warning("Codex build returned HTTP %d", error.response.status_code)
                    store.finish_prototype(key, None)
                except Exception as error:
                    logger.warning("Prototype build failed (%s)", type(error).__name__)
                    store.finish_prototype(key, None)
                else:
                    store.finish_prototype(key, site)

            task = asyncio.create_task(run_prototype())
            tasks.add(task)
            task.add_done_callback(tasks.discard)
        return store.get_prototype(key)

    @app.post("/api/projects", status_code=202)
    async def create_project(request: ProjectInput, response: Response):
        research = app.state.research
        if research is None:
            raise HTTPException(503, "Live research requires OPENAI_API_KEY in the server environment. Demo mode must be selected explicitly.")
        try:
            project_id, run_id = store.create(request, settings.research_mode)
        except RunInProgress:
            raise HTTPException(409, "A research run is already in progress. Wait for it to finish.")
        task = asyncio.create_task(run_project(store, research, project_id, run_id, request))
        tasks.add(task)
        task.add_done_callback(tasks.discard)
        response.headers["Location"] = f"/api/projects/{project_id}"
        return {"id": project_id}

    if (FRONTEND_DIST / "index.html").is_file():
        @app.get("/", include_in_schema=False)
        def index():
            return FileResponse(FRONTEND_DIST / "index.html", headers={"Cache-Control": "no-cache"})

        app.mount("/", StaticFiles(directory=FRONTEND_DIST))

    return app


app = create_app()
