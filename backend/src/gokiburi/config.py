from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

SourceMode = Literal["mock", "live"]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="GOKIBURI_", env_file=".env", env_file_encoding="utf-8"
    )

    wanikani_mode: SourceMode = "mock"
    generation_mode: SourceMode = "mock"
    data_dir: Path = Path("data")
    wanikani_api_token: SecretStr | None = Field(
        default=None, validation_alias="WANIKANI_API_TOKEN"
    )
    openai_api_key: SecretStr | None = Field(
        default=None, validation_alias="OPENAI_API_KEY"
    )
    openai_model: str | None = Field(default=None, validation_alias="OPENAI_MODEL")

