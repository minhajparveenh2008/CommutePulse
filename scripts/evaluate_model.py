import json
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1] / "backend"
sys.path.insert(0, str(BACKEND_DIR))

from app.ml.pipeline import LATEST_EVAL_PATH  # noqa: E402


def main() -> None:
    if not LATEST_EVAL_PATH.exists():
        print("No evaluation report found. Run scripts/train_model.py first.")
        sys.exit(1)
    report = json.loads(LATEST_EVAL_PATH.read_text(encoding="utf-8"))
    print("=== CommutePulse Chronological Synthetic Evaluation ===")
    print(f"Version: {report['version']} | Winner: {report['selected_model']}")
    print("Overall Test Metrics:")
    for model_name, metrics in report["overall_test"].items():
        print(f"  {model_name}: MAE={metrics['mae']}, RMSE={metrics['rmse']}, R2={metrics['r2']}, SafeMAPE={metrics['mape_safe']}%")


if __name__ == "__main__":
    main()
