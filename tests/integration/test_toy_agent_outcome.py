"""Check the example's work by observing the tools that actually executed."""

import json
from pathlib import Path

import pytest
from langchain_core.language_models.fake_chat_models import FakeMessagesListChatModel
from langchain_core.messages import AIMessage
from langchain_core.tools import tool

from examples.toy_agent.agent import build_agent
from examples.toy_agent.run import SUCCESS_TASK
from examples.toy_agent.scripted_model import ScriptedModel
from examples.toy_agent.tools import add_numbers, lookup_item

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "lookup_alpha.json"
CLAIM = 'Catalog record: {"key": "alpha", "label": "Alpha"}. Sum: 5.'


def observe_run(model, lookup=lookup_item.invoke, add=add_numbers.invoke):
    calls = []

    @tool("lookup_item")
    def observed_lookup(key: str) -> dict | None:
        """Look up the requested key and record the returned record."""
        args = {"key": key}
        result = lookup(args)
        calls.append(("lookup_item", args, result))
        return result

    @tool("add_numbers")
    def observed_add(a: int, b: int) -> int:
        """Add the requested numbers and record the returned sum."""
        args = {"a": a, "b": b}
        result = add(args)
        calls.append(("add_numbers", args, result))
        return result

    agent = build_agent(model, tools=[observed_lookup, observed_add])
    state = agent.invoke(
        {"messages": [{"role": "user", "content": SUCCESS_TASK}]},
        config={"recursion_limit": 12},
    )
    return calls, state["messages"][-1].text


def assert_outcome(calls):
    assert [name for name, _, _ in calls] == ["lookup_item", "add_numbers"], (
        "required calls"
    )
    (_, lookup_args, record), (_, add_args, total) = calls
    assert lookup_args == {"key": "alpha"}, "lookup input"
    assert record == json.loads(FIXTURE.read_text()), "lookup result"
    assert add_args == {"a": 2, "b": 3}, "addition inputs"
    assert type(total) is int and total == 5, "addition result"


def test_genuine_success():
    calls, _ = observe_run(ScriptedModel())
    assert_outcome(calls)


class ClaimingModel(FakeMessagesListChatModel):
    """Finish with the same success claim regardless of the tools' replies."""

    def bind_tools(self, tools, **kwargs):
        return self


@pytest.mark.parametrize(
    ("fault", "reason"),
    [
        ("skip addition", "required calls"),
        ("wrong inputs", "addition inputs"),
        ("wrong lookup", "lookup result"),
        ("wrong sum", "addition result"),
    ],
)
def test_false_claim_fails_outcome(fault, reason):
    responses = [
        AIMessage(
            content="",
            tool_calls=[
                {"id": "lookup", "name": "lookup_item", "args": {"key": "alpha"}}
            ],
        )
    ]
    if fault != "skip addition":
        args = {"a": 1, "b": 4} if fault == "wrong inputs" else {"a": 2, "b": 3}
        responses.append(
            AIMessage(
                content="",
                tool_calls=[{"id": "sum", "name": "add_numbers", "args": args}],
            )
        )
    responses.append(AIMessage(content=CLAIM))
    lookup = (
        (lambda args: {"key": "alpha", "label": "Wrong"})
        if fault == "wrong lookup"
        else lookup_item.invoke
    )
    add = (lambda args: 9) if fault == "wrong sum" else add_numbers.invoke
    calls, answer = observe_run(ClaimingModel(responses=responses), lookup, add)
    assert answer == CLAIM
    with pytest.raises(AssertionError, match=reason):
        assert_outcome(calls)
