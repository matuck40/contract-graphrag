"""Project settings, read from the environment or the .env file.

Keys and passwords live only in .env (ignored by Git), never in code.
Secret fields are SecretStr: printing them shows "**********", and the real
value is only read with .get_secret_value() where it is needed.
"""

from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

Effort = Literal["low", "medium", "high", "xhigh", "max"]
# The lists of CUAD contracts (ingestion/contract_lists.json); "dev" is
# dev_first and dev_new together.
ListName = Literal["heldout", "dev_first", "dev_new", "dev", "reserve"]


class Settings(BaseSettings):
    """Each field is filled from the variable with the same name in upper case
    (openai_api_key <- OPENAI_API_KEY). A field without a default is required:
    if it is missing, creating Settings fails at once with a clear message."""

    # Read .env from the current folder (the repository root); variables
    # read by other tools (POSTGRES_PASSWORD for Docker, LANGSMITH_*) are
    # ignored here.
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    openai_api_key: SecretStr
    embedding_model: str = "text-embedding-3-small"
    embedding_dimensions: int = 1024  # the OpenArch index is fixed at 1024
    # The model of the agent, and the model that extracts the graph facts and
    # checks the clauses. Two settings with no fallback between them: the
    # second also names the folder of the graphs (ingestion/extraction/run_dirs.py).
    llm_model: str = Field(default="claude-haiku-5-5", min_length=1)
    extraction_model: str = Field(default="claude-haiku-5-5", min_length=1)
    # The contracts the ingestion and the extraction evaluation work on. The
    # default is the 30 the golden set was made for.
    contract_list: ListName = "dev_first"
    # Claude only: how much it thinks, and the most it may write in one answer
    # (its thinking counts towards the limit).
    llm_effort: Effort = "low"
    llm_max_tokens: int = Field(default=16000, gt=0)
    # None: pass no key, and the SDK looks for an `ant auth login` sign-in.
    anthropic_api_key: SecretStr | None = None

    @field_validator("anthropic_api_key", mode="before")
    @classmethod
    def _empty_key_is_none(cls, value: object) -> object:
        """An empty ANTHROPIC_API_KEY= line in .env means the same as no line."""
        return None if value == "" else value


def provider(model: str) -> Literal["anthropic", "openai"]:
    """Who serves a model, read from its name (phase 16, D1): the one place
    where this is decided."""
    return "anthropic" if model.startswith("claude-") else "openai"


@lru_cache
def get_settings() -> Settings:
    """Return the settings; .env is read on the first call only (cached)."""
    return Settings()
