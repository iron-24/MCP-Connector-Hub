import logging
import os

import yaml
from dotenv import load_dotenv

logger = logging.getLogger(__name__)

_config: dict | None = None


def get_config() -> dict:
    global _config
    if _config is None:
        _config = _load_config()
    return _config


def _load_config() -> dict:
    load_dotenv()

    config_path = os.environ.get("MCP_CONFIG_PATH", "config.yaml")

    if not os.path.exists(config_path):
        raise FileNotFoundError(
            f"Config file not found: '{config_path}'. "
            "Copy config.example.yaml to config.yaml and fill in your settings."
        )

    with open(config_path) as f:
        config = yaml.safe_load(f)

    if not isinstance(config, dict):
        raise ValueError("config.yaml must be a YAML mapping at the top level.")

    if "connectors" not in config:
        raise ValueError(
            "config.yaml is missing the required top-level 'connectors' key."
        )

    if not isinstance(config["connectors"], dict):
        raise ValueError(
            "'connectors' in config.yaml must be a mapping of connector name to settings."
        )

    return config
