import tomllib
from pathlib import Path
from typing import Any

DEFAULT_CONFIG_PATH = Path.home() / ".autowire.toml"

DEFAULTS = {
    "region": None,
    "instance_type": "t3.micro",
    "port": 51820,
    "dns": "1.1.1.1, 1.0.0.1",
    "client_name": "autowire",
    "ssh_user": "ubuntu",
}


def load_config(path: Path | None = None) -> dict[str, Any]:
    """Load TOML config file. Returns empty dict if file doesn't exist."""
    if path is None:
        path = DEFAULT_CONFIG_PATH
    if not path.exists():
        return {}
    with open(path, "rb") as f:
        data = tomllib.load(f)
    return data.get("defaults", {})


def resolve_option(cli_value: Any, config: dict[str, Any], key: str) -> Any:
    """Resolve an option with priority: CLI flag > config file > hardcoded default."""
    if cli_value is not None:
        return cli_value
    if key in config:
        return config[key]
    return DEFAULTS.get(key)
