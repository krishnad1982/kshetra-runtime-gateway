"""Tests for tool-capability extraction from the single Kshetra policy.

Tool enforcement itself is now composed via bindings (see test_langchain_binding
and test_maf_binding); this file covers the policy → (allowed, denied) derivation
that feeds every binding.
"""
from __future__ import annotations

from kshetra._helpers import _extract_tool_capability_lists


def _write_policy(tmp_path, body: str):
    p = tmp_path / "tools.yaml"
    p.write_text(
        "apiVersion: governance.kshetra/v1\nname: t\nrules:\n" + body,
        encoding="utf-8",
    )
    return p


def test_extract_denied_tools_from_tool_in(tmp_path):
    p = _write_policy(
        tmp_path,
        "  - name: block-dangerous-tools\n"
        "    trigger: tool\n"
        "    condition:\n"
        "      tool_in: [get_weather, send_email]\n"
        "    action: deny\n",
    )
    allowed, denied = _extract_tool_capability_lists([p])
    assert allowed is None
    assert denied == ["get_weather", "send_email"]


def test_extract_allowlist_from_tool_not_in(tmp_path):
    p = _write_policy(
        tmp_path,
        "  - name: only-approved-tools\n"
        "    trigger: tool\n"
        "    condition:\n"
        "      tool_not_in: [search, read_file]\n"
        "    action: deny\n",
    )
    allowed, denied = _extract_tool_capability_lists([p])
    assert allowed == ["search", "read_file"]
    assert denied is None


def test_extract_returns_none_when_no_tool_rules(tmp_path):
    p = _write_policy(
        tmp_path,
        "  - name: prompt-rule\n"
        "    trigger: prompt\n"
        "    condition:\n"
        "      content_matches: hello\n"
        "    action: allow\n",
    )
    assert _extract_tool_capability_lists([p]) == (None, None)


def test_extract_allow_action_tool_in_becomes_allowlist(tmp_path):
    p = _write_policy(
        tmp_path,
        "  - name: approve\n"
        "    trigger: tool\n"
        "    condition:\n"
        "      tool_in: [search]\n"
        "    action: allow\n",
    )
    allowed, denied = _extract_tool_capability_lists([p])
    assert allowed == ["search"]
    assert denied is None
