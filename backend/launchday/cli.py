"""Manual maintenance commands. Run from `backend/`:

    uv run --locked python -m launchday.cli migrate
    uv run --locked python -m launchday.cli watch <project_id>
    uv run --locked python -m launchday.cli upgrade <project_id>
    uv run --locked python -m launchday.cli tick          # one scheduler pass, e.g. from cron
    uv run --locked python -m launchday.cli plan <project_id> [--revision N]

Do not run watch/upgrade/tick while the API process is running a job for the same project.
"""
import argparse
import asyncio
import json
import sys

from .config import Settings
from .refresh import run_job, tick
from .store import JobInProgress, Store


def provider(settings: Settings, store: Store):
    if settings.research_mode == "demo":
        from .demo import DemoResearch
        return DemoResearch(delay=0), None
    if not settings.live_configured:
        raise SystemExit("Live mode requires OPENAI_API_KEY. Demo mode must be selected explicitly with RESEARCH_MODE=demo.")
    from openai import AsyncOpenAI

    from .geocode import Geocoder
    from .live import LiveResearch
    client = AsyncOpenAI(api_key=settings.openai_api_key.get_secret_value().strip(), max_retries=0, timeout=34)
    return LiveResearch(settings, client, Geocoder(settings, store)), client


async def run(args, settings: Settings, store: Store) -> int:
    research, client = provider(settings, store)
    try:
        if args.command == "tick":
            print(json.dumps({"jobs": await tick(store, research, settings)}))
            return 0
        project = store.get_project(args.project_id)
        if project is None:
            raise SystemExit("Project not found.")
        if project["mode"] != settings.research_mode:
            raise SystemExit(f"This is a {project['mode']} project; RESEARCH_MODE is {settings.research_mode}.")
        try:
            job_id = store.create_job(args.project_id, args.command, "manual")
        except JobInProgress:
            raise SystemExit("A run or job is already active for this project.")
        job = await run_job(store, research, settings, job_id)
        print(json.dumps({key: job[key] for key in ("id", "kind", "status", "message", "summary", "revision")}, indent=2))
        return 0 if job["status"] in {"complete", "no_change", "partial"} else 1
    finally:
        if client:
            await client.close()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="launchday.cli")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("migrate")
    commands.add_parser("tick")
    for name in ("watch", "upgrade"):
        commands.add_parser(name).add_argument("project_id")
    claim = commands.add_parser("claim-projects", help="give projects made before accounts existed to one account")
    claim.add_argument("email")
    show = commands.add_parser("plan")
    show.add_argument("project_id")
    show.add_argument("--revision", type=int)
    args = parser.parse_args(argv)
    settings = Settings()
    store = Store(settings.database)
    if args.command == "migrate":
        store.initialize()
        with store.connect() as db:
            print("\n".join(row[0] for row in db.execute("SELECT version FROM schema_migrations ORDER BY version")))
        return 0
    store.initialize()
    if args.command == "claim-projects":
        user = store.user_by_email(args.email.strip().lower())
        if user is None:
            raise SystemExit("No account uses this email. Sign up in the app first.")
        print(f"{store.claim_projects(user['id'])} projects assigned to {user['email']}.")
        return 0
    if args.command == "plan":
        plan = store.get_plan(args.project_id, args.revision)
        if plan is None:
            raise SystemExit("No launch plan saved for this project.")
        sys.stdout.write(plan["markdown"])
        return 0
    return asyncio.run(run(args, settings, store))


if __name__ == "__main__":
    raise SystemExit(main())
