import argparse
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1] / "backend"
sys.path.insert(0, str(BACKEND_DIR))

from app.data.generate_dataset import SYNTHETIC_CSV_PATH, regenerate_synthetic_db  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate CommutePulse synthetic Chennai demand dataset.")
    parser.add_argument("--days", type=int, default=14, help="Number of days (default 14 -> ~41k records).")
    parser.add_argument("--seed", type=int, default=42, help="Reproducible RNG seed.")
    args = parser.parse_args()

    df = regenerate_synthetic_db(n_days=args.days, seed=args.seed)
    print(f"Generated {len(df)} synthetic records -> {SYNTHETIC_CSV_PATH}")


if __name__ == "__main__":
    main()
