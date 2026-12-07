"""Build the example agent around a caller-supplied chat model."""

from langchain.agents import create_agent
from langchain_core.language_models import BaseChatModel
from langchain_core.tools import BaseTool

from .tools import add_numbers, fail_demo, lookup_item


def build_agent(model: BaseChatModel, *, tools: list[BaseTool] | None = None):
    """Attach the example tools to a model using LangChain's agent loop."""
    return create_agent(
        model=model,
        tools=[lookup_item, add_numbers, fail_demo] if tools is None else tools,
        system_prompt="Use the requested tools and answer briefly from their results.",
    )
