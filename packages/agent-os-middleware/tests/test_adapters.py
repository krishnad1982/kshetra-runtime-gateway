"""Tests for Kshetra framework adapters — construction-composable wiring only.

Retrofit wrap() methods were removed (composition-only). These cover the
composable outputs the compose factories rely on: LangChain as_middleware,
MAF get_middlewares. (ADK is Kshetra-native — see kshetra/binding/adk.py and
tests/test_adk_binding.py; kshetra/adapters/adk.py was retired because AGT's
GoogleADKKernel routes through a broken "v5 ACS" bridge that hard-depends on
an unpublished `agt` package.)
"""
from __future__ import annotations

from unittest.mock import MagicMock, patch

from kshetra.adapters.langchain import KshetraLangChainAdapter
from kshetra.adapters.maf import KshetraMAFAdapter

# ── LangChain adapter ─────────────────────────────────────────────────────────

def test_langchain_adapter_instantiates():
    with patch("kshetra.adapters.langchain.build_queue", return_value=MagicMock()):
        adapter = KshetraLangChainAdapter(agent_id="test-agent", dsn="")
    assert adapter._agent_id == "test-agent"


def test_langchain_adapter_as_middleware_returns_object():
    mock_middleware = MagicMock()
    mock_kernel = MagicMock()
    mock_kernel.as_middleware.return_value = mock_middleware

    with patch("kshetra.adapters.langchain.build_queue", return_value=MagicMock()), \
         patch("kshetra.adapters.langchain.LangChainKernel", return_value=mock_kernel):
        adapter = KshetraLangChainAdapter(agent_id="lc-agent", dsn="")
        result = adapter.as_middleware()

    assert result is mock_middleware
    mock_kernel.as_middleware.assert_called_once()


def test_langchain_adapter_builds_policy_from_allowed_tools():
    with patch("kshetra.adapters.langchain.build_queue", return_value=MagicMock()):
        adapter = KshetraLangChainAdapter(
            agent_id="lc-bot", dsn="", allowed_tools=["search", "calc"]
        )
    assert adapter._policy is not None
    assert list(adapter._policy.allowed_tools) == ["search", "calc"]


def test_langchain_adapter_uses_department_from_env(monkeypatch):
    monkeypatch.setenv("KSHETRA_DEPARTMENT", "legal")
    with patch("kshetra.adapters.langchain.build_queue", return_value=MagicMock()):
        adapter = KshetraLangChainAdapter(dsn="")
    assert adapter._department == "legal"


# ── MAF adapter ──────────────────────────────────────────────────────────────

def test_maf_adapter_instantiates():
    adapter = KshetraMAFAdapter(agent_id="hr-bot", dsn="")
    assert adapter._agent_id == "hr-bot"


def test_maf_adapter_get_middlewares_returns_list():
    mock_mws = [MagicMock(), MagicMock()]
    with patch("kshetra.adapters.maf.build_queue", return_value=MagicMock()), \
         patch("kshetra.adapters.maf.create_governance_middleware", return_value=mock_mws):
        adapter = KshetraMAFAdapter(agent_id="hr-bot", dsn="")
        result = adapter.get_middlewares()
    assert result is mock_mws


def test_maf_adapter_passes_policy_directory():
    with patch("kshetra.adapters.maf.build_queue", return_value=MagicMock()), \
         patch("kshetra.adapters.maf.create_governance_middleware", return_value=[]) as mock_cgm:
        adapter = KshetraMAFAdapter(policy_directory="policies/", agent_id="bot", dsn="")
        adapter.get_middlewares()
    call_kwargs = mock_cgm.call_args[1]
    assert call_kwargs["policy_directory"] == "policies/"
    assert call_kwargs["agent_id"] == "bot"
