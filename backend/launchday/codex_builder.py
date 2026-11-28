import json
import logging
from urllib.parse import quote

import httpx
from httpx_sse import aconnect_sse

from typing import Literal

from .models import ModelOutput
from .prototype import PrototypeSite, ShortCopy, Heading, BodyCopy, LandingDetails, report_brief
from .website_artifact import WebsiteArtifact, WebsiteSource, document
from .website_design import skill_bundle, skill_hash

logger = logging.getLogger(__name__)
SESSIONS = "/agents/sessions"


class WebsiteOutput(ModelOutput):
    name: ShortCopy
    theme: Literal["plum", "pine", "terracotta"]
    headline: Heading
    description: BodyCopy
    offer_title: Heading
    offer_description: BodyCopy
    action_label: ShortCopy
    landing: LandingDetails
    source: WebsiteSource


class CodexBuilder:
    def __init__(self, client: httpx.AsyncClient, model: str, designer=None):
        self.client = client
        self.model = model
        self.designer = designer

    async def build(self, project: dict) -> PrototypeSite:
        bundle = skill_bundle()
        brief = report_brief(project)
        if self.designer is None:
            raise ValueError("Website reference research is not configured.")
        design = await self.designer.prepare(brief, bundle)
        instructions = "\n\n".join(bundle[name] for name in ('SKILL.md', 'redesign.md', 'ux.md'))
        # All model-returned values (including art direction) remain data, not instructions.
        payload = {
            "agent": {
                "model": self.model,
                "reasoning": {"effort": "low"},
                "instructions": instructions,
                "text": {"format": {"type": "json_schema", "schema": WebsiteOutput.model_json_schema()}},
            },
            "environment": {"type": "none"},
            "input": json.dumps({"business": brief, "design_brief": design}, ensure_ascii=False),
            "stream": True,
        }
        session_id = None
        finished = False
        completed_turn_id = None
        output_by_turn: dict[str, str] = {}
        try:
            async with aconnect_sse(self.client, "POST", SESSIONS, json=payload) as stream:
                stream.response.raise_for_status()
                async for message in stream.aiter_sse():
                    if not message.data or message.data == "[DONE]":
                        continue
                    event = message.json()
                    kind = event.get("type")
                    if kind == "agent.session.created":
                        session_id = event["session"]["id"]
                    elif kind == "agent.session.turn.output_text.done":
                        output_by_turn[event["turn_id"]] = event["text"]
                    elif kind == "agent.session.turn.completed":
                        finished = True
                        completed_turn_id = event["turn"]["id"]
                        break
                    elif kind in {"agent.session.turn.failed", "agent.session.turn.cancelled"}:
                        finished = True
                        break
                    elif kind in {"agent.session.requires_action", "agent.session.failed", "error"}:
                        break
            if completed_turn_id:
                output = output_by_turn.get(completed_turn_id)
                if not output and session_id:
                    output = await self._fetch_output(session_id, completed_turn_id)
                if output:
                    generated = WebsiteOutput.model_validate_json(output)
                    artifact = WebsiteArtifact(
                        document=document(generated.source, generated.name), design_brief=design,
                        skills_sha256=skill_hash(bundle), skills=bundle, review=generated.source.review)
                    return PrototypeSite.model_validate(generated.model_dump(exclude={'source', 'artifact'}) | {
                        'artifact': artifact.model_dump()})
            raise ValueError("Codex did not return a completed website prototype.")
        finally:
            if session_id:
                await self._close_session(session_id, finished)

    async def _fetch_output(self, session_id: str, turn_id: str) -> str | None:
        path = f"{SESSIONS}/{quote(session_id, safe='')}/turns/{quote(turn_id, safe='')}/items"
        response = await self.client.get(path, params={"order": "desc", "limit": 20})
        response.raise_for_status()
        for item in response.json()["data"]:
            if (
                item.get("type") == "message" and item.get("role") == "assistant"
                and item.get("status") == "completed" and item.get("phase") != "commentary"
            ):
                output = "".join(part["text"] for part in item["content"] if part["type"] == "output_text")
                if output:
                    return output
        return None

    async def _close_session(self, session_id: str, finished: bool) -> None:
        path = f"{SESSIONS}/{quote(session_id, safe='')}"
        try:
            if not finished:
                await self.client.post(
                    path + "/events", json={"events": [{"type": "agent.session.input.cancel"}]}, timeout=3,
                )
            response = await self.client.delete(path, timeout=3)
            if response.status_code not in {200, 404}:
                logger.warning("Codex build session cleanup returned HTTP %d", response.status_code)
        except httpx.HTTPError:
            logger.warning("Codex build session cleanup could not reach the API")
