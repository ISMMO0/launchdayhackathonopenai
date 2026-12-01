import asyncio
from datetime import timedelta

from fastapi.testclient import TestClient
from support import signed_in

from launchday import main as api_module
from launchday.config import Settings
from launchday.main import create_app
from launchday.models import Finding
from launchday.refresh import tick
from launchday.store import now
from test_orchestration import COFFEE, ROASTERS, Fake, price, wait_for


def test_refresh_resume_over_http_reuses_saved_research(tmp_path):
    settings = Settings(_env_file=None, research_mode="demo", research_db=tmp_path / "research.db")
    research = Fake()
    with signed_in(create_app(settings, research=research)) as client:
        project_id = client.post("/api/projects", json=COFFEE).json()["id"]
        project_url = f"/api/projects/{project_id}"
        assert wait_for(client, project_url)["status"] == "complete"
        research.override[ROASTERS] = Finding(facts=[price(4.60)])
        research.fail["analyze"] = RuntimeError("temporary analysis failure")
        job_id = client.post(project_url + "/jobs", json={"kind": "watch"}).json()["id"]
        job_url = f"/api/jobs/{job_id}"
        assert wait_for(client, job_url)["status"] == "partial"
        del research.fail["analyze"]
        research.calls.clear()
        assert client.post(job_url + "/resume").status_code == 202
        job = wait_for(client, job_url)
        assert job["status"] == "complete" and job["revision"] == 2
        assert not any(call.startswith("research:") for call in research.calls)
        assert len(client.get(project_url + "/changes").json()["changes"]) == 1
        assert len(client.get(project_url + "/plans").json()["revisions"]) == 2
        assert client.post(job_url + "/resume").status_code == 409
        assert client.post("/api/jobs/00000000-0000-0000-0000-000000000000/resume").status_code == 404


def test_scheduled_job_can_be_cancelled_without_stopping_scheduler(tmp_path, monkeypatch):
    async def accelerated_scheduler(store, research, settings, *, runner=None):
        while True:
            await tick(store, research, settings, now() + timedelta(days=30), runner=runner)
            await asyncio.sleep(0.01)

    monkeypatch.setattr(api_module, "scheduler", accelerated_scheduler)
    settings = Settings(_env_file=None, research_mode="demo", research_db=tmp_path / "research.db",
                        scheduler_enabled=True)
    research = Fake()
    with signed_in(create_app(settings, research=research)) as client:
        project_id = client.post("/api/projects", json=COFFEE).json()["id"]
        project_url = f"/api/projects/{project_id}"
        assert wait_for(client, project_url)["status"] == "complete"
        research.hold = 30
        assert client.put(project_url + "/monitor", json={"watch": True}).status_code == 200
        jobs = wait_for(client, project_url + "/jobs", done=lambda result: bool(result["jobs"]))["jobs"]
        first = jobs[0]
        assert first["trigger"] == "schedule" and first["status"] == "running"
        assert client.post(project_url + "/cancel").status_code == 202
        assert wait_for(client, f"/api/jobs/{first['id']}")["status"] == "cancelled"
        research.hold = 0
        # Disabling/re-enabling makes it due again under the injected clock. A second job proves
        # that cancelling the first child did not terminate the scheduler's parent task.
        client.put(project_url + "/monitor", json={"watch": False})
        client.put(project_url + "/monitor", json={"watch": True})
        jobs = wait_for(client, project_url + "/jobs", done=lambda result: len(result["jobs"]) == 2)["jobs"]
        assert wait_for(client, f"/api/jobs/{jobs[0]['id']}")["status"] == "no_change"
