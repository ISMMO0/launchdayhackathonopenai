"""Portable source, reference provenance and archive routes; no external API calls."""
import io
import html
import json
import zipfile
from types import SimpleNamespace
from unittest.mock import AsyncMock
import pytest
from fastapi.testclient import TestClient
from support import signed_in
from launchday import website_design
from launchday.config import STAGE_BUDGETS, Settings
from launchday.main import create_app
from launchday.models import ProjectInput, Source
from launchday.prototype import PrototypeSite, report_brief
from launchday.store import Store
from launchday.website_artifact import WebsiteArtifact, WebsiteSource, archive, document
from launchday.website_design import WebsiteDesigner, skill_bundle, skill_hash
from test_codex_builder import SITE


def source(**updates):
    return WebsiteSource.model_validate(SITE['source'] | updates)


def test_archive_is_portable_and_contains_provenance():
    bundle = skill_bundle()
    artifact = WebsiteArtifact(document=document(source(), 'A <pilot>'), design_brief={'references': []},
                               skills_sha256=skill_hash(bundle), skills=bundle, review=source().review)
    site = PrototypeSite.model_validate({k: v for k, v in SITE.items() if k != 'source'} | {'artifact': artifact})
    with zipfile.ZipFile(io.BytesIO(archive(site.model_dump()))) as result:
        assert set(result.namelist()) == {'index.html', 'README.md', 'DESIGN.md', 'REVIEW.md',
                                         *('skills/' + name for name in bundle)}
        page = result.read('index.html').decode()
        assert '<title>A &lt;pilot&gt;</title>' in page
        assert "connect-src 'none'" in html.unescape(page)
        assert 'API keys' in result.read('README.md').decode()


@pytest.mark.parametrize('updates', [
    {'body_html': '<main><h1>Hi</h1><script>alert(1)</script></main>'},
    {'body_html': '<main><h1>Hi</h1><a href="#missing">Broken</a></main>'},
    {'body_html': '<main><h1>Hi</h1><img src="https://example.org/tracking"></main>'},
    {'body_html': '<main onclick="alert(1)"><h1>Hi</h1></main>'},
    {'css': '@import "https://example.org/a.css";'},
    {'javascript': '</script><script>alert(1)'},
    {'javascript': 'fetch("https://example.org")'},
])
def test_invalid_or_external_source_is_rejected(updates):
    with pytest.raises(ValueError):
        document(source(**updates), 'Example')


async def test_reference_research_filters_fabricated_urls_and_is_bounded(monkeypatch):
    brief = website_design.DesignBrief(
        business_type='cafe', audience='locals', conversion_goal='pilot interest', art_direction='Warm editorial',
        typography='serif', palette='cream and ink', layout='editorial split', interactions='local form',
        sections=['hero', 'pilot'], constraints=['no invented prices'], references=[
            {'url': 'https://example.org/cafe', 'observation': 'Category reference'},
            {'url': 'https://invented.example/cafe', 'observation': 'Unsupported reference'},
        ])
    monkeypatch.setattr(website_design, 'read_output', lambda *args: brief)
    monkeypatch.setattr(website_design, 'response_sources', lambda *args: {
        'https://example.org/cafe': Source(url='https://example.org/cafe', method='web_search')})
    create = AsyncMock(return_value=SimpleNamespace())
    designer = WebsiteDesigner(SimpleNamespace(responses=SimpleNamespace(create=create)), 'test-model')
    result = await designer.prepare({'idea': 'cafe'}, skill_bundle())
    assert [r['url'] for r in result['references']] == ['https://example.org/cafe']
    call = create.call_args.kwargs
    assert call['max_tool_calls'] == 2
    assert (call['max_output_tokens'], call['timeout']) == STAGE_BUDGETS['website_design'] and call['store'] is False



async def test_reference_research_reads_a_real_response_without_mocking_read_output(monkeypatch):
    """Regression: read_output looks up STAGE_BUDGETS['website_design']; a missing entry failed every live build."""
    brief = {'business_type': 'cafe', 'audience': 'locals', 'conversion_goal': 'pilot interest',
             'art_direction': 'Warm editorial', 'typography': 'serif', 'palette': 'cream and ink',
             'layout': 'editorial split', 'interactions': 'local form', 'sections': ['hero'],
             'constraints': [], 'references': [{'url': 'https://example.org/cafe', 'observation': 'Category reference'}]}
    response = SimpleNamespace(status='completed', incomplete_details=None, output=[SimpleNamespace(
        type='message', content=[SimpleNamespace(type='output_text', text=json.dumps(brief))])])
    monkeypatch.setattr(website_design, 'response_sources', lambda *args: {
        'https://example.org/cafe': Source(url='https://example.org/cafe', method='web_search')})
    designer = WebsiteDesigner(SimpleNamespace(responses=SimpleNamespace(create=AsyncMock(return_value=response))), 'test-model')
    result = await designer.prepare({'idea': 'cafe'}, skill_bundle())
    assert result['art_direction'] == 'Warm editorial'
    assert result['references'] == [{'url': 'https://example.org/cafe', 'observation': 'Category reference', 'method': 'web_search'}]


