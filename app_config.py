from dataclasses import dataclass
import os


@dataclass(frozen=True)
class Settings:
    openai_api_key: str = os.getenv("OPENAI_API_KEY", "")
    openai_model: str = os.getenv("OPENAI_MODEL", "gpt-5")
    openai_base_url: str = os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1")
    shortlist_size: int = int(os.getenv("SHORTLIST_SIZE", "40"))
    request_timeout_seconds: int = int(os.getenv("OPENAI_TIMEOUT_SECONDS", "90"))


settings = Settings()
