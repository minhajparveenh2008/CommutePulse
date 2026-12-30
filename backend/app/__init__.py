"""CommutePulse backend package."""
import sys
from pathlib import Path

_COMMUTEPULSE_DIR = Path(__file__).resolve().parents[2]
if str(_COMMUTEPULSE_DIR) not in sys.path:
    sys.path.insert(0, str(_COMMUTEPULSE_DIR))
