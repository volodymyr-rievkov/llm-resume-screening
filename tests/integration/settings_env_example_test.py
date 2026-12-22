from pathlib import Path

from llm_resume_screening.config import Settings
from tests.shared.factories.settings import SettingsFactory


def test_env_example_keys_match_settings_fields(env_example_path: Path) -> None:
    lines = env_example_path.read_text(encoding="utf-8").splitlines()
    keys = {line.split("=", 1)[0] for line in lines if line and not line.startswith("#")}

    assert keys == {name.upper() for name in Settings.model_fields}


def test_env_example_values_equal_settings_defaults(env_dir: Path, env_example_path: Path) -> None:
    settings = Settings(_env_file=env_example_path)

    assert settings.model_dump(exclude={"llm_api_key"}) == SettingsFactory.build().model_dump(exclude={"llm_api_key"})
    assert settings.llm_api_key.get_secret_value() == ""
