"""JSON config loader — lightweight, returns defaults from settings."""

import json
import os
from app.config import settings as defaults


def load(config_path=None):
    """Load config from a JSON file, falling back to settings.py defaults.

    Args:
        config_path: path to a JSON config file, or None
    Returns:
        dict of config values (merged: file values override defaults)
    """
    cfg = {k: v for k, v in vars(defaults).items()
           if not k.startswith("_") and k.isupper()}

    if config_path and os.path.isfile(config_path):
        try:
            with open(config_path, "r") as f:
                overrides = json.load(f)
            cfg.update(overrides)
        except (json.JSONDecodeError, IOError):
            pass  # use defaults on error

    return cfg


def save(config_path, cfg_dict):
    """Save a config dict to a JSON file."""
    os.makedirs(os.path.dirname(config_path) or ".", exist_ok=True)
    with open(config_path, "w") as f:
        json.dump(cfg_dict, f, indent=2)
