from functools import lru_cache
from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict


BASE_DIR = Path(__file__).resolve().parents[3]  # commutepulse/
BACKEND_DIR = Path(__file__).resolve().parents[2]  # commutepulse/backend/


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(BASE_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "CommutePulse — Chennai Live Transit Intelligence"
    app_env: str = "development"
    database_url: str = f"sqlite:///{(BACKEND_DIR / 'commutepulse.db').as_posix()}"
    admin_api_key: str = "commutepulse-demo-admin-key"

    # Configurable live polling intervals (seconds)
    mtc_rt_refresh_seconds: int = 25
    traffic_refresh_seconds: int = 120
    weather_refresh_seconds: int = 600
    events_refresh_seconds: int = 900
    stale_after_seconds: int = 300
    enable_background_scheduler: bool = True

    # Real public Chennai endpoints
    mtc_rt_vehicle_positions_url: str = "https://maps.reclaim.city/mapsv2/rt/vehicle_positions.json"
    mtc_rt_trip_updates_url: str = "https://maps.reclaim.city/mapsv2/rt/trip_updates.json"
    mtc_rt_vehicles_info_url: str = "https://maps.reclaim.city/mapsv2/rt/vehicles_info.json"
    mtc_rt_status_url: str = "https://maps.reclaim.city/mapsv2/rt/status.json"
    cmrl_rt_status_url: str = "https://metro.reclaim.city/rt/chennai/status.json"
    traffic_alerts_url: str = "https://api.reclaim.city/traffic/v1/chennai/alerts"
    traffic_speeds_url: str = "https://api.reclaim.city/traffic/v1/chennai/speeds?limit=500"
    traffic_speeds_city_url: str = "https://api.reclaim.city/traffic/v1/chennai/speeds/city"
    open_meteo_url: str = (
        "https://api.open-meteo.com/v1/forecast"
        "?latitude=13.0827&longitude=80.2707"
        "&current=temperature_2m,relative_humidity_2m,apparent_temperature,rain,precipitation,weather_code,wind_speed_10m"
        "&hourly=temperature_2m,precipitation_probability,precipitation,rain,weather_code,wind_speed_10m"
        "&daily=temperature_2m_max,temperature_2m_min,precipitation_sum,precipitation_probability_max,weather_code"
        "&forecast_days=3&timezone=Asia/Kolkata"
    )

    # Optional WhatsApp & external API credentials (base Open-Meteo + Reclaim require zero keys)
    openweather_api_key: str = ""
    whatsapp_provider: str = "none"
    twilio_account_sid: str = ""
    twilio_auth_token: str = ""
    twilio_whatsapp_from: str = ""
    whatsapp_cloud_access_token: str = ""
    whatsapp_cloud_phone_number_id: str = ""
    whatsapp_verify_token: str = "commutepulse-verify-token"

    # Email alerts over SMTP. Gmail needs 2-Step Verification and an App Password, not the normal password.
    smtp_host: str = "smtp.gmail.com"
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    alert_email_from: str = ""  # defaults to smtp_user

    # Crowd pressure & Load Guard thresholds
    load_guard_max_occupancy_pct: float = 65.0
    # % full. Above 50 counts as crowded (50.5 so that a displayed "50%" is still fine); 80 and 100 mark very crowded and packed
    crowd_threshold_moderate: float = 50.5
    crowd_threshold_high: float = 80.0
    crowd_threshold_very_high: float = 100.0

    @property
    def email_configured(self) -> bool:
        return bool(self.smtp_user and self.smtp_password)

    @property
    def whatsapp_configured(self) -> bool:
        if self.whatsapp_provider == "twilio":
            return bool(self.twilio_account_sid and self.twilio_auth_token and self.twilio_whatsapp_from)
        if self.whatsapp_provider == "meta":
            return bool(self.whatsapp_cloud_access_token and self.whatsapp_cloud_phone_number_id)
        return False


@lru_cache
def get_settings() -> Settings:
    return Settings()
