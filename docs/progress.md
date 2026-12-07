# Verification progress

## M0.4 · Repeatable baseline checks

**Local M0 exit gate:** Passed on macOS arm64 with CPython 3.12.16 and uv 0.13.9. Used a temporary local checkout of the M0.3 baseline (`1256bc1`) with the M0.4 changes and its own fresh virtual environment.

| Command or review | Observed result |
|---|---|
| `uv sync --locked --group dev` | Created the environment, resolved 83 packages, and installed 75 from the locked project and development groups. |
| `uv run python -c "from pathlib import Path; import agentlab; assert Path(agentlab.__file__).resolve() == Path('src/agentlab/__init__.py').resolve()"` | The installed package resolved to this checkout’s SDK. |
| `uv run agentlab --help` | Exited successfully and listed the config command. |
| `uv run pytest -q` | Three CLI subprocess tests passed with isolated working directories and environments. |
| `uv run ruff check .` | Passed after correcting import order in the new test module. |
| `uv run ruff format --check .` | All 15 files passed. |

Reviewed the assertions against the CLI’s JSON. Without settings, capture was false and the database path resolved to `data/traces.db`. A temporary `.env` selected its own filename and enabled capture. Conflicting exports selected the shell’s filename and disabled capture. The post-install checks ran with uv offline.

**Changed files:** `tests/integration/test_config.py`, `pyproject.toml`, `.github/workflows/checks.yml`, and `docs/progress.md`. Reviewed `AGENTS.md` against the roadmap. It already covers package boundaries, privacy defaults, preservation of execution errors, and the verification commands.

