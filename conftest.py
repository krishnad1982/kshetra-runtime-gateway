"""Root conftest — put backend and agent-os-middleware on sys.path for all tests."""
import sys
from pathlib import Path

ROOT = Path(__file__).parent
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "packages" / "agent-os-middleware"))
sys.path.insert(0, str(ROOT / "packages"))