def test_build_brief_contains_latest_plan_and_notes():
    brief = report_brief({'idea': 'Cafe', 'location': 'Paris', 'analysis': None, 'companies': [],
                         'brief': {'target_customer': 'locals'}, 'launch_plan': {'markdown': 'Latest plan'},
                         'saved_web_notes': [{'statement': 'Saved note'}]})
    assert brief['launch_plan']['markdown'] == 'Latest plan'
    assert brief['saved_web_notes'][0]['statement'] == 'Saved note'
    assert brief['business_brief']['target_customer'] == 'locals'


def test_archive_endpoint_preserves_existing_prototypes(tmp_path):
    settings = Settings(_env_file=None, research_mode='demo', research_db=tmp_path / 'research.db')
    with signed_in(create_app(settings)) as client:
        store = Store(settings.research_db)
        project, _ = store.create(ProjectInput(idea='Coffee shop', location='Paris'), 'demo', client.user_id)
        assert client.get(f'/api/projects/{project}/prototype.zip').status_code == 404
        store.start_prototype(project)
        old = PrototypeSite.model_validate({k: v for k, v in SITE.items() if k != 'source'})
        store.finish_prototype(project, old)
        assert client.get(f'/api/projects/{project}/prototype.zip').status_code == 404
        artifact = WebsiteArtifact(document=document(source(), 'Pilot'), design_brief={},
                                   skills_sha256=skill_hash(skill_bundle()), skills=skill_bundle(), review=source().review)
        with store.connect(write=True) as db:
            db.execute("UPDATE prototypes SET site=? WHERE project_id=?", (old.model_copy(update={'artifact': artifact}).model_dump_json(), project))
        response = client.get(f'/api/projects/{project}/prototype.zip')
        assert response.status_code == 200 and response.headers['content-type'] == 'application/zip'
        with zipfile.ZipFile(io.BytesIO(response.content)) as result:
            assert 'index.html' in result.namelist()


def test_rebuild_claim_is_atomic_and_previous_site_can_be_restored(tmp_path):
    store = Store(tmp_path / 'research.db')
    store.initialize()
    project, _ = store.create(ProjectInput(idea='Coffee shop', location='Paris'), 'demo')
    old = PrototypeSite.model_validate({k: v for k, v in SITE.items() if k != 'source'})
    assert store.start_prototype(project)
    store.finish_prototype(project, old)
    assert not store.start_prototype(project)
    assert store.start_prototype(project, replace=True)
    assert not store.start_prototype(project, replace=True)
    store.finish_prototype(project, old.model_dump())
    assert store.get_prototype(project)['status'] == 'ready'
    assert store.get_prototype(project)['site']['name'] == old.name


def test_explicit_rebuild_receives_latest_plan_and_restores_ready_site_on_failure(tmp_path):
    import asyncio
    from test_orchestration import run, Fake, wait_for
    settings = Settings(_env_file=None, research_mode='live', research_db=tmp_path / 'research.db')
    store = Store(settings.research_db)
    store.initialize()
    project, run_id = asyncio.run(run(store, Fake()))
    old = PrototypeSite.model_validate({k: v for k, v in SITE.items() if k != 'source'})
    store.start_prototype(project)
    store.finish_prototype(project, old)
    with store.connect(write=True) as db:
        db.execute("UPDATE runs SET mode='live' WHERE id=?", (run_id,))
    app = create_app(settings, research=Fake())
    builder = SimpleNamespace(build=AsyncMock(side_effect=ValueError('invalid generated output')))
    with signed_in(app) as client:
        app.state.codex_builder = builder
        assert client.post(f'/api/projects/{project}/prototype').json()['status'] == 'ready'
        builder.build.assert_not_awaited()
        assert client.post(f'/api/projects/{project}/prototype?regenerate=true').status_code == 202
        result = wait_for(client, f'/api/projects/{project}', lambda p: p['prototype']['status'] != 'building')
        assert result['prototype']['site']['name'] == old.name
        assert result['prototype']['status'] == 'ready'
        context = builder.build.call_args.args[0]
        assert context['launch_plan']['markdown']
        assert 'saved_web_notes' in context
