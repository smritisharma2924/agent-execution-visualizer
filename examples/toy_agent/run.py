"""Run the example agent from the repository checkout."""

import argparse
import os
import sys
from pathlib import Path

import httpx
import httpx2
from dotenv import load_dotenv
from langchain_core.exceptions import (
    ModelAPIError,
    ModelAuthenticationError,
    ModelInvalidRequestError,
    ModelNotFoundError,
    ModelPermissionDeniedError,
    ModelRateLimitError,
)
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, ToolMessage
from langgraph.errors import GraphRecursionError

from .agent import build_agent
from .scripted_model import ScriptedModel, ScriptedModelError

SUCCESS_TASK = (
    "Use lookup_item to look up alpha and add_numbers to add 2 and 3. "
    "Report the catalog record and the sum."
)


class RunnerError(Exception):
    """A fixed diagnostic suitable for display in the terminal."""


def load_live_model() -> BaseChatModel:
    load_dotenv(Path.cwd() / ".env", override=False)
    provider, _, model = os.getenv("AGENT_MODEL", "").strip().partition(":")
    if provider != "google_genai" or not model.strip() or ":" in model:
        raise RunnerError(
            "Set AGENT_MODEL to google_genai:<model> in .env or the shell."
        )
    key = os.getenv("GOOGLE_API_KEY", "").strip()
    if not key:
        raise RunnerError("Set GOOGLE_API_KEY in .env or the shell for live mode.")
    try:
        from langchain_google_genai import ChatGoogleGenerativeAI
    except ModuleNotFoundError as exc:
        if exc.name != "langchain_google_genai":
            raise
        raise RunnerError(
            "Install the Gemini integration with uv sync --locked --extra live."
        ) from exc
    return ChatGoogleGenerativeAI(
        model=model, api_key=key, vertexai=False, max_retries=1
    )


def run_success(model: BaseChatModel) -> str:
    state = build_agent(model).invoke(
        {"messages": [{"role": "user", "content": SUCCESS_TASK}]},
        config={"recursion_limit": 12},
    )
    messages = state["messages"]
    final = messages[-1] if messages else None
    if not isinstance(final, AIMessage) or final.tool_calls or not final.text.strip():
        raise RunnerError("The agent finished without a final assistant answer.")

    # Report evidence for the smoke check without printing tool payloads.
    requested = {}
    for message in messages:
        if isinstance(message, AIMessage):
            for call in message.tool_calls:
                if call.get("id") and call["name"] in {"lookup_item", "add_numbers"}:
                    requested[call["id"]] = call["name"]
        elif isinstance(message, ToolMessage) and message.status == "success":
            name = requested.pop(message.tool_call_id, None)
            if name and name == message.name:
                print(f"Completed tool: {name}", file=sys.stderr)
    return final.text


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", required=True, choices=("scripted", "live"))
    parser.add_argument(
        "--scenario", default="success", choices=("success", "failure", "slow")
    )
    args = parser.parse_args(argv)
    if args.scenario != "success":
        parser.error(f"The {args.scenario} scenario becomes available in M1.4.")
    try:
        model = ScriptedModel() if args.mode == "scripted" else load_live_model()
        answer = run_success(model)
    except (RunnerError, ScriptedModelError) as exc:
        print(str(exc), file=sys.stderr)
    except ModelRateLimitError:
        print(
            "Gemini rate or quota limit reached. Check the project's free quota.",
            file=sys.stderr,
        )
    except ModelAuthenticationError:
        print(
            "Gemini rejected authentication (401). Check GOOGLE_API_KEY.",
            file=sys.stderr,
        )
    except ModelPermissionDeniedError:
        print(
            "Gemini denied access (403). Check the key's project and API permissions.",
            file=sys.stderr,
        )
    except ModelNotFoundError:
        print(
            "Gemini could not find the requested model (404). Check AGENT_MODEL.",
            file=sys.stderr,
        )
    except ModelInvalidRequestError:
        print(
            "Gemini rejected the generation request (400). Check the key and the model's tool-calling support.",
            file=sys.stderr,
        )
    except ModelAPIError as exc:
        code = getattr(exc, "code", None)
        status = f" (HTTP {code})" if type(code) is int and 400 <= code <= 599 else ""
        print(f"Gemini reported a provider API error{status}.", file=sys.stderr)
    except (httpx.TransportError, httpx2.TransportError):
        print(
            "Could not complete the connection to Gemini. Check the network.",
            file=sys.stderr,
        )
    except GraphRecursionError:
        print("The agent reached its 12-step limit.", file=sys.stderr)
    except Exception:  # noqa: BLE001 -- Provider exceptions can contain credentials.
        if args.mode == "scripted":
            print(
                "Scripted run failed. Check tool binding and messages.", file=sys.stderr
            )
            return 1
        print(
            "Live run failed. Check Gemini access, model availability, and network connectivity.",
            file=sys.stderr,
        )
    else:
        print(answer)
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
