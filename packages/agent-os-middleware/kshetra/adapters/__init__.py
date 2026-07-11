"""Kshetra framework adapters — AGT kernels wired to KshetraEventSink.

Each adapter wraps the corresponding AGT native adapter and injects
KshetraEventSink so governance events flow to the Kshetra backend.

Usage::

    from kshetra.adapters import KshetraLangChainAdapter, KshetraMAFAdapter

    # LangChain
    adapter = KshetraLangChainAdapter(policy_paths=["policies/"])
    agent = create_agent(model=..., tools=[...], middleware=[adapter.as_middleware()])

    # MAF
    middlewares = KshetraMAFAdapter(policy_directory="policies/", agent_id="hr-bot")
    # register middlewares with your MAF agent pipeline
"""
from .langchain import KshetraLangChainAdapter as KshetraLangChainAdapter
from .maf import KshetraMAFAdapter as KshetraMAFAdapter
