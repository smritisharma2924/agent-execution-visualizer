"""Verify the example CLI without contacting a provider."""

import json
import os
import select
import signal
import subprocess
import sys
from pathlib import Path
from time import monotonic
from types import SimpleNamespace
from unittest.mock import Mock

import httpx
import httpx2
import pytest
from langchain_core.exceptions import (
    ModelAPIError,
    ModelAuthenticationError,
    ModelInvalidRequestError,
    ModelNotFoundError,
    ModelPermissionDeniedError,
    ModelRateLimitError,
)
from langchain_core.language_models.fake_chat_models import FakeMessagesListChatModel
from langchain_core.messages import AIMessage, ToolMessage
from langgraph.errors import GraphRecursionError

from examples.toy_agent import run
from examples.toy_agent.tools import DemoToolError

ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.parametrize(
    ("args", "status", "expected"),
    [
        (["--help"], 0, "--scenario"),
        ([], 2, "--mode"),
        (
            ["--mode", "scripted"],
            0,
            'Catalog record: {"key": "alpha", "label": "Alpha"}. Sum: 5.',
        ),
        (
            ["--mode", "scripted", "--scenario", "failure"],
            1,
            "DemoToolError: Demo tool failed.",
        ),
        (["--mode", "live", "--scenario", "slow"], 1, "AGENT_MODEL"),
        (["--mode", "live"], 1, "AGENT_MODEL"),
    ],
)
def test_module_entry_point(tmp_path, args, status, expected):
    result = subprocess.run(
        [sys.executable, "-m", "examples.toy_agent.run", *args],
        check=False,
        cwd=tmp_path,
        env={"PYTHONPATH": str(ROOT), "PATH": os.defpath},
        capture_output=True,
        text=True,
    )
    assert result.returncode == status
    assert expected in (result.stdout if status == 0 else result.stderr)
    if args and args[-1] == "failure":
        assert not result.stdout
        assert result.stderr.strip() == expected
    if args == ["--mode", "scripted"]:
        assert result.stderr.splitlines() == [
            "Completed tool: lookup_item",
            "Completed tool: add_numbers",
        ]


def test_scripted_binding_failure_reaches_cli(monkeypatch, capsys):
    monkeypatch.setattr(run, "build_agent", lambda model: model.bind_tools([]))
    assert run.main(["--mode", "scripted"]) == 1
    assert capsys.readouterr() == ("", "Scripted mode requires the lookup_item tool.\n")


def test_scripted_failure_escapes_agent():
    with pytest.raises(DemoToolError) as failure:
        run.run_scenario(run.ScriptedModel(scenario="failure"), "failure")
    assert type(failure.value) is DemoToolError


def test_interrupt_slow_tool_after_marker(tmp_path):
    with subprocess.Popen(
        [
            sys.executable,
            "-m",
            "examples.toy_agent.run",
            "--mode",
            "scripted",
            "--scenario",
            "slow",
        ],
        cwd=tmp_path,
        env={"PYTHONPATH": str(ROOT), "PATH": os.defpath},
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    ) as child:
        try:
            assert select.select([child.stderr], [], [], 15)[0], (
                "Timed out waiting for slow tool"
            )
            assert child.stderr.readline().strip() == "SLOW_TOOL_READY"
            child.send_signal(signal.SIGINT)
            out, err = child.communicate(timeout=3)
            assert child.returncode == 130
            assert not out
            assert err.strip() == "Interrupted."
        finally:
            if child.poll() is None:
                child.kill()
                child.communicate()


@pytest.mark.parametrize("scenario", ["failure", "slow"])
def test_live_scenario_routing(monkeypatch, capsys, scenario):
    # Stand in for Gemini but execute the scenario through the real builder.
    monkeypatch.setattr(
        run, "load_live_model", lambda: run.ScriptedModel(scenario=scenario)
    )
    previous = signal.getsignal(signal.SIGINT)
    started = monotonic()
    status = run.main(["--mode", "live", "--scenario", scenario])
    elapsed = monotonic() - started
    out, err = capsys.readouterr()
    if scenario == "failure":
        assert (status, out, err) == (1, "", "DemoToolError: Demo tool failed.\n")
    else:
        assert status == 0
        assert elapsed >= 10, f"Slow scenario finished after only {elapsed:.2f}s"
        assert out.strip() == "Slow tool completed after 10 seconds."
        assert err.splitlines() == ["SLOW_TOOL_READY", "Completed tool: slow_demo"]
        assert signal.getsignal(signal.SIGINT) == previous


