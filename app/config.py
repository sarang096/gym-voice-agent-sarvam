from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Platform-wide settings. Anything a gym can choose for itself (name, calling hours,
    limits) lives on its row in the gyms table instead."""
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    environment: str = "development"  # development | production
    dry_run: bool = True
    outbound_enabled: bool = True  # kill switch for every gym at once
    database_url: str = "sqlite:///./gym.db"

    # Supabase Auth: gym owners sign in there, and this backend checks their token
    supabase_url: str = ""  # https://<project-ref>.supabase.co
    supabase_anon_key: str = ""  # public: the website needs it to show the login form
    supabase_jwt_secret: str = ""  # only for projects still on the legacy shared secret

    tool_secret: str = ""
    bolna_webhook_secret: str = ""

    # All gyms share one Bolna account, so this caps calls at once across every gym.
    # Each gym also has its own, lower limit.
    max_concurrent_calls: int = 10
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
    whatsapp_template: str = "renewal_reminder"  # for WhatsApp campaigns
    whatsapp_followup_template: str = "call_followup"  # sent after a call they answered
    whatsapp_template_lang: str = "en"
    whatsapp_api_version: str = "v23.0"

    def problems(self) -> list[str]:
        """What must be fixed before production starts."""
        out = []
        for name in ("tool_secret", "bolna_webhook_secret"):
            if len(getattr(self, name)) < 24:
                out.append(f"{name.upper()} must be at least 24 characters")
        if self.tool_secret == self.bolna_webhook_secret:
            out.append("TOOL_SECRET and BOLNA_WEBHOOK_SECRET must be different")
        if not (self.supabase_url and self.supabase_anon_key):
            out.append("SUPABASE_URL and SUPABASE_ANON_KEY are needed for gym owners to sign in")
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
