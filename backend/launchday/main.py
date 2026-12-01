import asyncio
import logging

import httpx
from contextlib import asynccontextmanager
from typing import Literal
from urllib.parse import parse_qs
from uuid import UUID

from fastapi import Depends, FastAPI, HTTPException, Query, Request, Response
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from openai import AsyncOpenAI
from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from typing_extensions import Annotated

from .auth import SESSION_COOKIE, SESSION_DAYS, hash_password, new_session_token, normalize_email, token_hash, verify_password
from .chat import DemoChat, LiveChat, add_to_plan, respond
from .billing import BillingService, public_plans
from .codex_builder import CodexBuilder
from .website_design import WebsiteDesigner
from .website_artifact import archive
from .prototype import demo_prototype
from .config import FRONTEND_DIST, STAGE_BUDGETS, Settings
from .demo import DemoResearch
from .geocode import Geocoder
from .live import LiveResearch
from .models import AuthInput, BusinessType, CheckoutInput, Idea, Location, ProjectInput, Short
from .pipeline import run_project
from .refresh import run_job, scheduler
from .store import EmailTaken, JobInProgress, PlanNoteError, RunInProgress, ServerBusy, Store, now

logger = logging.getLogger(__name__)

BUSY = "The agents are at capacity right now. Try again in a few minutes."
ONE_RUN = "You already have a research run in progress. Wait for it to finish."
NO_PROVIDER = "Live research requires OPENAI_API_KEY in the server environment. Demo mode must be selected explicitly."


class Clarification(BaseModel):
    """Answers to the questions in `clarification`. Only the supplied fields change."""
    model_config = ConfigDict(extra="forbid")
    idea: Idea | None = None
    location: Location | None = None
    business_type: BusinessType | None = None
    target_customer: Short | None = None
    budget: Short | None = None
    constraints: list[Short] | None = Field(None, max_length=8)


class JobRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["watch", "upgrade"]


class MonitorRequest(BaseModel):
    """Per-project opt-in to scheduled refresh. Omitted agents keep their setting."""
    model_config = ConfigDict(extra="forbid")
    watch: bool | None = None
    upgrade: bool | None = None


class ChatRequest(BaseModel):
    """`request_id` is chosen by the browser once per submission; resending it replays the saved result."""
    model_config = ConfigDict(extra="forbid")
    request_id: Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_-]{8,64}$")]
    message: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]


def now_plus(seconds: int):
    from datetime import timedelta
    return now() + timedelta(seconds=seconds)


