from pathlib import PurePath

import pytest

from faktura.config import Config, ConfigError
from faktura.env import Env
from faktura.i18n import Lang
from samples import EXAMPLE_CONFIG

EXAMPLE = EXAMPLE_CONFIG.read_text(encoding="utf-8")


def test_the_example_is_a_valid_config():
    config, repaired = Config.parse(EXAMPLE)
    assert repaired is None
    assert config.problems() == []
    assert config.payment_days == 7
    assert config.buyer()[0] == "client"
    assert config.currency_for("uk") == "EUR"
    assert config.currency_for("client") == "PLN"
    assert config.buyer_keys() == ["client", "uk"]


def test_an_old_ksef_env_still_loads_but_is_flagged_and_dropped_on_save():
    old = EXAMPLE.replace('"language"', '"ksef_env": "prod",\n  "language"', 1)
    config, _ = Config.parse(old)
    assert "ksef_env is no longer used" in config.problems()[0]
    assert "ksef_env" not in config.to_json()
    assert "ksef_env" not in config.model_dump_json()


def test_repairs_textedit_smart_quotes():
    smart = EXAMPLE.replace('"language": "pl"', "“language”: “en”", 1)
    config, repaired = Config.parse(smart)
    assert config.language == Lang.EN
    assert repaired is not None and '"language": "en"' in repaired


def test_broken_json_names_the_problem():
    with pytest.raises(ConfigError) as e:
        Config.parse('{ "seller": ')
    assert str(e.value).startswith("config.json:")


def test_unknown_keys_are_rejected():
    with pytest.raises(ConfigError, match=r"config\.json: .*langauge"):
        Config.parse(EXAMPLE.replace('"language"', '"langauge"', 1))


def test_reports_typos():
    config, _ = Config.parse(EXAMPLE)
    config.buyers["client"].nip = "1234567890"
    config.default_buyer = "nobody"
    problems = "\n".join(config.problems())
    assert "buyer 'client' NIP" in problems
    assert "default_buyer 'nobody'" in problems
    with pytest.raises(ConfigError, match="have: client"):
        config.buyer("x")


def test_buyer_defaults():
    config, _ = Config.parse(EXAMPLE)
    config.default_buyer = None
    with pytest.raises(ConfigError, match="which buyer"):
        config.buyer()
    del config.buyers["uk"]
    assert config.buyer()[0] == "client", "the only buyer is the default"
    key, party = config.buyer("client")
    assert key == "client" and type(party).__name__ == "Party"


def test_round_trips_through_json():
    config, _ = Config.parse(EXAMPLE)
    again, repaired = Config.parse(config.to_json())
    assert repaired is None and again == config
    assert '"currency": "EUR"' in config.to_json()


def test_paths_and_contexts():
    config, _ = Config.parse(EXAMPLE)
    assert config.output_path(PurePath("/Users/me")) == PurePath("/Users/me/Desktop")
    with pytest.raises(ConfigError, match=r"ksef test-nip"):
        config.context_nip(Env.TEST)
    assert config.context_nip(Env.PROD) == "5265877635"
    assert config.context_nip(Env.DEMO) == "5265877635"


def test_env_parses_names():
    assert Env("TE ") == Env.TEST and Env("production") == Env.PROD and Env("demo") == Env.DEMO
    with pytest.raises(ValueError, match="use test, demo or prod"):
        Env("live")
