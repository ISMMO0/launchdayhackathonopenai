import os
import sys
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from launchday.models import Candidate, Fact, Finding, ProjectInput, Source
from launchday.store import Store


async def test_stdio_tools_read_the_same_database(tmp_path):
    db_path = tmp_path / "research.db"
    store = Store(db_path)
    store.initialize()
    project_id, run_id = store.create(ProjectInput(idea="Local design classes", location="New York"), "demo")
    source = Source(url="https://example.org/offerings", method="demo_fixture")
    company = Candidate(name="Example", website="https://example.org/", domain="example.org", discovery=source)
    link_id, = store.save_candidates(project_id, run_id, [company])
    store.save_finding(run_id, link_id, company.name, Finding(facts=[
        Fact(kind="offering", statement="Design classes", evidence_note="The schedule lists design classes.", source=source),
    ]))
    store.finish(run_id, "complete", "Report ready.")
    server = StdioServerParameters(
        command=sys.executable, args=["-m", "launchday.mcp_server"],
        env=os.environ | {"RESEARCH_DB": str(db_path)}, cwd=Path(__file__).resolve().parents[1],
    )
    async with stdio_client(server) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            tools = (await session.list_tools()).tools
            assert {tool.name for tool in tools} == {"get_project", "list_projects", "get_launch_plan", "list_plan_revisions"}
            assert all(tool.annotations.readOnlyHint for tool in tools)
            listed = await session.call_tool("list_projects", {"limit": 1})
            assert listed.structuredContent["projects"][0]["id"] == project_id
            project = await session.call_tool("get_project", {"project_id": project_id})
            assert project.structuredContent == store.get_project(project_id)
            assert project.structuredContent["companies"][0]["facts"][0]["source"]["url"] == source.url
