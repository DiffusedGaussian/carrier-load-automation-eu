"""
Configuration management using Pydantic Settings.
Follows 12-factor app principles for environment-based configuration.
"""

from enum import Enum
from typing import List
from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from functools import lru_cache


class Environment(str, Enum):
    DEVELOPMENT = "development"
    STAGING = "staging"
    PRODUCTION = "production"


class CarrierVerificationSettings(BaseSettings):
    """Carrier Verification Configuration (EU VIES VAT check)"""
    model_config = SettingsConfigDict(env_prefix="CARRIER_VERIFICATION__")

    # "vies" (real EU VAT check, no key required) | "mock" (deterministic test data)
    provider: str = Field(
        default="vies",
        description="Which verification provider to use: vies or mock",
    )
    vies_base_url: str = "https://ec.europa.eu/taxation_customs/vies/rest-api"
    timeout_seconds: int = 30
    max_retries: int = 3
    retry_delay_seconds: float = 1.0


class ElevenLabsSettings(BaseSettings):
    """ElevenLabs Conversational AI Configuration"""
    model_config = SettingsConfigDict(env_prefix="ELEVENLABS__")

    agent_id: str = Field(
        default="", description="Public agent ID embedded by the browser widget (web/test-call.html)"
    )
    api_key: str = Field(
        default="", description="ElevenLabs API key — only needed for admin/API-side agent management"
    )
    webhook_secret: str = Field(
        default="", description="Shared secret for verifying the (optional) legacy post-call webhook"
    )


class NegotiationSettings(BaseSettings):
    """Negotiation Rules Configuration"""
    model_config = SettingsConfigDict(env_prefix="NEGOTIATION__")

    max_negotiation_rounds: int = 3
    min_acceptable_rate_percentage: float = 0.85
    max_acceptable_rate_percentage: float = 1.10
    auto_accept_within_percentage: float = 0.95
    counter_offer_increment_percentage: float = 0.03


class DashboardSettings(BaseSettings):
    """Dashboard display & aggregation constants"""
    model_config = SettingsConfigDict(env_prefix="DASHBOARD__")

    recent_calls_limit: int = 50
    daily_volume_days: int = 7
    call_history_default_limit: int = 100
    transcript_preview_length: int = 200
    demo_max_count: int = 1000


class MonitoringSettings(BaseSettings):
    """Monitoring and Observability"""
    model_config = SettingsConfigDict(env_prefix="MONITORING__", extra="ignore")

    log_level: str = "INFO"
    log_format: str = "json"
    # Expose Prometheus metrics at /metrics (business + HTTP server metrics)
    prometheus_enabled: bool = False
    # OTLP/HTTP collector base URL for traces (e.g. http://tempo:4318). Empty = tracing off.
    otlp_endpoint: str = ""


class APISettings(BaseSettings):
    """API Server Configuration"""
    model_config = SettingsConfigDict(env_prefix="API__")

    host: str = "0.0.0.0"
    port: int = 8000
    api_key: str = Field(default="", description="API Key for authentication")
    allowed_origins: List[str] = ["*"]
    database_path: str = Field(default="/data/calls.db", description="Path to the SQLite database file")


class AppSettings(BaseSettings):
    """Main Application Settings"""
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        env_nested_delimiter="__",
        extra="ignore",
    )

    environment: Environment = Environment.DEVELOPMENT
    app_name: str = "Carrier Load Automation"
    version: str = "1.0.0"
    debug: bool = False

    carrier_verification: CarrierVerificationSettings = Field(
        default_factory=CarrierVerificationSettings
    )
    elevenlabs: ElevenLabsSettings = Field(default_factory=ElevenLabsSettings)
    negotiation: NegotiationSettings = Field(default_factory=NegotiationSettings)
    dashboard: DashboardSettings = Field(default_factory=DashboardSettings)
    monitoring: MonitoringSettings = Field(default_factory=MonitoringSettings)
    api: APISettings = Field(default_factory=APISettings)

    @model_validator(mode="after")
    def enforce_production_secrets(self) -> "AppSettings":
        if self.environment == Environment.PRODUCTION:
            if not self.api.api_key:
                raise ValueError(
                    "API__API_KEY must be set in production. "
                    "Refusing to start without authentication configured."
                )
            if self.api.allowed_origins == ["*"]:
                raise ValueError(
                    "API__ALLOWED_ORIGINS must be set to specific domain(s) in production. "
                    "Refusing to start with wildcard CORS policy."
                )
        return self

    @property
    def is_production(self) -> bool:
        return self.environment == Environment.PRODUCTION

    @property
    def is_development(self) -> bool:
        return self.environment == Environment.DEVELOPMENT


@lru_cache()
def get_settings() -> AppSettings:
    """Get cached application settings."""
    return AppSettings()
