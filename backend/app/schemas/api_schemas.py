from typing import Literal
from pydantic import BaseModel, Field, field_validator

from intelligence.config import settings as cfg


TransportMode = Literal["bus", "suburban_train", "metro"]
CrowdLevel = Literal["low", "moderate", "high", "very_high"]
AccuracyAnswer = Literal["higher", "as_predicted", "lower"]
RoutePreference = Literal["least_crowded", "balanced", "fastest"]
ScenarioName = Literal["normal", "heavy_rain", "chepauk_cricket", "service_delay"]


class ScenarioUpdateRequest(BaseModel):
    scenario: ScenarioName
    load_guard_max_occupancy_pct: float | None = Field(default=None, ge=40.0, le=95.0)


class WeightsInput(BaseModel):
    w1_time: float = Field(default=0.35, ge=0.0, le=1.0)
    w2_crowd: float = Field(default=0.40, ge=0.0, le=1.0)
    w3_reliability: float = Field(default=0.15, ge=0.0, le=1.0)
    w4_transfer: float = Field(default=0.10, ge=0.0, le=1.0)


class RecommendationRequest(BaseModel):
    origin: str = Field(min_length=2, max_length=100)
    destination: str = Field(min_length=2, max_length=100)
    transport_mode: Literal["all", "bus", "suburban_train", "metro", "bus_metro", "bus_suburban"] = "all"
    preference: RoutePreference = "least_crowded"
    departure_time: str = Field(default="08:30", pattern=r"^\d{2}:\d{2}$")
    travel_date: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    arrival_by: bool = False
    horizon_minutes: int = Field(default=15, ge=0, le=120)
    weights: WeightsInput | None = None
    load_guard_threshold_pct: float | None = Field(default=None, ge=40.0, le=95.0)
    redirected_passengers: int = Field(default=25, ge=1, le=1000)
    user_id: str = Field(default="demo-commuter-1", min_length=1, max_length=64)
    follow_model: Literal["fixed", "mnl"] = "fixed"
    need_space: bool = False


