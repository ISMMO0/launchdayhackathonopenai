"""One bounded reference-search call, followed by a portable, versioned design skill bundle."""
import hashlib
import json
from pathlib import Path
from typing import Annotated

from openai.lib._parsing._responses import type_to_text_format_param
from pydantic import Field

from .config import STAGE_BUDGETS
from .live import read_output, response_sources
from .models import ModelOutput
from .store import now

SKILLS = Path(__file__).with_name('skills') / 'mvp-website'


class Reference(ModelOutput):
    url: str
    observation: Annotated[str, Field(max_length=600)]


class DesignBrief(ModelOutput):
    business_type: Annotated[str, Field(max_length=200)]
    audience: Annotated[str, Field(max_length=400)]
    conversion_goal: Annotated[str, Field(max_length=400)]
    art_direction: Annotated[str, Field(max_length=1200)]
    typography: Annotated[str, Field(max_length=400)]
    palette: Annotated[str, Field(max_length=400)]
    layout: Annotated[str, Field(max_length=800)]
    interactions: Annotated[str, Field(max_length=600)]
    sections: Annotated[list[str], Field(max_length=10)]
    constraints: Annotated[list[str], Field(max_length=10)]
    references: Annotated[list[Reference], Field(max_length=3)]


def skill_bundle() -> dict[str, str]:
    """Read every time: edits become effective on the next build; never rely on host skill paths."""
    return {name: (SKILLS / name).read_text() for name in ('SKILL.md', 'redesign.md', 'ux.md', 'research.md')}


def skill_hash(bundle: dict[str, str]) -> str:
    return hashlib.sha256(json.dumps(bundle, sort_keys=True).encode()).hexdigest()


class WebsiteDesigner:
    def __init__(self, client, model: str):
        self.client, self.model = client, model

    async def prepare(self, brief: dict, bundle: dict[str, str]) -> dict:
        tokens, seconds = STAGE_BUDGETS['website_design']
        response = await self.client.responses.create(
            model=self.model, instructions=bundle['research.md'],
            input=json.dumps(brief, ensure_ascii=False, default=str),
            text={'format': type_to_text_format_param(DesignBrief)}, reasoning={'effort': 'low'},
            tools=[{'type': 'web_search', 'search_context_size': 'low'}], tool_choice='required',
            max_tool_calls=2, include=['web_search_call.action.sources'],
            max_output_tokens=tokens, timeout=seconds, store=False)
        design = read_output(response, DesignBrief, 'website_design').model_dump()
        sources = response_sources(response, now())
        # Never pass a fabricated reference URL to the code generator or display it as researched.
        design['references'] = [r | {'method': sources[r['url']].method}
                                for r in design['references'] if r['url'] in sources]
        return design
