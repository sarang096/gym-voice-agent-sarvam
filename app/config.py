from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    environment: str = "development"  # development | production
    dry_run: bool = True
    outbound_enabled: bool = True
    database_url: str = "sqlite:///./gym.db"
    timezone: str = "Asia/Kolkata"
    gym_name: str = "FitZone Gym"

    admin_key: str = ""
    tool_secret: str = ""
    bolna_webhook_secret: str = ""

    call_start_hour: int = 10
    call_end_hour: int = 19
    allowed_weekdays: str = "0,1,2,3,4,5"  # Monday = 0
    days_before_expiry: int = 7
    days_after_expiry: int = 7
    min_gap_hours: int = 48
    max_attempts: int = 3
    max_callbacks: int = 2
    max_concurrent_calls: int = 3
    run_worker_in_api: bool = True  # production runs app.worker separately
    retention_days: int = 90  # transcripts and message text are wiped after this
    worker_interval_seconds: int = 5

    bolna_api_key: str = ""
    bolna_agent_id: str = ""
    bolna_from_number: str = ""

    whatsapp_token: str = ""
    whatsapp_phone_number_id: str = ""
    whatsapp_app_secret: str = ""
    whatsapp_verify_token: str = ""
    whatsapp_template: str = "renewal_reminder"
    whatsapp_template_lang: str = "en"
    whatsapp_api_version: str = "v23.0"

    @property
    def weekdays(self) -> set[int]:
        return {int(d) for d in self.allowed_weekdays.split(",") if d.strip()}


    def problems(self) -> list[str]:
        """What must be fixed before production starts."""
        out = []
        for name in ("admin_key", "tool_secret", "bolna_webhook_secret"):
            if len(getattr(self, name)) < 24:
                out.append(f"{name.upper()} must be at least 24 characters")
        if len({self.admin_key, self.tool_secret, self.bolna_webhook_secret}) < 3:
            out.append("ADMIN_KEY, TOOL_SECRET and BOLNA_WEBHOOK_SECRET must all be different")
        if self.database_url.startswith("sqlite"):
            out.append("DATABASE_URL must be Postgres")
        if self.run_worker_in_api:
            out.append("RUN_WORKER_IN_API must be false (run python -m app.worker instead)")
        if not self.dry_run:
            for name in ("bolna_api_key", "bolna_agent_id", "bolna_from_number"):
                if not getattr(self, name):
                    out.append(f"{name.upper()} is missing")
        wa = [self.whatsapp_token, self.whatsapp_phone_number_id, self.whatsapp_app_secret, self.whatsapp_verify_token]
        if any(wa) and not all(wa):
            out.append("Fill in all four WHATSAPP_ credentials, or none of them")
        return out


settings = Settings()
