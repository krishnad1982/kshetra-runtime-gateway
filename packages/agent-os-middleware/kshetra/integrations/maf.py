"""MAF integration — re-exports MAFGovernanceMiddleware at the kshetra.integrations.maf path."""
from __future__ import annotations

from ..legacy_middleware import MAFGovernanceMiddleware

__all__ = ["MAFGovernanceMiddleware"]