def test_live_configuration(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".env").write_text(
        "AGENT_MODEL=google_genai:file-model\nGOOGLE_API_KEY=fixture\n"
    )
    monkeypatch.setenv("AGENT_MODEL", "google_genai:shell-model")
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    constructor = Mock()
    monkeypatch.setitem(
        sys.modules,
        "langchain_google_genai",
        SimpleNamespace(ChatGoogleGenerativeAI=constructor),
    )
    assert run.load_live_model() is constructor.return_value
    constructor.assert_called_once_with(
        model="shell-model", api_key="fixture", vertexai=False, max_retries=1
    )


def test_scripted_agent_repeats_the_tool_sequence():
    graph = run.build_agent(run.ScriptedModel())
    expected_item = json.loads((ROOT / "tests/fixtures/lookup_alpha.json").read_text())
    for _ in range(2):
        state = graph.invoke(
            {"messages": [{"role": "user", "content": run.SUCCESS_TASK}]},
            config={"recursion_limit": 12},
        )
        _, lookup, item, addition, total, final = state["messages"]
        assert isinstance(lookup, AIMessage) and isinstance(addition, AIMessage)
        (lookup_call,) = lookup.tool_calls
        (add_call,) = addition.tool_calls
        assert (lookup_call["name"], lookup_call["args"]) == (
            "lookup_item",
            {"key": "alpha"},
        )
        assert (add_call["name"], add_call["args"]) == ("add_numbers", {"a": 2, "b": 3})
        assert (
            lookup_call["id"] and add_call["id"] and lookup_call["id"] != add_call["id"]
        )
        for reply, call in ((item, lookup_call), (total, add_call)):
            assert isinstance(reply, ToolMessage)
            assert (reply.tool_call_id, reply.name, reply.status) == (
                call["id"],
                call["name"],
                "success",
            )
        assert json.loads(item.content) == expected_item
        assert json.loads(total.content) == 5
        assert isinstance(final, AIMessage) and not final.tool_calls
        assert (
            final.text == 'Catalog record: {"key": "alpha", "label": "Alpha"}. Sum: 5.'
        )


@pytest.mark.parametrize(
    ("model", "key", "expected"),
    [
        ("other:private-text", "private-key", "AGENT_MODEL"),
        ("google_genai:", "private-key", "AGENT_MODEL"),
        ("google_genai:demo", "", "GOOGLE_API_KEY"),
        ("google_genai:demo", "private-key", "--extra live"),
    ],
)
def test_setup_errors_are_safe(tmp_path, monkeypatch, capsys, model, key, expected):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("AGENT_MODEL", model)
    monkeypatch.setenv("GOOGLE_API_KEY", key)
    monkeypatch.setitem(sys.modules, "langchain_google_genai", None)
    assert run.main(["--mode", "live"]) == 1
    out, err = capsys.readouterr()
    assert not out
    assert expected in err
    assert "private" not in err


def test_default_task_limit_and_evidence(monkeypatch, capsys):
    graph = Mock()
    graph.invoke.return_value = {
        "messages": [
            AIMessage(
                content="",
                tool_calls=[
                    {"name": "add_numbers", "args": {"a": 2, "b": 3}, "id": "sum"}
                ],
            ),
            ToolMessage(content="unrelated", name="lookup_item", tool_call_id="other"),
            ToolMessage(content="5", name="add_numbers", tool_call_id="sum"),
            AIMessage(content=[{"type": "text", "text": "The sum is 5."}]),
        ]
    }
    monkeypatch.setattr(run, "load_live_model", lambda: "fixture-model")
    builder = Mock(return_value=graph)
    monkeypatch.setattr(run, "build_agent", builder)
    assert run.main(["--mode", "live"]) == 0
    builder.assert_called_once_with("fixture-model")
    graph.invoke.assert_called_once_with(
        {"messages": [{"role": "user", "content": run.SUCCESS_TASK}]},
        config={"recursion_limit": 12},
    )
    assert capsys.readouterr() == ("The sum is 5.\n", "Completed tool: add_numbers\n")


