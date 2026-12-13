from pathlib import Path

from cloudnova_query.config import load_settings


def test_defaults():
    settings = load_settings({})
    assert settings.data_file == Path("data/cloudnova_invoices.csv")
    assert settings.model == "claude-opus-5-5"


def test_environment_overrides():
    settings = load_settings(
        {"CLOUDNOVA_DATA_FILE": "other/export.csv", "CLOUDNOVA_MODEL": "some-model"}
    )
    assert settings.data_file == Path("other/export.csv")
    assert settings.model == "some-model"


def test_blank_values_fall_back_to_defaults():
    assert load_settings({"CLOUDNOVA_MODEL": "  "}) == load_settings({})