class ReviewCreate(BaseModel):
    transport_mode: TransportMode
    route_uid: str = Field(min_length=2, max_length=96)
    stop_uid: str = Field(min_length=2, max_length=96)
    observation_time: str = Field(pattern=r"^\d{2}:\d{2}$")
    crowd_rating: CrowdLevel
    accuracy_feedback: AccuracyAnswer | None = None
    predicted_level: str | None = Field(default=None, max_length=24)
    coach_note: str | None = Field(default=None, max_length=48)
    comment: str | None = Field(default=None, max_length=280)

    @field_validator("comment")
    @classmethod
    def sanitize_comment(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = " ".join(value.strip().split())
        return cleaned if cleaned else None


class AlertPreferencesUpdate(BaseModel):
    whatsapp_pre_trip_enabled: bool | None = None
    crowd_surge_enabled: bool | None = None
    rain_event_enabled: bool | None = None
    auto_multimodal_enabled: bool | None = None
    departure_reminders_enabled: bool | None = None
    route_disruption_enabled: bool | None = None
    morning_departure: str | None = Field(default=None, pattern=r"^\d{2}:\d{2}$")
    evening_departure: str | None = Field(default=None, pattern=r"^\d{2}:\d{2}$")


class EtmTicketRequest(BaseModel):
    bus_id: str = Field(min_length=1, max_length=64)
    trip_uid: str = Field(min_length=1, max_length=96)
    route_uid: str = Field(min_length=2, max_length=96)
    from_stop_uid: str = Field(min_length=2, max_length=96)
    to_stop_uid: str = Field(min_length=2, max_length=96)
    passenger_count: int = Field(ge=1, le=50)
    payment_mode: Literal["CASH", "UPI"]
    event_id: str | None = Field(default=None, min_length=1, max_length=96)


class EtmBusActionRequest(BaseModel):
    bus_id: str = Field(min_length=1, max_length=64)
    trip_uid: str | None = Field(default=None, min_length=1, max_length=96)


class EtmTripStartRequest(BaseModel):
    bus_id: str = Field(min_length=1, max_length=64)
    route_uid: str = Field(min_length=2, max_length=96)
    trip_uid: str | None = Field(default=None, min_length=1, max_length=96)


class ConductorGrantRequest(BaseModel):
    user_uid: str = Field(min_length=2, max_length=64)
    role: Literal["passenger", "conductor"] = "conductor"
    conductor_bus_ids: list[str] = Field(default_factory=list, max_length=100)


class WhatsAppSubscribeRequest(BaseModel):
    phone_number: str = Field(min_length=8, max_length=20)
    consent: bool = True


class WhatsAppTestRequest(BaseModel):
    phone_number: str = Field(default="+919840000000", min_length=8, max_length=20)
    trip_label: str = Field(default="08:30 Tambaram -> Guindy Suburban", max_length=120)
    level: str = Field(default="Very High", max_length=32)
    alternative: str = Field(default="CMRL Blue via Guindy (~42% est.)", max_length=120)
    occupancy_delta: float = Field(default=0.22, ge=0.0, le=1.0)
    inside_lock_window: bool = False
    severe_event: bool = False
    use_template: bool = False
    template_name: str = Field(default="hello_world", max_length=64)
    provider: Literal["auto", "meta", "twilio"] = "auto"
    meta_access_token: str | None = None
    meta_phone_number_id: str | None = None
    twilio_account_sid: str | None = None
    twilio_auth_token: str | None = None
    twilio_whatsapp_from: str | None = None


class WhatsAppConfigSaveRequest(BaseModel):
    provider: Literal["meta", "twilio", "none"]
    meta_access_token: str = ""
    meta_phone_number_id: str = ""
    twilio_account_sid: str = ""
    twilio_auth_token: str = ""
    twilio_whatsapp_from: str = ""
    whatsapp_verify_token: str = "commutepulse-verify-token"


class LoginRequest(BaseModel):
    phone_number: str | None = Field(default=None, max_length=24)
    email: str | None = Field(default=None, max_length=120)
    password: str = Field(min_length=1, max_length=128)
    set_password: bool = False   # save this password on an account made before passwords existed


class SignInRequest(BaseModel):
    full_name: str = Field(min_length=2, max_length=100)
    phone_number: str | None = Field(default=None, max_length=24)
    email: str | None = Field(default=None, max_length=120)
    password: str = Field(min_length=cfg.PASSWORD_MIN_LENGTH, max_length=128)
    preferred_language: Literal["en", "ta", "te", "hi"] = "en"
    home_area: str | None = Field(default=None, max_length=120)
    work_area: str | None = Field(default=None, max_length=120)
    preferred_modes: list[TransportMode] = Field(default_factory=lambda: ["bus", "metro", "suburban_train"])
    morning_time: str = Field(default="08:30", pattern=r"^\d{2}:\d{2}$")
    evening_time: str = Field(default="18:00", pattern=r"^\d{2}:\d{2}$")
    whatsapp_opt_in: bool = False
    accessibility_pref: Literal["standard", "minimal_walking", "seat_priority"] = "standard"
    privacy_consent: bool = True

    @field_validator("full_name")
    @classmethod
    def clean_name(cls, v: str) -> str:
        cleaned = " ".join(v.strip().split())
        if len(cleaned) < 2:
            raise ValueError("Full name must be at least 2 characters.")
        return cleaned


class ProfileUpdateRequest(BaseModel):
    full_name: str | None = Field(default=None, min_length=2, max_length=100)
    preferred_language: Literal["en", "ta", "te", "hi"] | None = None
    home_area: str | None = Field(default=None, max_length=120)
    work_area: str | None = Field(default=None, max_length=120)
    preferred_modes: list[TransportMode] | None = None
    morning_time: str | None = Field(default=None, pattern=r"^\d{2}:\d{2}$")
    evening_time: str | None = Field(default=None, pattern=r"^\d{2}:\d{2}$")
    whatsapp_opt_in: bool | None = None
    accessibility_pref: Literal["standard", "minimal_walking", "seat_priority"] | None = None


class SavedJourneyCreate(BaseModel):
    origin: str = Field(min_length=2, max_length=120)
    destination: str = Field(min_length=2, max_length=120)
    transport_mode: str = Field(default="all", max_length=32)
    departure_time: str = Field(default="08:30", pattern=r"^\d{2}:\d{2}$")
    route_uid: str | None = Field(default=None, max_length=96)
    route_code: str | None = Field(default=None, max_length=48)
    label: str | None = Field(default=None, max_length=64)
    is_favourite: bool = False


class WhatsAppStartVerificationRequest(BaseModel):
    phone_number: str = Field(min_length=8, max_length=24)
    consent: bool


class WhatsAppVerifyRequest(BaseModel):
    phone_number: str = Field(min_length=8, max_length=24)
    otp: str = Field(min_length=4, max_length=8, pattern=r"^\d+$")


class WhatsAppPreferenceRequest(BaseModel):
    enabled: bool


class WhatsAppJourneyNotifyRequest(BaseModel):
    phone_number: str = Field(default="", max_length=24)
    origin: str = Field(min_length=2, max_length=100)
    destination: str = Field(min_length=2, max_length=100)
    service_label: str = Field(min_length=1, max_length=120)
    departure_time: str = Field(default="08:30", max_length=16)
    estimated_crowd_pct: float | None = Field(default=None, ge=0.0, le=100.0)
    alternative_label: str | None = Field(default=None, max_length=140)


EMAIL_PATTERN = r"^[^@\s]+@[^@\s]+\.[^@\s]+$"
CLOCK_PATTERN = r"^([01]\d|2[0-3]):[0-5]\d$"
TripMode = Literal["all", "bus", "suburban_train", "metro", "bus_metro", "bus_suburban"]


class EmailTripRequest(BaseModel):
    email: str = Field(pattern=EMAIL_PATTERN, max_length=120)
    origin: str = Field(min_length=2, max_length=100)
    destination: str = Field(min_length=2, max_length=100)
    transport_mode: TripMode = "all"
    departure_time: str = Field(pattern=CLOCK_PATTERN)
    travel_date: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    arrival_by: bool = False


class EmailPlanSave(BaseModel):
    email: str = Field(pattern=EMAIL_PATTERN, max_length=120)
    origin: str = Field(min_length=2, max_length=100)
    destination: str = Field(min_length=2, max_length=100)
    transport_mode: TripMode = "all"
    morning_time: str = Field(pattern=CLOCK_PATTERN)
    evening_time: str | None = Field(default=None, pattern=CLOCK_PATTERN)
    days: list[Literal["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]] = Field(min_length=1, max_length=7)
    lead_min: int = Field(default=30, ge=15, le=120)
    active: bool = True
