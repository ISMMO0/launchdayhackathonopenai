import json
from types import SimpleNamespace
from unittest.mock import AsyncMock

import httpx
import pytest

from launchday.codex_builder import CodexBuilder

PROJECT = {"idea": "Design workshops", "location": "Paris", "analysis": None, "companies": []}
DETAIL = {"title": "Workshop details", "description": "Try one design exercise with guided support."}
SECTION = {"title": "The pilot", "items": [DETAIL, DETAIL, DETAIL]}
SITE = {
    "name": "Design Room",
    "theme": "pine",
    "headline": "Learn by making.",
    "description": "Join a local design workshop.",
    "offer_title": "Intro workshop",
    "offer_description": "Try a hands-on class.",
    "action_label": "Join the list",
    "source": {"language": "en", "body_html": '<main id="main"><h1>Learn by making</h1><a href="#offer">Explore</a><section id="offer">A pilot</section></main>',
               "css": 'body { margin: 0; color: #111; background: #fff; }', "javascript": '',
               "review": 'Checked section anchors and copy; no browser execution performed.'},
    "landing": {"overview": DETAIL, "benefits": SECTION, "steps": SECTION, "faq": SECTION, "signup": DETAIL},
}


@pytest.mark.parametrize("outcome", ["completed", "saved-output", "failed", "disconnected"])
async def test_codex_session_returns_only_completed_output_and_cleans_up(outcome):
    requests = []

    def handle(request):
        requests.append((request.method, request.url.path))
        if request.url.path.endswith("/events"):
            assert json.loads(request.content) == {"events": [{"type": "agent.session.input.cancel"}]}
            return httpx.Response(200)
        if request.method == "DELETE":
            return httpx.Response(200)
        if request.method == "GET":
            assert request.url.path.endswith("/turns/turn_1/items")
            return httpx.Response(200, json={"data": [{
                "type": "message", "role": "assistant", "status": "completed", "phase": "final_answer",
                "content": [{"type": "output_text", "text": json.dumps(SITE)}],
            }]})

        body = json.loads(request.content)
        assert request.headers["accept"] == "text/event-stream"
        assert body["environment"] == {"type": "none"}
        assert body["stream"] is True
        assert json.loads(body["input"])["business"]["idea"] == PROJECT["idea"]
        assert json.loads(body["input"])["design_brief"]["art_direction"] == "Editorial workshop"
        assert body["agent"]["model"] == "test-codex-model"
        assert "# Business-specific website generation" in body["agent"]["instructions"]
        assert "# Redesign principles" in body["agent"]["instructions"]
        assert "# UI/UX implementation principles" in body["agent"]["instructions"]
        schema = body["agent"]["text"]["format"]["schema"]
        assert schema["additionalProperties"] is False
        assert set(schema["required"]) == SITE.keys()
        assert set(schema["$defs"]["LandingDetails"]["required"]) == SITE["landing"].keys()
        events = [{"type": "agent.session.created", "session": {"id": "build_session"}}]
        if outcome != "saved-output":
            events.append({"type": "agent.session.turn.output_text.done", "turn_id": "turn_1", "text": json.dumps(SITE)})
        if outcome != "disconnected":
            status = "completed" if outcome == "saved-output" else outcome
            events.append({"type": f"agent.session.turn.{status}", "turn": {"id": "turn_1"}})
        return httpx.Response(
            200, headers={"Content-Type": "text/event-stream"},
            text="".join(f"data: {json.dumps(event)}\n\n" for event in events),
        )

    async with httpx.AsyncClient(base_url="https://api.openai.com/v1", transport=httpx.MockTransport(handle)) as client:
        designer = SimpleNamespace(prepare=AsyncMock(return_value={"art_direction": "Editorial workshop", "references": []}))
        builder = CodexBuilder(client, "test-codex-model", designer)
        if outcome in {"completed", "saved-output"}:
            site = (await builder.build(PROJECT)).model_dump()
            assert {k: site[k] for k in SITE if k != 'source'} == {k: v for k, v in SITE.items() if k != 'source'}
            assert site['artifact']['document'].startswith('<!doctype html>')
            assert site['artifact']['design_brief']['art_direction'] == 'Editorial workshop'
            assert len(site['artifact']['skills_sha256']) == 64
            designer.prepare.assert_awaited_once()
        else:
            with pytest.raises(ValueError, match="completed website prototype"):
                await builder.build(PROJECT)

    assert requests[0] == ("POST", "/v1/agents/sessions")
    assert requests[-1] == ("DELETE", "/v1/agents/sessions/build_session")
    assert (("POST", "/v1/agents/sessions/build_session/events") in requests) == (outcome == "disconnected")
    assert (("GET", "/v1/agents/sessions/build_session/turns/turn_1/items") in requests) == (outcome == "saved-output")