def create_app(settings: Settings | None = None, research=None, chat=None) -> FastAPI:
    """`research` injects a provider (tests); otherwise the mode decides between demo and live."""
    settings = settings or Settings()
    store = Store(settings.database)
    geocoder = Geocoder(settings, store)      # shared, so research and the map respect one rate limit
    billing = BillingService(store, settings)
    tasks: set[asyncio.Task] = set()
    running: dict[str, asyncio.Task] = {}      # run or job id -> task
    cancelled: set[str] = set()
    chatting: set[str] = set()                 # projects with a chat request in flight

    def spawn(key: str, coroutine) -> asyncio.Task:
        task = asyncio.create_task(coroutine)
        tasks.add(task)
        running[key] = task
        task.add_done_callback(lambda done: (tasks.discard(done), running.pop(key, None)))
        return task

    async def run_scheduled(job_id: str) -> None:
        task = spawn(job_id, run_job(store, app.state.research, settings, job_id, cancelled))
        try:
            await task
        except asyncio.CancelledError:
            # Cancelling one scheduled job must not stop the scheduler itself.
            if job_id not in cancelled:
                raise

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        store.initialize()
        store.mark_interrupted()
        app.state.research = research
        app.state.codex_builder = None
        app.state.chat = chat or (DemoChat() if settings.research_mode == "demo" else None)
        client = None
        codex_client = None
        design_client = None
        if research is not None:
            pass
        elif settings.research_mode == "demo":
            app.state.research = DemoResearch()
        elif settings.live_configured:
            # Per-call timeouts come from STAGE_BUDGETS; this is only the upper bound.
            client = AsyncOpenAI(api_key=settings.openai_api_key.get_secret_value().strip(), max_retries=0,
                                 timeout=max(seconds for _, seconds in STAGE_BUDGETS.values()))
            app.state.research = LiveResearch(settings, client, geocoder)
            app.state.chat = chat or LiveChat(settings, client)
        if settings.codex_configured:
            codex_client = httpx.AsyncClient(
                base_url="https://api.openai.com/v1",
                headers={
                    "Authorization": f"Bearer {settings.codex_api_key.get_secret_value().strip()}",
                    "OpenAI-Beta": "agents=v1",
                },
                timeout=httpx.Timeout(65, connect=10),
            )
            design_client = AsyncOpenAI(
                api_key=(settings.openai_api_key.get_secret_value().strip()
                         or settings.codex_api_key.get_secret_value().strip()), max_retries=0, timeout=45)
            app.state.codex_builder = CodexBuilder(codex_client, settings.codex_model,
                WebsiteDesigner(design_client, settings.openai_website_design_model))
        if settings.scheduler_enabled and app.state.research is not None:
            tasks.add(asyncio.create_task(scheduler(store, app.state.research, settings, runner=run_scheduled)))
        try:
            yield
        finally:
            for task in list(tasks):
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            store.mark_interrupted()
            store.close()
            if client:
                await client.close()
            if codex_client:
                await codex_client.aclose()
            if design_client:
                await design_client.close()

    app = FastAPI(title="Launch Day Research", lifespan=lifespan)
    app.state.store = store

    @app.middleware("http")
    async def private_api(request, call_next):
        response = await call_next(request)
        if request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        return response

    # ---- accounts: every /api route except config, auth, billing plans and the Mollie webhook needs a session ----

    def current_user(request: Request) -> dict:
        token = request.cookies.get(SESSION_COOKIE)
        user = store.session_user(token_hash(token)) if token else None
        if user is None:
            raise HTTPException(401, "Sign in to continue.")
        return user

    User = Annotated[dict, Depends(current_user)]

    # ---- rate limits: rolling windows stored in usage_events, so they hold across restarts ----

    def take(subject: str, action: str, limit: int, window: int, message: str) -> int | None:
        """Count one use, or answer 429 with Retry-After. Returns the event id (for a refund) or None if off."""
        if not limit:
            return None
        event, wait = store.take(subject, action, limit, window)
        if event is None:
            later = f"{-(-wait // 3600)} hours" if wait > 5400 else f"{-(-wait // 60)} minutes"
            raise HTTPException(429, f"{message} Try again in about {later}.", headers={"Retry-After": str(wait)})
        return event

    def take_research(user: dict) -> int | None:
        n = settings.research_runs_per_day
        return take(user["id"], "research", n, 86400, f"You have used your {n} research runs for today.")

    def take_auth(request: Request, email: str | None) -> None:
        n = settings.auth_attempts_per_15_minutes
        message = "Too many sign-in attempts."
        take("ip:" + (request.client.host if request.client else "unknown"), "auth", n, 900, message)
        if email:
            take("email:" + email, "auth", n, 900, message)

    def start_session(response: Response, user: dict) -> dict:
        token = new_session_token()
        store.create_session(user["id"], token_hash(token), now_plus(SESSION_DAYS * 86400))
        response.set_cookie(SESSION_COOKIE, token, max_age=SESSION_DAYS * 86400, httponly=True, samesite="lax",
                            secure=settings.secure_cookies, path="/")
        return {"id": user["id"], "email": user["email"]}

    @app.post("/api/auth/signup", status_code=201)
    def signup(body: AuthInput, request: Request, response: Response):
        take_auth(request, None)
        email = normalize_email(body.email)
        if email is None:
            raise HTTPException(422, "Enter a valid email address.")
        try:
            user = store.create_user(email, hash_password(body.password))
        except EmailTaken:
            raise HTTPException(409, "An account already exists for this email. Sign in instead.")
        return start_session(response, user)

    @app.post("/api/auth/login")
    def login(body: AuthInput, request: Request, response: Response):
        email = normalize_email(body.email)
        take_auth(request, email)
        user = store.user_by_email(email) if email else None
        if not verify_password(body.password, user["password_hash"] if user else None):
            raise HTTPException(401, "Email or password is incorrect.")
        return start_session(response, user)

    @app.post("/api/auth/logout")
    def logout(request: Request, response: Response):
        if token := request.cookies.get(SESSION_COOKIE):
            store.delete_session(token_hash(token))
        response.delete_cookie(SESSION_COOKIE, path="/", httponly=True, samesite="lax", secure=settings.secure_cookies)
        return {"ok": True}

    @app.get("/api/auth/me")
    def me(user: User):
        return {"id": user["id"], "email": user["email"]}

    @app.get("/api/config")
    def config():
        return {
            "codex_configured": settings.codex_configured,
            "mode": settings.research_mode,
            "live_configured": settings.live_configured and settings.research_mode == "live",
            "map_tile_url": settings.map_tile_url,
            "map_tile_attribution": settings.map_tile_attribution,
            "scheduler_enabled": settings.scheduler_enabled,
            "billing_configured": settings.billing_configured,
            "billing_plans": public_plans(),
        }

    @app.get("/api/billing/plans")
    def billing_plans():
        return {"plans": public_plans(), "configured": settings.billing_configured}

    @app.post("/api/billing/checkout")
    async def billing_checkout(body: CheckoutInput, user: User):
        if not settings.billing_configured:
            raise HTTPException(503, "Set MOLLIE_API_KEY and PUBLIC_APP_URL, or enable local test mode with a Mollie test key.")
        try:
            checkout_url = await billing.checkout(user["email"], body.plan_id)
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
    def list_projects(user: User, limit: int = Query(25, ge=1, le=50), offset: int = Query(0, ge=0)):
        projects = store.list_projects(user["id"], limit + 1, offset)
        return {"projects": projects[:limit], "has_more": len(projects) > limit}

    @app.get("/api/projects/{project_id}")
    def get_project(project_id: UUID, user: User):
        return project_or_404(project_id, user) | {"prototype": store.get_prototype(str(project_id))}

    def provider():
        if app.state.research is None:
            raise HTTPException(503, NO_PROVIDER)
        return app.state.research

    def project_or_404(project_id: UUID, user: dict) -> dict:
        """The project if it belongs to this account. Someone else's project is reported as missing."""
        project = store.get_project(str(project_id))
        if project is None or project["user_id"] != user["id"]:
            raise HTTPException(404, "Project not found.")
        return project

    def start_run(project: dict, message: str | None) -> None:
        research = provider()
        if project["mode"] != settings.research_mode:
            raise HTTPException(409, f"This is a {project['mode']} project; the server is in {settings.research_mode} mode.")
        if message:
            event = take_research({"id": project["user_id"]})
            try:
                store.reopen(project["run_id"], message, max_active=settings.max_active_runs)
            except (RunInProgress, ServerBusy) as error:
                if event:
                    store.refund(event)
                raise HTTPException(409, ONE_RUN) if isinstance(error, RunInProgress) else HTTPException(503, BUSY)
        cancelled.discard(project["run_id"])
        spawn(project["run_id"], run_project(store, research, project["id"], project["run_id"],
                                             checkpoints=settings.checkpoints, cancelled=cancelled))

    @app.get("/api/projects/{project_id}/prototype.zip")
    def download_prototype(project_id: UUID, user: User):
        project_or_404(project_id, user)
        prototype = store.get_prototype(str(project_id))
        if not prototype or prototype['status'] != 'ready' or not prototype['site'].get('artifact'):
            raise HTTPException(404, "No source archive is available for this prototype.")
        return Response(archive(prototype['site']), media_type='application/zip',
                        headers={'Content-Disposition': 'attachment; filename="fieldwork-website.zip"',
                                 'X-Content-Type-Options': 'nosniff'})

    @app.post("/api/projects/{project_id}/prototype", status_code=202)
    async def create_prototype(project_id: UUID, user: User, regenerate: bool = Query(False)):
        key = str(project_id)
        project = project_or_404(project_id, user)
        if project["mode"] != settings.research_mode:
            raise HTTPException(409, "The project mode does not match the server mode.")
        existing = store.get_prototype(key)
        if existing and (existing["status"] == "building" or (existing["status"] == "ready" and not regenerate)):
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
        n = settings.website_builds_per_day
        event = take(user["id"], "website", n, 86400, f"You have used your {n} website builds for today.")
        if not store.start_prototype(key, replace=regenerate):
            if event:
                store.refund(event)
        else:
            async def run_prototype():
                try:
                    plan = store.get_plan(key)
                    context = project | {
                        'launch_plan': {'markdown': plan['markdown'][:30000], 'structure': plan['structure']} if plan else None,
                        'saved_web_notes': store.knowledge(key)[-20:],
                    }
                    site = await asyncio.wait_for(build(context), timeout=180)
                except httpx.HTTPStatusError as error:
                    logger.warning("Codex build returned HTTP %d", error.response.status_code)
                    store.finish_prototype(key, existing["site"] if existing and existing["status"] == "ready" else None)
                except Exception as error:
                    logger.warning("Prototype build failed (%s)", type(error).__name__)
                    store.finish_prototype(key, existing["site"] if existing and existing["status"] == "ready" else None)
                else:
                    store.finish_prototype(key, site)

            task = asyncio.create_task(run_prototype())
            tasks.add(task)
            task.add_done_callback(tasks.discard)
        return store.get_prototype(key)

    @app.post("/api/projects", status_code=202)
    async def create_project(request: ProjectInput, response: Response, user: User):
        provider()
        event = take_research(user)
        try:
            project_id, run_id = store.create(request, settings.research_mode, user["id"], max_active=settings.max_active_runs)
        except (RunInProgress, ServerBusy) as error:
            if event:
                store.refund(event)
            raise HTTPException(409, ONE_RUN) if isinstance(error, RunInProgress) else HTTPException(503, BUSY)
        start_run({"id": project_id, "run_id": run_id, "mode": settings.research_mode}, None)
        response.headers["Location"] = f"/api/projects/{project_id}"
        return {"id": project_id}

    # ---- orchestration: additive routes; the four MVP routes above are unchanged ----

    @app.get("/api/projects/{project_id}/map")
    async def project_map(project_id: UUID, user: User):
        """Target area and the Strategist's suggested areas, placed with OpenStreetMap when a geocoder is set.
        Competitor pins stay on `GET /api/projects/{id}`. Demo mode never geocodes (it opens no connection)."""
        project = project_or_404(project_id, user)
        plan = store.get_plan(project["id"])
        strategy = ((plan["structure"] if plan else {}).get("strategy")
                    or (store.stage(project["run_id"], "strategy") or {}).get("output") or {})
        location = ((project.get("brief") or {}).get("location") or project["location"] or "").strip()
        geocoding = settings.research_mode == "live" and geocoder.configured
        target = await geocoder.place(location) if geocoding and location else None
        areas = []
        for area in (strategy.get("areas") or [])[:3]:
            place = await geocoder.place(f"{area['name']}, {location}", within=target["bbox"]) if target else None
            areas.append(area | {"place": place})
        return {"location": location, "geocoding": geocoding, "target": target, "areas": areas}

    @app.get("/api/projects/{project_id}/orchestration")
    def orchestration(project_id: UUID, user: User):
        """Structured result: brief, outcome, stage records with skill/model provenance, latest analysis/strategy/plan."""
        project = project_or_404(project_id, user)
        plan = store.get_plan(project["id"])
        structure = plan["structure"] if plan else {}
        stages = [{key: row[key] for key in ("stage", "key", "skill", "skill_version", "skill_sha256", "model", "at")}
                  for row in store.stages(project["run_id"])]
        return {
            "id": project["id"], "mode": project["mode"], "status": project["status"], "outcome": project["outcome"],
            "message": project["message"], "request": project["request"], "brief": project["brief"],
            "clarification": project["clarification"], "stages": stages,
            "analysis": structure.get("analysis") or (store.stage(project["run_id"], "analysis") or {}).get("output"),
            "strategy": structure.get("strategy") or (store.stage(project["run_id"], "strategy") or {}).get("output"),
            "plan": {"revision": plan["revision"], "trigger": plan["trigger"], "created_at": plan["created_at"],
                     "review": structure.get("review"), "sections": structure["plan"],
                     "research_notes": structure.get("research_notes", [])} if plan else None,
            "monitor": monitor_view(project["id"]), "jobs": store.list_jobs(project["id"])[:10],
        }

    def plan_or_404(project_id: UUID, revision: int | None, user: dict) -> dict:
        project = project_or_404(project_id, user)
        plan = store.get_plan(project["id"], revision)
        if plan is None:
            raise HTTPException(404, "No launch plan is saved for this project." if revision is None
                                else "Plan revision not found.")
        return plan

    @app.get("/api/projects/{project_id}/plan")
    def get_plan(project_id: UUID, user: User, revision: int | None = Query(None, ge=1)):
        """Latest launch plan (or `?revision=N`): Markdown plus revision metadata and provenance."""
        plan = plan_or_404(project_id, revision, user)
        return {key: plan[key] for key in ("project_id", "revision", "trigger", "source_id", "change_summary",
                                           "created_at", "provenance", "markdown")} | {
            "review": plan["structure"].get("review"), "research_notes": plan["structure"].get("research_notes", [])}

    @app.get("/api/projects/{project_id}/plan.md")
    def download_plan(project_id: UUID, user: User, revision: int | None = Query(None, ge=1)):
        plan = plan_or_404(project_id, revision, user)
        name = f"launch-plan-{str(project_id)[:8]}-r{plan['revision']}.md"
        return Response(plan["markdown"], media_type="text/markdown; charset=utf-8",
                        headers={"Content-Disposition": f'attachment; filename="{name}"'})

    @app.get("/api/projects/{project_id}/plans")
    def list_plans(project_id: UUID, user: User):
        project = project_or_404(project_id, user)
        return {"revisions": store.list_plans(project["id"])}

    @app.get("/api/projects/{project_id}/changes")
    def list_changes(project_id: UUID, user: User):
        """Evidence history: every confirmed change and newly observed claim, with before/after facts."""
        project = project_or_404(project_id, user)
        return {"changes": store.evidence_changes(project["id"])}

    @app.post("/api/projects/{project_id}/resume", status_code=202)
    async def resume(project_id: UUID, user: User):
        """Explicitly continue a stopped run. Finished stages are reused, never repeated."""
        project = project_or_404(project_id, user)
        if project["status"] == "running":
            raise HTTPException(409, "This run is already in progress.")
        if project["outcome"] == "needs_input":
            raise HTTPException(409, "This run is waiting for answers. Use the clarify route.")
        if project["status"] == "complete" or project["plan"]:
            raise HTTPException(409, "This run already produced a launch plan. Use the Watcher or Upgrader to refresh it.")
        start_run(project, "Research resumed. Saved stages are reused.")
        return {"id": project["id"]}

    @app.post("/api/projects/{project_id}/clarify", status_code=202)
    async def clarify(project_id: UUID, user: User, answers: Clarification):
        project = project_or_404(project_id, user)
        if project["outcome"] != "needs_input":
            raise HTTPException(409, "This project is not waiting for clarification.")
        provider()
        merged = store.request(project["id"]).model_dump() | answers.model_dump(exclude_none=True)
        store.save_brief(project["id"], ProjectInput.model_validate(merged), None)
        start_run(project, "Clarification received. Research resumed.")
        return {"id": project["id"]}

    @app.post("/api/projects/{project_id}/cancel", status_code=202)
    async def cancel(project_id: UUID, user: User):
        """Stop the active run or refresh job of this project. Saved evidence is kept."""
        project = project_or_404(project_id, user)
        ids = [project["run_id"]] + [job["id"] for job in store.list_jobs(project["id"]) if job["status"] == "running"]
        active = [key for key in ids if key in running]
        if not active:
            raise HTTPException(409, "Nothing is running for this project.")
        for key in active:
            cancelled.add(key)
            running[key].cancel()
        return {"id": project["id"], "cancelling": active}

    def monitor_view(project_id: str) -> dict:
        monitors = store.get_monitors(project_id)
        return {
            "scheduler_enabled": settings.scheduler_enabled,
            "watch": monitors["watch"] | {"interval_seconds": settings.watcher_interval_seconds},
            "upgrade": monitors["upgrade"] | {"interval_seconds": settings.upgrader_interval_seconds},
        }

    @app.get("/api/projects/{project_id}/monitor")
    def get_monitor(project_id: UUID, user: User):
        return monitor_view(project_or_404(project_id, user)["id"])

    @app.put("/api/projects/{project_id}/monitor")
    def set_monitor(project_id: UUID, user: User, request: MonitorRequest):
        """Opt this project in or out. Nothing runs on a schedule unless SCHEDULER_ENABLED is also true."""
        project = project_or_404(project_id, user)
        for agent, enabled in (("watch", request.watch), ("upgrade", request.upgrade)):
            if enabled is not None:
                store.set_monitor(project["id"], agent, enabled, now_plus(settings.interval(agent)))
        return monitor_view(project["id"])

    @app.post("/api/projects/{project_id}/jobs", status_code=202)
    async def create_job(project_id: UUID, user: User, request: JobRequest, response: Response):
        """Manually trigger the Watcher or the Upgrader. One run or job per project at a time."""
        project = project_or_404(project_id, user)
        research = provider()
        if project["mode"] != settings.research_mode:
            raise HTTPException(409, f"This is a {project['mode']} project; the server is in {settings.research_mode} mode.")
        if not project["brief"]:
            raise HTTPException(409, "This project has no qualified brief yet. Complete its research run first.")
        event = take_research(user)
        try:
            job_id = store.create_job(project["id"], request.kind, "manual")
        except JobInProgress:
            if event:
                store.refund(event)
            raise HTTPException(409, "A run or refresh job is already active for this project.")
        spawn(job_id, run_job(store, research, settings, job_id, cancelled))
        response.headers["Location"] = f"/api/jobs/{job_id}"
        return {"id": job_id}

    @app.get("/api/projects/{project_id}/jobs")
    def list_jobs(project_id: UUID, user: User):
        return {"jobs": store.list_jobs(project_or_404(project_id, user)["id"])}

    def job_or_404(job_id: UUID, user: dict) -> dict:
        job = store.get_job(str(job_id))
        if job is None or (store.get_project(job["project_id"]) or {}).get("user_id") != user["id"]:
            raise HTTPException(404, "Job not found.")
        return job

    @app.get("/api/jobs/{job_id}")
    def get_job(job_id: UUID, user: User):
        return job_or_404(job_id, user)

    @app.post("/api/jobs/{job_id}/resume", status_code=202)
    async def resume_job(job_id: UUID, user: User):
        """Explicitly resume an unfinished refresh using its saved evidence and stage results."""
        job = job_or_404(job_id, user)
        if job["status"] not in {"partial", "failed", "interrupted", "cancelled"} or job["revision"] is not None:
            raise HTTPException(409, "This job is running or already produced its result. Start a new job instead.")
        project = project_or_404(UUID(job["project_id"]), user)
        research = provider()
        if project["mode"] != settings.research_mode:
            raise HTTPException(409, f"This is a {project['mode']} project; the server is in {settings.research_mode} mode.")
        event = take_research(user)
        try:
            store.reopen_job(job["id"])
        except JobInProgress:
            if event:
                store.refund(event)
            raise HTTPException(409, "A run or refresh job is already active for this project.")
        cancelled.discard(job["id"])
        spawn(job["id"], run_job(store, research, settings, job["id"], cancelled))
        return {"id": job["id"]}

    # ---- project research chat ----

    @app.get("/api/projects/{project_id}/chat")
    def get_chat(project_id: UUID, user: User):
        """Saved chat history of this project (latest 50 messages)."""
        project = project_or_404(project_id, user)
        return {"messages": store.chat_messages(project["id"]), "busy": project["id"] in chatting}

    @app.post("/api/projects/{project_id}/chat")
    async def post_chat(project_id: UUID, user: User, request: ChatRequest):
        """Ask a question about this project. Saved data first; one bounded web fallback only if needed."""
        project = project_or_404(project_id, user)
        key = project["id"]
        done = store.chat_request(key, request.request_id)
        if len(done) == 2:
            return {"messages": done, "replayed": True}
        if key in chatting:
            raise HTTPException(409, "A chat answer is already being prepared for this project. Wait for it to finish.")
        if project["mode"] != settings.research_mode:
            raise HTTPException(409, f"This is a {project['mode']} project; the server is in {settings.research_mode} mode.")
        if project["status"] == "running":
            raise HTTPException(409, "Research is still running for this project. Ask again when it has finished.")
        if app.state.chat is None:
            raise HTTPException(503, NO_PROVIDER)
        n = settings.chat_messages_per_hour
        take(user["id"], "chat", n, 3600, f"You have asked {n} questions in the last hour.")
        chatting.add(key)
        try:
            return {"messages": await respond(store, app.state.chat, settings, project, request.request_id, request.message),
                    "replayed": False}
        finally:
            chatting.discard(key)

    @app.post("/api/projects/{project_id}/chat/{message_id}/plan")
    def chat_to_plan(project_id: UUID, user: User, message_id: int):
        """Append a plan revision that adds this sourced answer as a supplemental note. Idempotent per answer."""
        project = project_or_404(project_id, user)
        try:
            revision, already = add_to_plan(store, project["id"], message_id)
        except PlanNoteError as error:
            raise HTTPException(404 if error.code == "not_found" else 409, error.detail)
        return {"revision": revision, "already_added": already}

    if (FRONTEND_DIST / "index.html").is_file():
        @app.get("/", include_in_schema=False)
        def index():
            return FileResponse(FRONTEND_DIST / "index.html", headers={"Cache-Control": "no-cache"})

        app.mount("/", StaticFiles(directory=FRONTEND_DIST))

    return app


app = create_app()
