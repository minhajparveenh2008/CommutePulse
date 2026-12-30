import json
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1] / "backend"
sys.path.insert(0, str(BACKEND_DIR))

from app.database.init_db import init_db  # noqa: E402
from app.database.session import SessionLocal  # noqa: E402
from app.ml.pipeline import train_and_evaluate  # noqa: E402


def main() -> None:
    init_db()
    with SessionLocal() as db:
        report = train_and_evaluate(db, trigger_reason="scripts_train_model")
        print(
            json.dumps(
                {
                    "version": report["version"],
                    "selected_model": report["selected_model"],
                    "promoted": report["promoted"],
                    "overall_validation": report["overall_validation"],
                    "overall_test": report["overall_test"],
                },
                indent=2,
            )
        )


if __name__ == "__main__":
    main()
