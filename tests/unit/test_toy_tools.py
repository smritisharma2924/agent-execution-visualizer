"""Check the example tools directly through their LangChain interfaces."""

import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from examples.toy_agent.tools import DemoToolError, add_numbers, fail_demo, lookup_item


def test_lookup_returns_a_fresh_catalog_record():
    fixture = Path(__file__).resolve().parents[1] / "fixtures" / "lookup_alpha.json"
    expected = json.loads(fixture.read_text(encoding="utf-8"))
    record = lookup_item.invoke({"key": "alpha"})
    assert record == expected

    record["label"] = "Changed by caller"
    assert lookup_item.invoke({"key": "alpha"}) == expected


@pytest.mark.parametrize("key", ["missing", "Alpha"])
def test_lookup_returns_none_for_unknown_keys(key):
    assert lookup_item.invoke({"key": key}) is None


@pytest.mark.parametrize(("a", "b", "expected"), [(2, 3, 5), (-2, 3, 1), (0, 0, 0)])
def test_add_numbers(a, b, expected):
    assert add_numbers.invoke({"a": a, "b": b}) == expected


def test_add_numbers_rejects_nonnumeric_input():
    with pytest.raises(ValidationError):
        add_numbers.invoke({"a": "two", "b": 3})


def test_fail_demo_raises_exact_demo_tool_error():
    with pytest.raises(DemoToolError) as exc:
        fail_demo.invoke({})

    assert type(exc.value) is DemoToolError
    assert str(exc.value) == "Demo tool failed."
