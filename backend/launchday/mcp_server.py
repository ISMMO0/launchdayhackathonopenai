from typing import Any
from uuid import UUID

from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations

from .config import Settings
from .store import Store


def create_mcp(store: Store) -> FastMCP:
    server = FastMCP("Launch Day Research")

    @server.tool(annotations=ToolAnnotations(readOnlyHint=True, destructiveHint=False))
    def list_projects(limit: int = 20, offset: int = 0) -> dict[str, Any]:
        """List saved market research projects with their status and demo/live label."""
        if not 1 <= limit <= 50 or offset < 0:
            raise ValueError("Use a limit from 1 to 50 and a nonnegative offset.")
        projects = store.list_projects(limit + 1, offset)
        return {"projects": projects[:limit], "has_more": len(projects) > limit}

    @server.tool(annotations=ToolAnnotations(readOnlyHint=True, destructiveHint=False))
    def get_project(project_id: UUID) -> dict[str, Any]:
        """Get a saved report, including sourced competitor findings, progress and analysis."""
        project = store.get_project(str(project_id))
        if project is None:
            raise ValueError("Project not found.")
        return project

    @server.tool(annotations=ToolAnnotations(readOnlyHint=True, destructiveHint=False))
    def list_plan_revisions(project_id: UUID) -> dict[str, Any]:
        """List the saved launch plan revisions of a project, newest first."""
        return {"revisions": store.list_plans(str(project_id))}

    @server.tool(annotations=ToolAnnotations(readOnlyHint=True, destructiveHint=False))
    def get_launch_plan(project_id: UUID, revision: int | None = None) -> dict[str, Any]:
        """Get a launch plan as Markdown with its revision metadata. Defaults to the latest revision."""
        plan = store.get_plan(str(project_id), revision)
        if plan is None:
            raise ValueError("No launch plan found.")
        return {key: plan[key] for key in ("project_id", "revision", "trigger", "change_summary", "created_at", "markdown")}

    return server


if __name__ == "__main__":
    settings = Settings()
    if not settings.research_db.is_file():
        raise SystemExit("Research database is missing. Start the app once, or set RESEARCH_DB.")
    create_mcp(Store(settings.research_db, read_only=True)).run(transport="stdio")
