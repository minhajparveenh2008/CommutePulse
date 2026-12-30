from datetime import datetime, timezone
from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column
from app.database.session import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class TransportAgency(Base):
    __tablename__ = "transport_agencies"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    agency_uid: Mapped[str] = mapped_column(String(80), unique=True, nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    transport_mode: Mapped[str] = mapped_column(String(32), nullable=False)  # bus | metro | suburban_train
    timezone_str: Mapped[str] = mapped_column(String(64), default="Asia/Kolkata", nullable=False)
    url: Mapped[str | None] = mapped_column(String(255), nullable=True)
    source: Mapped[str] = mapped_column(String(120), nullable=False)
    retrieved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class Route(Base):
    __tablename__ = "routes"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    route_uid: Mapped[str] = mapped_column(String(96), unique=True, nullable=False, index=True)
    gtfs_route_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    agency_uid: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    short_name: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    long_name: Mapped[str] = mapped_column(String(240), nullable=False)
    transport_mode: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    route_type: Mapped[int] = mapped_column(Integer, nullable=False, default=3)
    assumed_capacity: Mapped[int | None] = mapped_column(Integer, nullable=True)
    capacity_basis: Mapped[str] = mapped_column(String(48), default="assumed_standard", nullable=False)
    color_hex: Mapped[str] = mapped_column(String(16), default="#FACC15", nullable=False)
    source: Mapped[str] = mapped_column(String(120), nullable=False)
    data_provenance: Mapped[str] = mapped_column(String(64), default="gtfs_static", nullable=False)
    measurement_type: Mapped[str] = mapped_column(String(32), default="actual_schedule", nullable=False)
    retrieved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class Stop(Base):
    __tablename__ = "stops"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    stop_uid: Mapped[str] = mapped_column(String(96), unique=True, nullable=False, index=True)
    gtfs_stop_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    agency_uid: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    transport_mode: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(180), nullable=False, index=True)
    latitude: Mapped[float] = mapped_column(Float, nullable=False)
    longitude: Mapped[float] = mapped_column(Float, nullable=False)
    location_type: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    parent_station: Mapped[str | None] = mapped_column(String(64), nullable=True)
    source: Mapped[str] = mapped_column(String(120), nullable=False)
    measurement_type: Mapped[str] = mapped_column(String(32), default="actual_schedule", nullable=False)
    retrieved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class Trip(Base):
    __tablename__ = "trips"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    trip_uid: Mapped[str] = mapped_column(String(120), unique=True, nullable=False, index=True)
    gtfs_trip_id: Mapped[str] = mapped_column(String(96), nullable=False, index=True)
    route_uid: Mapped[str] = mapped_column(String(96), nullable=False, index=True)
    service_id: Mapped[str] = mapped_column(String(64), nullable=False)
    direction_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    shape_id: Mapped[str | None] = mapped_column(String(96), nullable=True)
    headsign: Mapped[str | None] = mapped_column(String(180), nullable=True)
    transport_mode: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    source: Mapped[str] = mapped_column(String(120), nullable=False)
    retrieved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class StopTime(Base):
    __tablename__ = "stop_times"
    __table_args__ = (
        Index("ix_st_trip_seq", "trip_uid", "stop_sequence"),
        Index("ix_st_stop_dep", "stop_uid", "departure_time"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    trip_uid: Mapped[str] = mapped_column(String(120), nullable=False, index=True)
    stop_uid: Mapped[str] = mapped_column(String(96), nullable=False, index=True)
    stop_sequence: Mapped[int] = mapped_column(Integer, nullable=False)
    arrival_time: Mapped[str] = mapped_column(String(16), nullable=False)
    departure_time: Mapped[str] = mapped_column(String(16), nullable=False)
    timepoint: Mapped[int | None] = mapped_column(Integer, nullable=True)
    source: Mapped[str] = mapped_column(String(120), nullable=False)


class RouteShape(Base):
    __tablename__ = "route_shapes"
    __table_args__ = (Index("ix_shape_uid_seq", "shape_uid", "pt_sequence"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    shape_uid: Mapped[str] = mapped_column(String(120), nullable=False, index=True)
    route_uid: Mapped[str | None] = mapped_column(String(96), nullable=True, index=True)
    transport_mode: Mapped[str] = mapped_column(String(32), nullable=False)
    pt_sequence: Mapped[int] = mapped_column(Integer, nullable=False)
    latitude: Mapped[float] = mapped_column(Float, nullable=False)
    longitude: Mapped[float] = mapped_column(Float, nullable=False)
    source: Mapped[str] = mapped_column(String(120), nullable=False)


class Vehicle(Base):
    __tablename__ = "vehicles"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    vehicle_uid: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    transport_mode: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    route_uid: Mapped[str | None] = mapped_column(String(96), nullable=True, index=True)
    service_type: Mapped[str | None] = mapped_column(String(64), nullable=True)
    is_ac: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    is_electric: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    is_low_floor: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    assumed_capacity: Mapped[int] = mapped_column(Integer, default=65, nullable=False)
    capacity_basis: Mapped[str] = mapped_column(String(64), default="assumed_mode_capacity", nullable=False)
    coach_count: Mapped[int] = mapped_column(Integer, default=3, nullable=False)
    source: Mapped[str] = mapped_column(String(120), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class VehicleObservation(Base):
    __tablename__ = "vehicle_observations"
    __table_args__ = (Index("ix_vobs_veh_ts", "vehicle_uid", "source_timestamp"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    vehicle_uid: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    route_uid: Mapped[str | None] = mapped_column(String(96), nullable=True, index=True)
    trip_uid: Mapped[str | None] = mapped_column(String(120), nullable=True)
    transport_mode: Mapped[str] = mapped_column(String(32), nullable=False)
    latitude: Mapped[float] = mapped_column(Float, nullable=False)
    longitude: Mapped[float] = mapped_column(Float, nullable=False)
    bearing: Mapped[float | None] = mapped_column(Float, nullable=True)
    speed_mps: Mapped[float | None] = mapped_column(Float, nullable=True)
    current_status: Mapped[str | None] = mapped_column(String(32), nullable=True)
    source: Mapped[str] = mapped_column(String(120), nullable=False)
    source_timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    retrieved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    data_provenance: Mapped[str] = mapped_column(String(64), default="gtfs_rt_vehicle_positions", nullable=False)
    measurement_type: Mapped[str] = mapped_column(String(32), default="actual", nullable=False)
    freshness_status: Mapped[str] = mapped_column(String(24), default="LIVE", nullable=False)


class TripUpdateRecord(Base):
    __tablename__ = "trip_updates"
    __table_args__ = (Index("ix_tu_route_stop_ts", "route_uid", "stop_uid", "source_timestamp"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    trip_uid: Mapped[str] = mapped_column(String(120), nullable=False, index=True)
    route_uid: Mapped[str] = mapped_column(String(96), nullable=False, index=True)
    vehicle_uid: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    stop_uid: Mapped[str] = mapped_column(String(96), nullable=False, index=True)
    stop_sequence: Mapped[int] = mapped_column(Integer, nullable=False)
    predicted_arrival_ts: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    delay_seconds: Mapped[int | None] = mapped_column(Integer, nullable=True)
    schedule_relationship: Mapped[str] = mapped_column(String(32), default="SCHEDULED", nullable=False)
    source: Mapped[str] = mapped_column(String(120), nullable=False)
    source_timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    retrieved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    measurement_type: Mapped[str] = mapped_column(String(32), default="actual", nullable=False)
    freshness_status: Mapped[str] = mapped_column(String(24), default="LIVE", nullable=False)


class RidershipObservation(Base):
    __tablename__ = "ridership_observations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    transport_mode: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    agency_uid: Mapped[str] = mapped_column(String(80), nullable=False)
    period_label: Mapped[str] = mapped_column(String(48), nullable=False, index=True)
    granularity: Mapped[str] = mapped_column(String(32), nullable=False)  # monthly_aggregate | annual_aggregate | hourly_profile
    route_uid: Mapped[str | None] = mapped_column(String(96), nullable=True)
    stop_uid: Mapped[str | None] = mapped_column(String(96), nullable=True)
    passenger_count: Mapped[float] = mapped_column(Float, nullable=False)
    metric_name: Mapped[str] = mapped_column(String(80), nullable=False)
    breakdown_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    source: Mapped[str] = mapped_column(String(160), nullable=False)
    measurement_type: Mapped[str] = mapped_column(String(32), default="historical", nullable=False)
    retrieved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class WeatherObservation(Base):
    __tablename__ = "weather_observations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    source: Mapped[str] = mapped_column(String(120), nullable=False)
    source_timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    retrieved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    latitude: Mapped[float] = mapped_column(Float, default=13.0827, nullable=False)
    longitude: Mapped[float] = mapped_column(Float, default=80.2707, nullable=False)
    condition: Mapped[str] = mapped_column(String(32), nullable=False)
    temperature_c: Mapped[float] = mapped_column(Float, nullable=False)
    humidity_pct: Mapped[float | None] = mapped_column(Float, nullable=True)
    rainfall_mm: Mapped[float] = mapped_column(Float, nullable=False)
    precipitation_mm: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    weather_code: Mapped[int | None] = mapped_column(Integer, nullable=True)
    measurement_type: Mapped[str] = mapped_column(String(32), default="actual", nullable=False)
    freshness_status: Mapped[str] = mapped_column(String(24), default="LIVE", nullable=False)


class TrafficObservation(Base):
    __tablename__ = "traffic_observations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    segment_id: Mapped[str] = mapped_column(String(96), nullable=False, index=True)
    from_stop: Mapped[str] = mapped_column(String(140), nullable=False)
    to_stop: Mapped[str] = mapped_column(String(140), nullable=False)
    latitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    longitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    length_m: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    speed_kmph_now: Mapped[float] = mapped_column(Float, nullable=False)
    speed_kmph_typical: Mapped[float] = mapped_column(Float, nullable=False)
    free_flow_kmph: Mapped[float] = mapped_column(Float, nullable=False)
    buses_last_hour: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    congestion: Mapped[float] = mapped_column(Float, nullable=False)
    source: Mapped[str] = mapped_column(String(120), nullable=False)
    source_timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    retrieved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    measurement_type: Mapped[str] = mapped_column(String(32), default="actual", nullable=False)
    freshness_status: Mapped[str] = mapped_column(String(24), default="LIVE", nullable=False)


class EventObservation(Base):
    __tablename__ = "event_observations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    external_id: Mapped[str] = mapped_column(String(120), unique=True, nullable=False)
    event_type: Mapped[str] = mapped_column(String(48), nullable=False)  # traffic_diversion | civic_event | stadium_event | waterlogging
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    place: Mapped[str | None] = mapped_column(String(160), nullable=True)
    latitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    longitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    severity: Mapped[float] = mapped_column(Float, default=0.5, nullable=False)
    affected_routes_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(32), default="active", nullable=False)
    source: Mapped[str] = mapped_column(String(120), nullable=False)
    source_url: Mapped[str | None] = mapped_column(String(255), nullable=True)
    source_timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    retrieved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    measurement_type: Mapped[str] = mapped_column(String(32), default="actual", nullable=False)


class PassengerFeedback(Base):
    __tablename__ = "passenger_feedback"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    transport_mode: Mapped[str] = mapped_column(String(32), nullable=False)
    route_uid: Mapped[str] = mapped_column(String(96), nullable=False, index=True)
    stop_uid: Mapped[str] = mapped_column(String(96), nullable=False, index=True)
    observation_time: Mapped[str] = mapped_column(String(16), nullable=False)
    crowd_rating: Mapped[str] = mapped_column(String(24), nullable=False)  # low | moderate | high | very_high
    accuracy_feedback: Mapped[str | None] = mapped_column(String(24), nullable=True)  # higher | as_predicted | lower
    predicted_level: Mapped[str | None] = mapped_column(String(24), nullable=True)
    coach_note: Mapped[str | None] = mapped_column(String(48), nullable=True)
    comment: Mapped[str | None] = mapped_column(String(280), nullable=True)
    signal_type: Mapped[str] = mapped_column(String(48), default="ordinal_commuter_feedback", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False, index=True)


class CrowdPrediction(Base):
    __tablename__ = "crowd_predictions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False, index=True)
    route_uid: Mapped[str] = mapped_column(String(96), nullable=False, index=True)
    stop_uid: Mapped[str] = mapped_column(String(96), nullable=False, index=True)
    transport_mode: Mapped[str] = mapped_column(String(32), nullable=False)
    horizon_minutes: Mapped[int] = mapped_column(Integer, nullable=False)
    crowd_pressure_index: Mapped[float] = mapped_column(Float, nullable=False)
    predicted_delay_seconds: Mapped[float | None] = mapped_column(Float, nullable=True)
    predicted_speed_kmph: Mapped[float | None] = mapped_column(Float, nullable=True)
    estimated_occupancy_pct: Mapped[float | None] = mapped_column(Float, nullable=True)
    crowd_level: Mapped[str] = mapped_column(String(24), nullable=False)
    measurement_type: Mapped[str] = mapped_column(String(32), default="estimated", nullable=False)
    confidence: Mapped[float] = mapped_column(Float, default=0.65, nullable=False)
    model_version: Mapped[str] = mapped_column(String(64), nullable=False)
    source: Mapped[str] = mapped_column(String(120), nullable=False)


class EtmTripState(Base):
    __tablename__ = "etm_trip_states"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    bus_id: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    trip_uid: Mapped[str] = mapped_column(String(96), unique=True, nullable=False, index=True)
    route_uid: Mapped[str] = mapped_column(String(96), nullable=False, index=True)
    current_stop_uid: Mapped[str] = mapped_column(String(96), nullable=False)
    onboard_passengers: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    capacity: Mapped[int] = mapped_column(Integer, nullable=False)
    waiting_passengers: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    left_behind_passengers: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    occupancy_pct: Mapped[float] = mapped_column(Float, nullable=False, default=0)
    crowd_level: Mapped[str] = mapped_column(String(24), nullable=False, default="low")
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class EtmTicketEvent(Base):
    __tablename__ = "etm_ticket_events"
    __table_args__ = (Index("ix_etm_ticket_bus_time", "bus_id", "issued_at"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    event_id: Mapped[str] = mapped_column(String(96), unique=True, nullable=False, index=True)
    bus_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    trip_uid: Mapped[str | None] = mapped_column(String(96), nullable=True, index=True)
    route_uid: Mapped[str] = mapped_column(String(96), nullable=False, index=True)
    from_stop_uid: Mapped[str] = mapped_column(String(96), nullable=False)
    to_stop_uid: Mapped[str] = mapped_column(String(96), nullable=False)
    passenger_count: Mapped[int] = mapped_column(Integer, nullable=False)
    payment_mode: Mapped[str] = mapped_column(String(16), nullable=False)
    is_simulated: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    measurement_type: Mapped[str] = mapped_column(String(32), nullable=False, default="conductor_recorded")
    source: Mapped[str] = mapped_column(String(120), nullable=False, default="commutepulse_etm")
    issued_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    alighted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    alighted_stop_uid: Mapped[str | None] = mapped_column(String(96), nullable=True)


class ModelVersion(Base):
    __tablename__ = "model_versions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    model_task: Mapped[str] = mapped_column(String(64), nullable=False, index=True)  # model_a_demand | model_c1_delay | model_c2_speed
    version: Mapped[str] = mapped_column(String(64), nullable=False)
    algorithm: Mapped[str] = mapped_column(String(64), nullable=False)  # LightGBM | XGBoost | HistoricalMean | SeasonalNaive | BLOCKED
    dataset_name: Mapped[str] = mapped_column(String(160), nullable=False)
    training_records: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    val_mae: Mapped[float | None] = mapped_column(Float, nullable=True)
    test_mae: Mapped[float | None] = mapped_column(Float, nullable=True)
    test_rmse: Mapped[float | None] = mapped_column(Float, nullable=True)
    test_r2: Mapped[float | None] = mapped_column(Float, nullable=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False)  # DATA INSUFFICIENT | TRAINED | READY FOR DEMONSTRATION | EVALUATION FAILED
    deployment_status: Mapped[str] = mapped_column(String(32), default="deployed", nullable=False)
    artifact_path: Mapped[str | None] = mapped_column(String(255), nullable=True)
    trained_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)


class ModelMetric(Base):
    __tablename__ = "model_metrics"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    model_task: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    model_version: Mapped[str] = mapped_column(String(64), nullable=False)
    algorithm: Mapped[str] = mapped_column(String(64), nullable=False)
    split_name: Mapped[str] = mapped_column(String(32), nullable=False)  # validation | test
    mae: Mapped[float] = mapped_column(Float, nullable=False)
    rmse: Mapped[float] = mapped_column(Float, nullable=False)
    r2: Mapped[float] = mapped_column(Float, nullable=False)
    mape_safe: Mapped[float | None] = mapped_column(Float, nullable=True)
    sample_count: Mapped[int] = mapped_column(Integer, nullable=False)
    is_real_data: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class TrainingRun(Base):
    __tablename__ = "training_runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    model_task: Mapped[str] = mapped_column(String(64), nullable=False)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    trigger_reason: Mapped[str] = mapped_column(String(80), nullable=False)
    candidate_version: Mapped[str | None] = mapped_column(String(64), nullable=True)
    promoted: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)


class AlertRecord(Base):
    __tablename__ = "alerts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    category: Mapped[str] = mapped_column(String(48), nullable=False)  # crowd_surge | departure_reminder | route_disruption | alternative_departure
    severity: Mapped[str] = mapped_column(String(24), default="warning", nullable=False)
    title: Mapped[str] = mapped_column(String(180), nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    route_uid: Mapped[str | None] = mapped_column(String(96), nullable=True)
    source: Mapped[str] = mapped_column(String(120), default="CommutePulse Engine", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    is_read: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)


class NotificationPreference(Base):
    __tablename__ = "notification_preferences"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    whatsapp_pre_trip_enabled: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    crowd_surge_enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    rain_event_enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    auto_multimodal_enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    departure_reminders_enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    route_disruption_enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    morning_departure: Mapped[str] = mapped_column(String(16), default="08:30", nullable=False)
    evening_departure: Mapped[str] = mapped_column(String(16), default="18:00", nullable=False)
    whatsapp_opt_in: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    whatsapp_phone_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    whatsapp_phone_masked: Mapped[str | None] = mapped_column(String(32), nullable=True)
    whatsapp_consent_ts: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    whatsapp_verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    alerts_sent_today: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    last_alert_date: Mapped[str | None] = mapped_column(String(16), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class WhatsAppVerification(Base):
    __tablename__ = "whatsapp_verifications"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    phone_hash: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    otp_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    consent_ts: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class WhatsAppDelivery(Base):
    __tablename__ = "whatsapp_deliveries"
    __table_args__ = (Index("ix_whatsapp_delivery_dedupe", "dedupe_key"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    dedupe_key: Mapped[str] = mapped_column(String(160), unique=True, nullable=False, index=True)
    phone_hash: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    provider: Mapped[str] = mapped_column(String(32), nullable=False)
    provider_message_id: Mapped[str | None] = mapped_column(String(160), nullable=True)
    status: Mapped[str] = mapped_column(String(48), nullable=False)
    detail: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class EmailAlertPlan(Base):
    """One commuter's automatic pre-trip email. The address is kept only here and goes when the profile is deleted."""
    __tablename__ = "email_alert_plans"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_uid: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    email: Mapped[str] = mapped_column(String(120), nullable=False)
    origin: Mapped[str] = mapped_column(String(120), nullable=False)
    destination: Mapped[str] = mapped_column(String(120), nullable=False)
    transport_mode: Mapped[str] = mapped_column(String(32), default="all", nullable=False)
    morning_time: Mapped[str] = mapped_column(String(5), nullable=False)
    evening_time: Mapped[str | None] = mapped_column(String(5), nullable=True)
    days: Mapped[str] = mapped_column(String(32), nullable=False)
    lead_min: Mapped[int] = mapped_column(Integer, default=30, nullable=False)
    active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    last_sent: Mapped[str | None] = mapped_column(String(20), nullable=True)


class DataSourceStatus(Base):
    __tablename__ = "data_source_status"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    source_name: Mapped[str] = mapped_column(String(120), unique=True, nullable=False)
    transport_mode: Mapped[str] = mapped_column(String(48), nullable=False)
    data_type: Mapped[str] = mapped_column(String(48), nullable=False)
    endpoint_url: Mapped[str] = mapped_column(String(255), nullable=False)
    fields_available: Mapped[str] = mapped_column(Text, nullable=False)
    date_range: Mapped[str] = mapped_column(String(120), nullable=False)
    refresh_interval: Mapped[str] = mapped_column(String(48), nullable=False)
    authentication_required: Mapped[str] = mapped_column(String(80), nullable=False)
    license_or_attribution: Mapped[str] = mapped_column(String(180), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False)  # LIVE | CACHED | HISTORICAL | ESTIMATED | PROJECTED | UNAVAILABLE
    last_successful_fetch: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    record_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    data_quality: Mapped[str] = mapped_column(String(64), nullable=False)
    limitations: Mapped[str] = mapped_column(Text, nullable=False)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)


class CommuterProfile(Base):
    __tablename__ = "commuter_profiles"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_uid: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    full_name: Mapped[str] = mapped_column(String(120), nullable=False)
    phone_hash: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    phone_masked: Mapped[str | None] = mapped_column(String(32), nullable=True)
    email_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    email_masked: Mapped[str | None] = mapped_column(String(120), nullable=True)
    password_hash: Mapped[str | None] = mapped_column(String(200), nullable=True)   # empty for accounts made before passwords
    auth_mode: Mapped[str] = mapped_column(String(48), default="password", nullable=False)
    role: Mapped[str] = mapped_column(String(32), default="passenger", nullable=False)
    conductor_bus_ids_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)
    preferred_language: Mapped[str] = mapped_column(String(16), default="en", nullable=False)
    home_area: Mapped[str | None] = mapped_column(String(140), nullable=True)
    work_area: Mapped[str | None] = mapped_column(String(140), nullable=True)
    preferred_modes_json: Mapped[str] = mapped_column(Text, default='["bus","metro","suburban_train"]', nullable=False)
    morning_time: Mapped[str] = mapped_column(String(16), default="08:30", nullable=False)
    evening_time: Mapped[str] = mapped_column(String(16), default="18:00", nullable=False)
    whatsapp_opt_in: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    accessibility_pref: Mapped[str] = mapped_column(String(32), default="standard", nullable=False)
    privacy_consent: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    consent_ts: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class AuthSession(Base):
    __tablename__ = "auth_sessions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    user_uid: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class SavedJourneyRecord(Base):
    __tablename__ = "saved_journeys"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_uid: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    origin: Mapped[str] = mapped_column(String(120), nullable=False)
    destination: Mapped[str] = mapped_column(String(120), nullable=False)
    transport_mode: Mapped[str] = mapped_column(String(32), default="all", nullable=False)
    departure_time: Mapped[str] = mapped_column(String(16), default="08:30", nullable=False)
    route_uid: Mapped[str | None] = mapped_column(String(96), nullable=True)
    route_code: Mapped[str | None] = mapped_column(String(48), nullable=True)
    label: Mapped[str | None] = mapped_column(String(64), nullable=True)
    is_favourite: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
