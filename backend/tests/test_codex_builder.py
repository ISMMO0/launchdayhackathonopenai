import json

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
        assert json.loads(body["input"]) == {"idea": PROJECT["idea"], "location": "Paris", "analysis": None, "competitors": []}
        assert body["agent"]["model"] == "test-codex-model"
        assert "Write natural customer copy." in body["agent"]["instructions"]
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
        builder = CodexBuilder(client, "test-codex-model")
        if outcome in {"completed", "saved-output"}:
            assert (await builder.build(PROJECT)).model_dump() == SITE
        else:
            with pytest.raises(ValueError, match="completed website prototype"):
                await builder.build(PROJECT)

    assert requests[0] == ("POST", "/v1/agents/sessions")
    assert requests[-1] == ("DELETE", "/v1/agents/sessions/build_session")
    assert (("POST", "/v1/agents/sessions/build_session/events") in requests) == (outcome == "disconnected")
    assert (("GET", "/v1/agents/sessions/build_session/turns/turn_1/items") in requests) == (outcome == "saved-output")
