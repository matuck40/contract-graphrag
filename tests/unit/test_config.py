"""Settings for the agent (phase 5): defaults from spec 9.1, secrets hidden."""

from contract_graphrag.config import Settings

REQUIRED = {
    "openarch_url": "x",
    "openarch_user": "u",
    "openarch_password": "p",
    "openai_api_key": "k",
    "neo4j_password": "n",
}


def make(**extra) -> Settings:
    # _env_file=None: the test must not read the developer's .env.
    return Settings(_env_file=None, **REQUIRED, **extra)


def test_agent_limits_default_to_the_spec():
    settings = make()
    assert settings.agent_recursion_limit == 12
    assert settings.agent_timeout_s == 60


def test_postgres_url_is_optional_and_secret():
    assert make().postgres_url is None
    settings = make(postgres_url="postgresql://graphrag:s3cret@localhost:5432/graphrag")
    # The URL carries the password: printing the settings must not show it.
    assert "s3cret" not in repr(settings)
    assert settings.postgres_url.get_secret_value().endswith("/graphrag")
