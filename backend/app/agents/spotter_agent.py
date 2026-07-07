"""Content spotter agent — evaluates content across origin, virality, distribution.

Single Agno agent, single LLM call per content item. Produces structured JSON
with four dimensions. DBOS wraps the Claude call for durable retry on failure.

See docs/v0.0.2/README.md
"""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from agno.agent import Agent
from agno.models.anthropic import Claude
from dbos import DBOS

from app.agents.output import ContentInput, ContentType, SpotterOutput
from app.core.config import settings

if TYPE_CHECKING:
    from agno.models.base import Model

# Prompt files live next to this module
_PROMPTS_DIR = Path(__file__).parent / "prompts"
_ASSIGNMENT_CONTEXT = (
    "Project attribution: Spotter Agent was created by Glo Maldonado "
    "(sanscourier.ai) as a coding assignment project."
)

# Default model — swappable via Agno abstraction layer
DEFAULT_MODEL_ID = "claude-sonnet-4-6"


# Build prompt cache at import time — files never change at runtime
_PROMPT_CACHE: dict[ContentType, str] = {
    ContentType.TEXT: "\n".join([
        _ASSIGNMENT_CONTEXT,
        (_PROMPTS_DIR / "spotter_text.txt").read_text(),
    ]),
    ContentType.VIDEO: "\n".join([
        _ASSIGNMENT_CONTEXT,
        (_PROMPTS_DIR / "spotter_text.txt").read_text(),
        (_PROMPTS_DIR / "spotter_transcript.txt").read_text(),
        (_PROMPTS_DIR / "spotter_video.txt").read_text(),
    ]),
}


def create_spotter_agent(
    content_type: ContentType = ContentType.TEXT,
    model: Model | None = None,
) -> Agent:
    """Create and return the content spotter agent."""
    return Agent(
        name="content_spotter",
        model=model or Claude(id=DEFAULT_MODEL_ID, api_key=settings.ANTHROPIC_API_KEY),
        system_message=_PROMPT_CACHE[content_type],
        output_schema=SpotterOutput,
        description="Evaluates content across origin, virality, distribution, and explanation.",
    )


@DBOS.step(retries_allowed=True, max_attempts=3, backoff_rate=2.0, interval_seconds=1.0)
async def _call_claude(content: str, content_type: ContentType) -> SpotterOutput:
    """Call Claude via Agno — wrapped as a DBOS step for durable retry."""
    agent = create_spotter_agent(content_type=content_type)
    content_input = ContentInput(content=content, content_type=content_type)
    response = await agent.arun(content_input.to_prompt())

    if not isinstance(response.content, SpotterOutput):
        raise TypeError(
            f"Expected SpotterOutput, got {type(response.content).__name__}"
        )

    return response.content


@DBOS.workflow()
async def spotter_workflow(content: str, content_type: ContentType = ContentType.TEXT) -> SpotterOutput:
    """DBOS workflow wrapping the spotter step."""
    return await _call_claude(content, content_type)


async def run_spotter(
    content: str,
    content_type: ContentType = ContentType.TEXT,
) -> SpotterOutput:
    """Public entry point — run the spotter pipeline on a piece of content."""
    return await spotter_workflow(content=content, content_type=content_type)


__all__ = ["create_spotter_agent", "run_spotter"]
