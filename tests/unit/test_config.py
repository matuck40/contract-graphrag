"""Settings for the agent (phase 5): defaults from spec 9.1, secrets hidden."""

from contract_graphrag.config import Settings

REQUIRED = {
    "openai_api_key": "k",
}


def make(**extra) -> Settings:
    # _env_file=None: the test must not read the developer's .env.
    return Settings(_env_file=None, **REQUIRED, **extra)


def test_agent_limits_default_to_the_spec():
    settings = make()
    assert settings.agent_recursion_limit == 12
    assert settings.agent_timeout_s == 60
