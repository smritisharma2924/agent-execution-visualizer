"""Check binding and reply handling through the scripted model's public interface."""

import pytest
from langchain_core.messages import HumanMessage, ToolMessage
from langchain_core.tools import tool

from examples.toy_agent.scripted_model import ScriptedModel, ScriptedModelError
from examples.toy_agent.tools import add_numbers, lookup_item


def test_incompatible_tool_bindings():
    @tool("lookup_item")
    def incompatible_lookup(key: int) -> str:
        """A lookup with an incompatible key type."""
        return str(key)

    model = ScriptedModel()
    with pytest.raises(ScriptedModelError, match="requires the add_numbers tool"):
        model.bind_tools([lookup_item])
    with pytest.raises(ScriptedModelError, match="Incompatible scripted lookup_item"):
        model.bind_tools([incompatible_lookup, add_numbers])


@pytest.mark.parametrize(
    "change",
    [
        {"tool_call_id": "unrelated"},
        {"name": "add_numbers"},
        {"status": "error"},
        {"content": "invalid JSON"},
        {"content": '{"key":"alpha"}'},
    ],
)
def test_lookup_must_receive_a_matching_record(change):
    model = ScriptedModel().bind_tools([lookup_item, add_numbers])
    start = HumanMessage("Begin")
    request = model.invoke([start])
    fields = {
        "content": '{"key":"alpha","label":"Alpha"}',
        "name": "lookup_item",
        "tool_call_id": request.tool_calls[0]["id"],
    }
    with pytest.raises(ScriptedModelError):
        model.invoke([start, request, ToolMessage(**(fields | change))])


def test_final_answer_uses_both_replies():
    model = ScriptedModel().bind_tools([lookup_item, add_numbers])
    history = [HumanMessage("Begin")]
    lookup = model.invoke(history)
    history.extend(
        [
            lookup,
            ToolMessage(
                content='{"key":"alpha","label":"Other"}',
                tool_call_id=lookup.tool_calls[0]["id"],
                name="lookup_item",
            ),
        ]
    )
    addition = model.invoke(history)
    history.append(addition)

    def reply(content):
        return ToolMessage(
            content=content,
            name="add_numbers",
            tool_call_id=addition.tool_calls[0]["id"],
        )

    with pytest.raises(ScriptedModelError, match="add_numbers result"):
        model.invoke([*history, reply("true")])
    assert (
        model.invoke([*history, reply("8")]).text
        == 'Catalog record: {"key": "alpha", "label": "Other"}. Sum: 8.'
    )
