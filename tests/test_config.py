from autowire.config import DEFAULTS, load_config, resolve_option


def test_load_config_missing_file(tmp_path):
    path = tmp_path / "nonexistent.toml"
    result = load_config(path)
    assert result == {}


def test_load_config_valid(tmp_path):
    config_file = tmp_path / "test.toml"
    config_file.write_text('[defaults]\nregion = "eu-west-1"\nport = 9999\n')
    result = load_config(config_file)
    assert result["region"] == "eu-west-1"
    assert result["port"] == 9999


def test_load_config_no_defaults_section(tmp_path):
    config_file = tmp_path / "test.toml"
    config_file.write_text('[other]\nfoo = "bar"\n')
    result = load_config(config_file)
    assert result == {}


def test_resolve_option_cli_wins():
    config = {"region": "eu-west-1"}
    assert resolve_option("us-west-2", config, "region") == "us-west-2"


def test_resolve_option_config_wins_over_default():
    config = {"port": 9999}
    assert resolve_option(None, config, "port") == 9999


def test_resolve_option_falls_back_to_default():
    assert resolve_option(None, {}, "instance_type") == DEFAULTS["instance_type"]


def test_resolve_option_missing_everywhere():
    assert resolve_option(None, {}, "nonexistent_key") is None
