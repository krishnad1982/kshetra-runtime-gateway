"""Tests for kshetra.compose's caller-relative policy default.

No implicit CWD-relative ./policies fallback anywhere in this stack anymore —
when nothing explicit/env/configured is set, the default is a `policies/`
directory next to the *calling file*, resolved via the caller's own stack
frame, not the process's working directory at runtime.
"""
from __future__ import annotations

from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest
from kshetra import reset_config
from kshetra.compose import _caller_default_policy_dir, governed_tools


@pytest.fixture(autouse=True)
def _clean_config(monkeypatch):
    for var in ("KSHETRA_POLICY_PATH", "KSHETRA_DEPARTMENT", "KSHETRA_DSN", "KSHETRA_AGENT_ID"):
        monkeypatch.delenv(var, raising=False)
    reset_config()
    yield
    reset_config()


class _T:
    def __init__(self, name: str) -> None:
        self.name = name


def test_caller_default_resolves_to_this_test_files_directory():
    """In real usage the helper is called from governed_tools()/middleware()/
    plugin()'s own body (2 frames from the user's call site — the default
    stacklevel). Calling it directly here is 1 frame shallower, so pass
    stacklevel=1 to land on this test function's own frame instead of on
    pytest's internal runner."""
    resolved = _caller_default_policy_dir(stacklevel=1)
    assert resolved == str(Path(__file__).resolve().parent / "policies")


def test_governed_tools_default_ignores_cwd(monkeypatch, tmp_path):
    """Regression guard for the exact bug class that broke
    learn-pattern/langchain/first.py: changing the process's CWD must not
    change which policy directory governed_tools() resolves to when no
    policy=/env/configure() is set."""
    unrelated_cwd = tmp_path / "somewhere_else"
    unrelated_cwd.mkdir()
    monkeypatch.chdir(unrelated_cwd)

    with patch("kshetra.compose._discover_policy_packages") as mock_discover:
        mock_discover.return_value = []
        governed_tools([_T("x")])

    called_with = mock_discover.call_args[0][0]
    assert called_with == str(Path(__file__).resolve().parent / "policies")
    assert "somewhere_else" not in called_with


def test_governed_tools_explicit_policy_overrides_caller_default(tmp_path):
    pol = tmp_path / "custom"
    pol.mkdir()
    (pol / "p.yaml").write_text(
        "rules:\n  - name: b\n    trigger: tool\n    condition:\n      tool_in: [send_email]\n"
        "    action: deny\n",
        encoding="utf-8",
    )
    kept = governed_tools([_T("get_weather"), _T("send_email")], policy=str(pol))
    assert [t.name for t in kept] == ["get_weather"]


@pytest.mark.asyncio
async def test_middleware_default_ignores_cwd(monkeypatch, tmp_path):
    pytest.importorskip("agent_framework")  # optional framework dep
    from kshetra.compose import middleware

    unrelated_cwd = tmp_path / "elsewhere"
    unrelated_cwd.mkdir()
    monkeypatch.chdir(unrelated_cwd)

    q = AsyncMock()
    q.start = AsyncMock()
    q.enqueue = AsyncMock()
    with patch("kshetra.runner.build_queue", return_value=q), \
         patch("kshetra.runner._discover_policy_packages") as mock_discover:
        mock_discover.return_value = []
        middleware(runtime="maf")

    called_with = mock_discover.call_args[0][0]
    assert called_with == str(Path(__file__).resolve().parent / "policies")
