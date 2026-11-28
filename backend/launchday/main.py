import asyncio
from contextlib import asynccontextmanager
from urllib.parse import parse_qs
from uuid import UUID

from fastapi import FastAPI, HTTPException, Query, Request, Response
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from openai import AsyncOpenAI

from .config import FRONTEND_DIST, Settings
from .billing import BillingService, public_plans
from .demo import DemoResearch
from .geocode import Geocoder
from .live import LiveResearch
from .models import CheckoutInput, ProjectInput
from .pipeline import run_project
from .store import RunInProgress, Store


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings()
    store = Store(settings.research_db)
    tasks: set[asyncio.Task] = set()
    billing = BillingService(store, settings)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        store.initialize()
        store.mark_interrupted()
        app.state.research = None
        client = None
        if settings.research_mode == "demo":
            app.state.research = DemoResearch()
        elif settings.live_configured:
            client = AsyncOpenAI(api_key=settings.openai_api_key.get_secret_value().strip(), max_retries=0, timeout=34)
            app.state.research = LiveResearch(settings, client, Geocoder(settings, store))
        try:
            yield
        finally:
            for task in list(tasks):
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            store.mark_interrupted()
            if client:
                await client.close()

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
            "map_tile_url": settings.map_tile_url,
            "map_tile_attribution": settings.map_tile_attribution,
            "billing_configured": settings.billing_configured,
            "billing_plans": public_plans(),
        }

    @app.get("/api/billing/plans")
    def billing_plans():
        return {"plans": public_plans(), "configured": settings.billing_configured}

    @app.post("/api/billing/checkout")
    async def billing_checkout(body: CheckoutInput):
        if not settings.billing_configured:
            raise HTTPException(503, "Set MOLLIE_API_KEY and PUBLIC_APP_URL, or enable local test mode with a Mollie test key.")
        email = body.email.strip().lower()
        if len(email) > 254 or email.count("@") != 1 or any(c.isspace() for c in email):
            raise HTTPException(422, "Enter a valid email address.")
        try:
            checkout_url = await billing.checkout(email, body.plan_id)
        except RuntimeError as exc:
            raise HTTPException(502, str(exc)) from exc
        except Exception as exc:
            raise HTTPException(502, "Mollie checkout is unavailable.") from exc
        return {"checkout_url": checkout_url}

    @app.post("/api/billing/webhook")
    async def mollie_webhook(request: Request):
        if not settings.billing_configured:
            raise HTTPException(503, "Mollie is not configured.")
        try:
            fields = parse_qs((await request.body()).decode("utf-8"))
            payment_id = fields.get("id", [""])[0]
            if not payment_id:
                raise ValueError("Missing payment id")
            await billing.handle_webhook(payment_id)
        except (UnicodeDecodeError, ValueError):
            raise HTTPException(400, "Invalid Mollie webhook.")
        except Exception as exc:
            raise HTTPException(503, "Could not process Mollie webhook.") from exc
        return {"ok": True}

    @app.get("/api/projects")
    def list_projects(limit: int = Query(25, ge=1, le=50), offset: int = Query(0, ge=0)):
        projects = store.list_projects(limit + 1, offset)
        return {"projects": projects[:limit], "has_more": len(projects) > limit}

    @app.get("/api/projects/{project_id}")
    def get_project(project_id: UUID):
        result = store.get_project(str(project_id))
        if result is None:
            raise HTTPException(404, "Project not found.")
        return result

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