@pytest.mark.parametrize(
    ("scenario", "tool_name"), [("failure", "fail_demo"), ("slow", "slow_demo")]
)
def test_live_task_requests_tool_but_only_reports_observed_calls(
    monkeypatch, capsys, scenario, tool_name
):
    graph = Mock()
    graph.invoke.return_value = {"messages": [AIMessage(content="Finished.")]}
    monkeypatch.setattr(run, "load_live_model", Mock())
    monkeypatch.setattr(run, "build_agent", Mock(return_value=graph))
    assert run.main(["--mode", "live", "--scenario", scenario]) == 0
    task = graph.invoke.call_args.args[0]["messages"][0]["content"]
    assert tool_name in task
    assert capsys.readouterr() == ("Finished.\n", "")


def test_real_agent_executes_requested_tool(monkeypatch, capsys):
    # The canned messages replace the provider. LangChain dispatches the real tool.
    model = FakeMessagesListChatModel(
        responses=[
            AIMessage(
                content="",
                invalid_tool_calls=[{"id": "bad", "name": "lookup_item", "args": "{"}],
                tool_calls=[
                    {"name": "add_numbers", "args": {"a": 2, "b": 3}, "id": "sum"}
                ],
            ),
            AIMessage(content="Done."),
        ]
    )
    monkeypatch.setattr(type(model), "bind_tools", lambda self, tools, **kwargs: self)
    assert run.run_success(model) == "Done."
    assert capsys.readouterr().err == "Completed tool: add_numbers\n"


def test_malformed_final_tool_call_fails_even_with_text(monkeypatch, capsys):
    model = FakeMessagesListChatModel(
        responses=[
            AIMessage(
                content="I'll look that up.",
                invalid_tool_calls=[
                    {
                        "id": "bad",
                        "name": "lookup_item",
                        "args": '{"key":"private-value',
                    }
                ],
            )
        ]
    )
    monkeypatch.setattr(type(model), "bind_tools", lambda self, tools, **kwargs: self)
    monkeypatch.setattr(run, "load_live_model", lambda: model)
    assert run.main(["--mode", "live"]) == 1
    assert capsys.readouterr() == ("", "The model returned a malformed tool request.\n")


@pytest.mark.parametrize(
    ("failure", "expected"),
    [
        (RuntimeError("secret"), "Live run failed"),
        (GraphRecursionError("secret"), "12-step"),
        (ModelRateLimitError("secret"), "quota"),
        (ModelAuthenticationError("secret"), "401"),
        (ModelPermissionDeniedError("secret"), "403"),
        (ModelNotFoundError("secret"), "404"),
        (ModelInvalidRequestError("secret"), "400"),
        (httpx.ConnectError("secret"), "connection"),
        (httpx2.ConnectError("secret"), "connection"),
    ],
)
def test_fatal_errors_are_safe(monkeypatch, capsys, failure, expected):
    monkeypatch.setattr(run, "load_live_model", Mock(side_effect=failure))
    assert run.main(["--mode", "live"]) == 1
    out, err = capsys.readouterr()
    assert not out
    assert expected in err
    assert "secret" not in err


@pytest.mark.parametrize(("code", "suffix"), [(503, " (HTTP 503)"), ("secret", "")])
def test_provider_error_displays_only_numeric_status(monkeypatch, capsys, code, suffix):
    error = ModelAPIError("secret response body")
    error.code = code
    monkeypatch.setattr(run, "load_live_model", Mock(side_effect=error))
    assert run.main(["--mode", "live"]) == 1
    assert capsys.readouterr().err == f"Gemini reported a provider API error{suffix}.\n"
