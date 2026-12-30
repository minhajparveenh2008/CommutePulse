from __future__ import annotations
import sys
from pathlib import Path
from sqlalchemy import select
from sqlalchemy.orm import Session

BASE_DIR = Path(__file__).resolve().parents[3]
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from app.database.session import Base, SessionLocal, engine  # noqa: E402
from app.models.entities import (  # noqa: E402
    AlertRecord,
    CommuterProfile,
    DataSourceStatus,
    NotificationPreference,
    SavedJourneyRecord,
)
from data_pipeline.collectors.live_collector import collect_mtc_live, collect_weather_and_traffic  # noqa: E402
from data_pipeline.parsers.gtfs_parser import import_all_gtfs  # noqa: E402
from data_pipeline.parsers.historical_importer import import_historical_ridership  # noqa: E402


def seed_defaults(db: Session) -> None:
    if db.scalar(select(NotificationPreference.id).limit(1)) is None:
        db.add(NotificationPreference())

    if db.scalar(select(AlertRecord.id).limit(1)) is None:
        db.add_all(
            [
                AlertRecord(
                    category="route_disruption",
                    severity="warning",
                    title="Greater Chennai Traffic Diversion — Panagal Park Metro",
                    message="Venkatanarayanan Road closed for CMRL work; MTC routes 11, 12G, 29B, 129C, 47A diverted.",
                    route_uid="MTC:12G",
                    source="Greater Chennai Traffic Police via api.reclaim.city",
                ),
                AlertRecord(
                    category="crowd_surge",
                    severity="info",
                    title="Peak Hour Crowd Pressure Window (08:30–10:00 IST)",
                    message="CMRL 104-day empirical profile & MTC bus bunching logs show elevated morning peak demand.",
                    route_uid="CMRL:BLUE",
                    source="CMRL 104-Day Profile & MTC DB",
                ),
            ]
        )
    db.commit()


def _ensure_schema_columns() -> None:
    """Idempotently add newly introduced columns to existing SQLite tables."""
    from sqlalchemy import text

    migrations = {
        "commuter_profiles": [
            ("email_hash", "VARCHAR(64)"),
            ("password_hash", "VARCHAR(200)"),
            ("role", "VARCHAR(32) DEFAULT 'passenger'"),
            ("conductor_bus_ids_json", "TEXT DEFAULT '[]'"),
        ],
        "passenger_feedback": [
            ("accuracy_feedback", "VARCHAR(32)"),
            ("predicted_level", "VARCHAR(32)"),
            ("coach_note", "VARCHAR(128)"),
        ],
        "notification_preferences": [
            ("whatsapp_opt_in", "BOOLEAN DEFAULT 0"),
            ("whatsapp_phone_hash", "VARCHAR(64)"),
            ("whatsapp_consent_ts", "DATETIME"),
            ("whatsapp_phone_masked", "VARCHAR(32)"),
            ("whatsapp_verified_at", "DATETIME"),
            ("alerts_sent_today", "INTEGER DEFAULT 0"),
            ("last_alert_date", "VARCHAR(16)"),
        ],
        "etm_trip_states": [("trip_uid", "VARCHAR(96)")],
        "etm_ticket_events": [("trip_uid", "VARCHAR(96)")],
    }
    with engine.begin() as conn:
        for table_name, cols in migrations.items():
            existing = {
                row[1]
                for row in conn.execute(text(f"PRAGMA table_info({table_name})")).fetchall()
            }
            for col_name, col_type in cols:
                if col_name not in existing:
                    conn.execute(
                        text(f"ALTER TABLE {table_name} ADD COLUMN {col_name} {col_type}")
                    )
        if "etm_trip_states" in {row[0] for row in conn.execute(text("SELECT name FROM sqlite_master WHERE type='table'"))}:
            conn.execute(text("""
                UPDATE etm_trip_states
                SET trip_uid = 'legacy-' || bus_id
                WHERE trip_uid IS NULL OR trim(trip_uid) = ''
            """))
            existing_events = conn.execute(text("PRAGMA table_info(etm_ticket_events)")).fetchall()
            if existing_events:
                conn.execute(text("""
                    UPDATE etm_ticket_events
                    SET trip_uid = 'legacy-' || bus_id
                    WHERE trip_uid IS NULL OR trim(trip_uid) = ''
                """))


def init_db(force_reimport: bool = False, prefer_live: bool = False) -> dict:
    Base.metadata.create_all(bind=engine)
    _ensure_schema_columns()
    with SessionLocal() as db:
        gtfs_res = import_all_gtfs(db, force_reimport=force_reimport)
        hist_res = import_historical_ridership(db, force=force_reimport)
        has_sources = db.scalar(select(DataSourceStatus.id).limit(1)) is not None
        if force_reimport or not has_sources:
            mtc_res = collect_mtc_live(db, prefer_live=prefer_live)
            wt_res = collect_weather_and_traffic(db, prefer_live=prefer_live)
        else:
            mtc_res = {"skipped": True}
            wt_res = {"skipped": True}
        seed_defaults(db)
        return {
            "gtfs": gtfs_res,
            "historical": hist_res,
            "mtc_live": mtc_res,
            "weather_traffic": wt_res,
        }


if __name__ == "__main__":
    import json
    res = init_db(force_reimport=True, prefer_live=True)
    print(json.dumps(res, indent=2))
