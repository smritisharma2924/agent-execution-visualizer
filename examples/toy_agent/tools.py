"""Deterministic tools for the example agent."""

import sys
from threading import Event

from langchain.tools import tool
from langchain_core.tools import BaseTool

_CATALOG = {"alpha": "Alpha"}
SLOW_SECONDS = 10


class DemoToolError(Exception):
    """The intentional failure raised by the demo tool."""


@tool
def lookup_item(key: str) -> dict[str, str] | None:
    """Look up an exact, case-sensitive catalog key, returning None for a miss."""
    if key in _CATALOG:
        return {"key": key, "label": _CATALOG[key]}
    return None


@tool
def add_numbers(a: int, b: int) -> int:
    """Return the sum of two integers."""
    return a + b


@tool
def fail_demo() -> None:
    """Raise DemoToolError to demonstrate a failed tool call."""
    raise DemoToolError("Demo tool failed.")


def make_slow_tool(cancelled: Event) -> BaseTool:
    """Bind the slow tool to its own invocation's cancellation event."""

    @tool
    def slow_demo() -> int:
        """Wait ten seconds and return the number of seconds waited."""
        print("SLOW_TOOL_READY", file=sys.stderr, flush=True)
        if cancelled.wait(SLOW_SECONDS):
            raise KeyboardInterrupt
        return SLOW_SECONDS

    return slow_demo
