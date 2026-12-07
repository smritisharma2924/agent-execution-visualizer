"""Offline tool-calling model for the toy agent scenarios."""

import json
from typing import Literal
from uuid import uuid4

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import (
    AIMessage,
    BaseMessage,
    HumanMessage,
    SystemMessage,
    ToolMessage,
)
from langchain_core.outputs import ChatGeneration, ChatResult
from langchain_core.tools import BaseTool
from pydantic import ValidationError

LOOKUP = "lookup_item"
ADD = "add_numbers"
FAIL = "fail_demo"
SLOW = "slow_demo"
ARGUMENTS = {LOOKUP: {"key": "alpha"}, ADD: {"a": 2, "b": 3}, FAIL: {}, SLOW: {}}
STEPS = {"success": (LOOKUP, ADD), "failure": (FAIL,), "slow": (SLOW,)}


class ScriptedModelError(ValueError):
    """A fixed diagnostic about the example's tool or message contract."""


def _request(name: str) -> AIMessage:
    return AIMessage(
        content="",
        tool_calls=[{"name": name, "args": ARGUMENTS[name], "id": str(uuid4())}],
    )


def _read_reply(request: AIMessage, reply: ToolMessage, name: str):
    if len(request.tool_calls) != 1:
        raise ScriptedModelError(f"Expected one scripted {name} request.")
    call = request.tool_calls[0]
    if (
        call["name"] != name
        or call["args"] != ARGUMENTS[name]
        or not call["id"]
        or reply.tool_call_id != call["id"]
        or reply.name != name
        or reply.status != "success"
    ):
        raise ScriptedModelError(f"Expected a matching successful {name} reply.")
    try:
        return json.loads(reply.content)
    except (TypeError, ValueError):
        raise ScriptedModelError(f"Invalid scripted {name} result.") from None


class ScriptedModel(BaseChatModel):
    """Choose each action from this invocation's message history."""

    scenario: Literal["success", "failure", "slow"] = "success"

    @property
    def _llm_type(self) -> str:
        return "toy-scripted"

    def bind_tools(self, tools, *, tool_choice=None, **kwargs):
        available = {tool.name: tool for tool in tools if isinstance(tool, BaseTool)}
        for name in STEPS[self.scenario]:
            args = ARGUMENTS[name]
            if name not in available:
                raise ScriptedModelError(f"Scripted mode requires the {name} tool.")
            schema = available[name].get_input_schema()
            if not args.keys() <= schema.model_fields.keys():
                raise ScriptedModelError(f"Incompatible scripted {name} arguments.")
            try:
                schema.model_validate(args)
            except ValidationError:
                raise ScriptedModelError(
                    f"Incompatible scripted {name} arguments."
                ) from None
        return self.bind(scripted_tools_bound=True)

    def _generate(
        self,
        messages: list[BaseMessage],
        stop=None,
        run_manager=None,
        *,
        scripted_tools_bound=False,
        **kwargs,
    ) -> ChatResult:
        if not scripted_tools_bound:
            raise ScriptedModelError("Scripted mode requires bound example tools.")
        if messages and isinstance(messages[0], SystemMessage):
            messages = messages[1:]
        match messages:
            case [HumanMessage()]:
                response = _request(STEPS[self.scenario][0])
            case [HumanMessage(), AIMessage() as request, ToolMessage() as reply] if (
                self.scenario == "slow"
            ):
                seconds = _read_reply(request, reply, SLOW)
                if type(seconds) is not int:
                    raise ScriptedModelError("Invalid scripted slow_demo result.")
                response = AIMessage(
                    content=f"Slow tool completed after {seconds} seconds."
                )
            case [
                HumanMessage(),
                AIMessage() as lookup,
                ToolMessage() as record,
                *rest,
            ] if self.scenario == "success":
                item = _read_reply(lookup, record, LOOKUP)
                if not isinstance(item, dict) or not all(
                    isinstance(item.get(field), str) for field in ("key", "label")
                ):
                    raise ScriptedModelError("Invalid scripted lookup_item result.")
                match rest:
                    case []:
                        response = _request(ADD)
                    case [AIMessage() as addition, ToolMessage() as total]:
                        value = _read_reply(addition, total, ADD)
                        if type(value) is not int:
                            raise ScriptedModelError(
                                "Invalid scripted add_numbers result."
                            )
                        response = AIMessage(
                            content=f"Catalog record: {json.dumps(item)}. Sum: {value}."
                        )
                    case _:
                        raise ScriptedModelError(
                            "Unexpected scripted addition history."
                        )
            case _:
                raise ScriptedModelError(
                    f"Unexpected scripted {self.scenario} history."
                )
        return ChatResult(generations=[ChatGeneration(message=response)])
