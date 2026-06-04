"""Shared pytest fixtures and helpers."""

from __future__ import annotations

import sys
from pathlib import Path

# Make `import src.foo` work from anywhere in the test tree.
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
