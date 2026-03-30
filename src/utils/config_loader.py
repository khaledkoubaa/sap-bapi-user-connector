"""Configuration loader with environment variable substitution."""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any

import yaml


_ENV_VAR_PATTERN = re.compile(r"\$\{(\w+)(?::(.+?))?\}")


def _substitute_env_vars(value: str) -> str:
    """Replace ${VAR_NAME} or ${VAR_NAME:default} with environment variable values."""
    def _replacer(match: re.Match) -> str:
        var_name = match.group(1)
        default = match.group(2)
        env_value = os.environ.get(var_name)
        if env_value is not None:
            return env_value
        if default is not None:
            return default
        raise EnvironmentError(
            f"Environment variable '{var_name}' is not set and no default provided"
        )
    return _ENV_VAR_PATTERN.sub(_replacer, value)


def _process_config(obj: Any) -> Any:
    """Recursively process config values, substituting env vars in strings."""
    if isinstance(obj, str):
        return _substitute_env_vars(obj)
    elif isinstance(obj, dict):
        return {k: _process_config(v) for k, v in obj.items()}
    elif isinstance(obj, list):
        return [_process_config(item) for item in obj]
    return obj


class ConnectorConfig:
    """Typed configuration wrapper for the SAP connector."""

    def __init__(self, config_path: str | Path) -> None:
        self._path = Path(config_path)
        if not self._path.exists():
            raise FileNotFoundError(f"Config file not found: {self._path}")

        with open(self._path, "r") as f:
            raw = yaml.safe_load(f)

        self._data: dict = _process_config(raw)

    # --- SAP ---
    @property
    def sap_connection_params(self) -> dict[str, str]:
        sap = self._data["sap"]
        return {
            "ashost": sap["ashost"],
            "sysnr": sap["sysnr"],
            "client": sap["client"],
            "user": sap["user"],
            "passwd": sap["passwd"],
            "lang": sap.get("lang", "EN"),
        }

    @property
    def sap_pool_size(self) -> int:
        return int(self._data["sap"].get("pool_size", 5))

    @property
    def sap_timeout(self) -> int:
        return int(self._data["sap"].get("timeout", 30))

    # --- MySQL ---
    @property
    def mysql_params(self) -> dict[str, Any]:
        m = self._data["mysql"]
        return {
            "host": m["host"],
            "port": int(m.get("port", 3306)),
            "database": m["database"],
            "user": m["user"],
            "password": m["password"],
            "pool_size": int(m.get("pool_size", 5)),
            "pool_name": m.get("pool_name", "sap_connector_pool"),
        }

    # --- Cache ---
    @property
    def cache_enabled(self) -> bool:
        return bool(self._data.get("cache", {}).get("enabled", True))

    @property
    def cache_ttl(self) -> int:
        return int(self._data.get("cache", {}).get("ttl_seconds", 300))

    @property
    def cache_user_list_ttl(self) -> int:
        return int(self._data.get("cache", {}).get("user_list_ttl", 600))

    # --- Logging ---
    @property
    def log_level(self) -> str:
        return self._data.get("logging", {}).get("level", "INFO")

    @property
    def log_format(self) -> str:
        return self._data.get("logging", {}).get("format", "json")

    @property
    def log_file(self) -> str | None:
        return self._data.get("logging", {}).get("file")

    # --- Attribute mapping ---
    @property
    def user_field_mappings(self) -> list[dict]:
        return self._data.get("attribute_mapping", {}).get("user_fields", [])

    @property
    def role_field_mappings(self) -> list[dict]:
        return self._data.get("attribute_mapping", {}).get("role_fields", [])

    # --- Role filter ---
    @property
    def role_include_prefixes(self) -> list[str]:
        return self._data.get("role_filter", {}).get("include_prefixes", [])

    @property
    def role_exclude_prefixes(self) -> list[str]:
        return self._data.get("role_filter", {}).get("exclude_prefixes", [])

    def raw(self) -> dict:
        """Return the full parsed config dict."""
        return self._data
