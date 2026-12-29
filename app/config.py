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

    tool_secret: str = ""  # Sarvam sends it along whenever the agent uses one of its functions
    public_url: str = ""  # this backend's own https address, where Sarvam sends the result of each call

    # All gyms share one Sarvam account, so this caps calls at once across every gym. Pay as you go allows 4.
    # Each gym also has its own, lower limit.
    max_concurrent_calls: int = 4
    run_worker_in_api: bool = True  # production runs app.worker separately
    retention_days: int = 90  # transcripts and message text are wiped after this
    worker_interval_seconds: int = 5

    sarvam_api_key: str = ""
    sarvam_org_id: str = ""
    sarvam_workspace_id: str = ""
    sarvam_deployment_id: str = ""  # on Sarvam's website, it holds the agent, its version and its phone number
    sarvam_webhook_secret: str = ""  # stays on this server: it proves that a result belongs to one of our calls

    whatsapp_token: str = ""
    whatsapp_phone_number_id: str = ""
    whatsapp_app_secret: str = ""
    whatsapp_verify_token: str = ""
    whatsapp_template: str = "renewal_reminder"  # for WhatsApp campaigns
    whatsapp_followup_template: str = "call_followup"  # sent after a call they answered
    whatsapp_template_lang: str = "en"
    whatsapp_api_version: str = "v23.0"

    def sarvam_problems(self) -> list[str]:
        """What is still missing before a real call can be placed."""
        out = [f"{name.upper()} is missing" for name in ("public_url", "sarvam_api_key", "sarvam_org_id", "sarvam_workspace_id",
                                                         "sarvam_deployment_id", "sarvam_webhook_secret")
               if not getattr(self, name)]
        if self.public_url and not self.public_url.startswith("https://"):
            out.append("PUBLIC_URL must start with https://")
        return out

    def problems(self) -> list[str]:
        """What must be fixed before production starts."""
        out = []
        for name in ("tool_secret", "sarvam_webhook_secret"):
            if len(getattr(self, name)) < 24:
                out.append(f"{name.upper()} must be at least 24 characters")
        if self.tool_secret == self.sarvam_webhook_secret:
            out.append("TOOL_SECRET and SARVAM_WEBHOOK_SECRET must be different")
        if not (self.supabase_url and self.supabase_anon_key):
            out.append("SUPABASE_URL and SUPABASE_ANON_KEY are needed for gym owners to sign in")
        if self.database_url.startswith("sqlite"):
            out.append("DATABASE_URL must be Postgres")
        if self.run_worker_in_api:
            out.append("RUN_WORKER_IN_API must be false (run python -m app.worker instead)")
        if not self.dry_run:
            out += self.sarvam_problems()
        wa = [self.whatsapp_token, self.whatsapp_phone_number_id, self.whatsapp_app_secret, self.whatsapp_verify_token]
        if any(wa) and not all(wa):
            out.append("Fill in all four WHATSAPP_ credentials, or none of them")
        return out


settings = Settings()