**M0 closeout.** The final M0.4 commit (`eed6a30`) also passed in a fresh local clone with all three tests passing and 16 files passing the formatting check. GitHub’s Linux baseline checks passed on the milestone branch and again on `main` at merge commit `d56d7e2`. [Branch run](https://github.com/smritisharma2924/agent-execution-visualizer/actions/runs/45675578956) · [Merged PR](https://github.com/smritisharma2924/agent-execution-visualizer/pull/1) · [Main run](https://github.com/smritisharma2924/agent-execution-visualizer/actions/runs/46051530605)

**Provider-backed check:** **not run**. M0 verified installation and import of the optional provider integration.

**Next step ID:** M1.1.

## M1.1 · Deterministic example tools

Verified on `m1/example-agent` from `main` at `b013497`. The tools run directly through LangChain with a fixed in-memory catalog. An exact match returns a fresh record, a missing key returns `None`, and `fail_demo` raises `DemoToolError`.

Added `examples/toy_agent/tools.py`, the independent expected record in `tests/fixtures/lookup_alpha.json`, and direct tool tests in `tests/unit/test_toy_tools.py`. Updated `pyproject.toml` so pytest can import the checkout's example, and recorded verification in `docs/progress.md`.

Ran these checks on macOS in a temporary environment with `UV_LOCKED=true` and `UV_OFFLINE=true`.

| Command | Observed result |
|---|---|
| `uv sync --locked --group dev --quiet` | Installed the locked project and development dependencies offline. |
| `uv run pytest -q tests/unit/test_toy_tools.py` | 8 passed, covering the fixture record, isolation from caller edits, two missing keys, three sums, invalid input, and the exact failure type and message. |
| `uv run pytest -q` | 11 passed, including the three M0 configuration tests. |
| `uv run ruff check .` | All checks passed. |
| `uv run ruff format --check .` | 18 files already formatted. |
| `uv run python -c 'from examples.toy_agent.tools import add_numbers; print(add_numbers.invoke({"a": 2, "b": 3}))'` | Printed `5` and exited successfully. |

All M1.1 offline checks passed. Provider-backed check **not run**. The developer approved the local M1.1 commit on 2026-12-01. The next step ID is **M1.2**.

## M1.2 · Agent builder and command-line runner

Implemented on `m1/example-agent` from `164eafc`. The live success scenario uses the three M1.1 tools, a fixed task, and a 12-step recursion limit. The runner recognizes scripted success (M1.3) and the failure and slow scenarios (M1.4) before reading live settings.

Added `examples/toy_agent/agent.py`, `examples/toy_agent/run.py`, and `tests/integration/test_toy_agent_runner.py`. Changed `pyproject.toml`, `uv.lock`, `.env.example`, `docs/compatibility.md`, and this progress log for the Gemini live integration.

| Command or check | Observed result on macOS arm64 |
|---|---|
| `uv lock` and `uv sync --locked --group dev --extra live` | Resolved 87 packages. Installed the live extra in a temporary environment. |
| Import and initialize the locked Gemini integration with an offline fixture key | Built a LangChain agent using `langchain-google-genai` 4.5.3, `google-genai` 3.6.1, and the configured Gemini model ID. |
| `uv sync --locked --group dev` | Installed the base and development packages in a separate environment for credential-free checks. |
| `uv run pytest -q tests/integration/test_toy_agent_runner.py` | 16 passed, including a real LangChain agent loop with a test model and the real addition tool. |
| `uv run pytest -q` | 27 passed offline. |
| `uv run ruff check .` and `uv run ruff format --check .` | Lint passed. All 21 files already formatted. |
| `uv run python -m examples.toy_agent.run --mode scripted --scenario success` | Exited 2 with the M1.3 availability message. |

The first provider-backed attempt failed on the developer's Mac. The original generic error did not identify the cause. On 2026-12-02, a read-only Gemini model lookup with the configured key returned HTTP 200 and advertised generation support. A separate offline check reached the Gemini generation interface with the tool declarations.

The runner now distinguishes authentication, permissions, missing models, invalid requests, provider errors, and network transport errors using fixed diagnostics. After the diagnostic change, `.venv/bin/pytest -q` passed all 33 tests, `.venv/bin/ruff check .` passed, and `.venv/bin/ruff format --check .` reported 21 formatted files. The next numbered step after M1.2 review is **M1.3**.

On 2026-12-02, after adding numeric HTTP status reporting, one live retry with Gemini 3.8 Flash exited 1 with **HTTP 503 (Service Unavailable)**. All 35 offline tests and both Ruff checks passed.

**Provider-backed success check passed on 2026-12-02.** The developer selected `google_genai:gemini-3.5-flash-lite` and ran `uv run --locked --extra live python -m examples.toy_agent.run --mode live --scenario success` on macOS. The terminal reported `Completed tool: lookup_item` followed by `Completed tool: add_numbers`. The final assistant answer identified the label for `alpha` as `Alpha` and the sum of 2 and 3 as 5.

## M1.3 · Offline tool-calling model

Verified on 2026-12-07 on `m1/example-agent`, based on M1.2 commit `d34181d`. Added the history-driven model in `examples/toy_agent/scripted_model.py` and selected it in `examples/toy_agent/run.py` for scripted success. Both modes use the M1.2 agent builder and its real tools.

Added binding and reply validation tests in `tests/unit/test_scripted_model.py` and updated `tests/integration/test_toy_agent_runner.py`. The integration checks exercise two invocations on one graph, compare each tool result with the expected value, match requests to replies, and run the CLI in a directory without provider settings. A unit test changes both replies and verifies that the final answer uses the supplied values.

| Command | Observed result |
|---|---|
| `uv run --locked python -m examples.toy_agent.run --mode scripted --scenario success` (twice) | Both exited 0, reported lookup then addition, and printed the catalog record for `alpha` with label `Alpha` and sum 5. |
| `uv run pytest -q` | 44 tests passed offline. |
| `uv run ruff check .` | Passed after replacing a dictionary constructor in a new test with a literal. |
| `uv run ruff format --check .` | All 23 files passed. |
| `uv run --locked --extra live python -m examples.toy_agent.run --mode live --scenario success` | Gemini run exited 0. It reported successful `lookup_item` and `add_numbers` calls and answered `Catalog record: Alpha` and `Sum: 5`. |

All M1.3 checks passed. Next step after review is **M1.4**, covering the failure and slow scenarios and independent outcome assertions.

## M1.4 · Failure, interruption, and independent outcomes

**M1 exit gate passed locally on macOS.** Verified the working tree on `m1/example-agent` based on `26ab650`. The shared agent builder supports scripted and live models. All three scripted scenarios ran offline through LangChain without tracing. The locked runtime propagated the exact `DemoToolError` through the graph with its default settings. Only the CLI converted it to exit 1.

| Command or manual action | Observed result |
|---|---|
| `uv run --locked python -m examples.toy_agent.run --mode scripted --scenario success` | Completed lookup and addition, printed the `alpha` record with label `Alpha` and sum 5, and exited 0. |
| `uv run --locked python -m examples.toy_agent.run --mode scripted --scenario failure` | Printed `DemoToolError: Demo tool failed.` and exited 1 without a final answer. |
| `uv run --locked python -m examples.toy_agent.run --mode scripted --scenario slow`, then one Ctrl-C after `SLOW_TOOL_READY` | Printed `Interrupted.` and exited 130. The subprocess test also sent SIGINT after reading the marker and confirmed exit 130 within its three-second deadline. |
| Same slow command, allowed to finish | Printed the ready marker, `Completed tool: slow_demo`, and a final answer reporting 10 seconds. Exited 0 after 10.79 seconds including startup. |
| `uv run pytest -q` with uv offline and locked | 55 passed. The independent observer verified each tool's arguments and result against the catalog fixture and expected integer sum. With a correct-looking final answer, it rejected skipped addition, inputs 1 and 4, a wrong catalog record, and a wrong sum. |
| `uv run ruff check .` and `uv run ruff format --check .` | Lint passed. All 24 files passed formatting. |

**Changed files.** In `examples/toy_agent/`, `agent.py` accepts injected tools, `tools.py` defines the interruptible wait, `scripted_model.py` requests scenario-specific tools, and `run.py` selects the task and handles CLI exits. `tests/integration/test_toy_agent_runner.py` exercises both modes and interruption. `tests/integration/test_toy_agent_outcome.py` contains the test-only wrappers and independent assertions. This entry records the handoff.

**Live Gemini checks.** The December 2 M1.2 run verified live success with lookup and addition. On December 8, 2026, the developer ran two more checks on macOS and shared the terminal output.

| Command | Observed result |
|---|---|
| `uv run --locked --extra live python -m examples.toy_agent.run --mode live --scenario failure` | Printed `DemoToolError: Demo tool failed.` and exited 1, confirming the intentional tool failure reached the CLI. |
| `uv run --locked --extra live python -m examples.toy_agent.run --mode live --scenario slow` | Printed `SLOW_TOOL_READY`. Ctrl-C then produced `Interrupted.` and exit 130, confirming interruption after the tool started. |

All required M1 checks passed. Uninterrupted completion of the 10-second wait passed in scripted mode. The subsequent live rerun below also covered uninterrupted completion.

**M1 review follow-up, December 8.** An offline model reproduced a runner bug: a final message with text and a malformed tool request printed its text and exited 0. Updated `examples/toy_agent/run.py` to return a fixed diagnostic and exit 1 for this case. The regression tests in `tests/integration/test_toy_agent_runner.py` also cover a malformed request earlier in a run that subsequently finishes successfully. The existing uninterrupted slow test now measures elapsed time with a monotonic clock. In a separate test process, bypassing the wait while keeping the reported duration at 10 triggered the assertion at 0.01 seconds. With the real wait, `uv run pytest -q` passed all 56 tests offline. `uv run ruff check .` and `uv run ruff format --check .` passed for the working tree. The three focused integration checks passed on rerun, including a recovered earlier malformed request and an uninterrupted slow invocation measured at 10.02 seconds by pytest.

**Provider-backed rerun after the fixes, December 8.** Ran `uv run --locked --extra live python -m examples.toy_agent.run --mode live --scenario SCENARIO` against the configured Gemini model.

| Scenario | Observed evidence | CLI exit |
|---|---|---|
| `success` | Both lookup and addition completed. The final response reported Alpha and 5. | 0 |
| `failure` | The CLI printed `DemoToolError: Demo tool failed.` | 1 |
| `slow`, uninterrupted | Saw `SLOW_TOOL_READY`, then `Completed tool: slow_demo` and a final answer. The full process including Gemini took 32.16 seconds. | 0 |
| `slow`, interrupted | Sent one Ctrl-C after `SLOW_TOOL_READY` and observed `Interrupted.` | 130 |

The malformed-final-message evidence comes from the reproducible offline integration test. All requested live checks passed.

**Next step.** Review the uncommitted M1.4 changes. The next numbered step after M1 closeout is M2.1.
