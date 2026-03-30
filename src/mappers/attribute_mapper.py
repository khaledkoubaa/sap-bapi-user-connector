"""Attribute mapping engine: SAP fields ↔ external/canonical fields.

Supports directional mapping (push, pull, both) and field transformations.
Driven by the attribute_mapping section in config.yaml.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any, Callable

from src.models.user import SAPUser
from src.utils.logger import ConnectorLogger

logger = ConnectorLogger.get_logger("mapper")


# ---------------------------------------------------------------------------
# Built-in transform functions
# ---------------------------------------------------------------------------

def _lowercase(value: str) -> str:
    return value.lower() if isinstance(value, str) else value


def _uppercase(value: str) -> str:
    return value.upper() if isinstance(value, str) else value


def _bool_from_lock_flag(value: str) -> bool:
    """Convert SAP UFLAG ('0', '32', '64', '128') to boolean."""
    try:
        return int(value) != 0
    except (ValueError, TypeError):
        return False


def _sap_date_to_iso(value: str) -> str | None:
    """Convert SAP date YYYYMMDD to ISO 8601 string."""
    if not value or value.strip() == "" or value == "00000000":
        return None
    try:
        return datetime.strptime(value, "%Y%m%d").date().isoformat()
    except ValueError:
        return value


def _iso_to_sap_date(value: str) -> str:
    """Convert ISO 8601 date string to SAP YYYYMMDD."""
    if not value:
        return "00000000"
    try:
        d = date.fromisoformat(value)
        return d.strftime("%Y%m%d")
    except ValueError:
        return value


_TRANSFORMS: dict[str, Callable] = {
    "lowercase": _lowercase,
    "uppercase": _uppercase,
    "bool_from_lock_flag": _bool_from_lock_flag,
    "sap_date_to_iso": _sap_date_to_iso,
    "iso_to_sap_date": _iso_to_sap_date,
}


class FieldMapping:
    """Single field mapping definition."""

    def __init__(
        self,
        sap_field: str,
        external_field: str,
        direction: str = "both",
        transform: str | None = None,
    ) -> None:
        self.sap_field = sap_field
        self.external_field = external_field
        self.direction = direction  # 'both', 'push', 'pull'
        self.transform_name = transform
        self._transform_fn = _TRANSFORMS.get(transform) if transform else None

    def apply_transform(self, value: Any) -> Any:
        if self._transform_fn:
            return self._transform_fn(value)
        return value

    def supports_direction(self, direction: str) -> bool:
        return self.direction == "both" or self.direction == direction

    def __repr__(self) -> str:
        return (
            f"FieldMapping({self.sap_field} ↔ {self.external_field}, "
            f"dir={self.direction}, transform={self.transform_name})"
        )


class AttributeMapper:
    """Maps between SAP user attributes and external/canonical attributes.

    Reads mapping definitions from config and provides methods to
    convert between SAP and external representations.
    """

    def __init__(
        self,
        user_field_config: list[dict],
        role_field_config: list[dict] | None = None,
    ) -> None:
        self._user_mappings = [
            FieldMapping(
                sap_field=m["sap_field"],
                external_field=m["external_field"],
                direction=m.get("direction", "both"),
                transform=m.get("transform"),
            )
            for m in user_field_config
        ]
        self._role_mappings = [
            FieldMapping(
                sap_field=m["sap_field"],
                external_field=m["external_field"],
                direction=m.get("direction", "both"),
                transform=m.get("transform"),
            )
            for m in (role_field_config or [])
        ]

        logger.info(
            f"AttributeMapper initialized: {len(self._user_mappings)} user fields, "
            f"{len(self._role_mappings)} role fields"
        )

    def sap_user_to_external(self, user: SAPUser) -> dict[str, Any]:
        """Convert a SAPUser to an external/canonical dict (pull direction).

        Args:
            user: SAPUser object from BAPI response

        Returns:
            Dict with external field names and transformed values
        """
        result: dict[str, Any] = {}

        # Map from SAPUser attributes (using a flat lookup)
        sap_data = {
            "USERNAME": user.username,
            "FIRSTNAME": user.first_name,
            "LASTNAME": user.last_name,
            "E_MAIL": user.email,
            "DEPARTMENT": user.department,
            "FUNCTION": user.job_title,
            "TEL_NUMBER": user.phone,
            "UFLAG": str(user.lock_status.value),
        }

        for mapping in self._user_mappings:
            if not mapping.supports_direction("pull"):
                continue
            sap_value = sap_data.get(mapping.sap_field)
            if sap_value is not None:
                result[mapping.external_field] = mapping.apply_transform(sap_value)

        # Map roles
        if self._role_mappings and user.roles:
            result["roles"] = []
            for role in user.roles:
                role_data: dict[str, Any] = {}
                raw_role = {
                    "AGR_NAME": role.role_name,
                    "FROM_DAT": role.from_date.strftime("%Y%m%d") if role.from_date else "",
                    "TO_DAT": role.to_date.strftime("%Y%m%d") if role.to_date else "",
                }
                for mapping in self._role_mappings:
                    if not mapping.supports_direction("pull"):
                        continue
                    val = raw_role.get(mapping.sap_field)
                    if val is not None:
                        role_data[mapping.external_field] = mapping.apply_transform(val)
                result["roles"].append(role_data)

        return result

    def external_to_sap_fields(self, external_data: dict[str, Any]) -> dict[str, str]:
        """Convert external/canonical fields to SAP ADDRESS fields (push direction).

        Args:
            external_data: Dict with external field names

        Returns:
            Dict with SAP field names ready for BAPI_USER_CHANGE
        """
        sap_fields: dict[str, str] = {}

        for mapping in self._user_mappings:
            if not mapping.supports_direction("push"):
                continue
            ext_value = external_data.get(mapping.external_field)
            if ext_value is not None:
                sap_fields[mapping.sap_field] = str(ext_value)

        return sap_fields

    def get_push_fields(self) -> list[FieldMapping]:
        """Return all field mappings that support push direction."""
        return [m for m in self._user_mappings if m.supports_direction("push")]

    def get_pull_fields(self) -> list[FieldMapping]:
        """Return all field mappings that support pull direction."""
        return [m for m in self._user_mappings if m.supports_direction("pull")]

    def register_transform(self, name: str, func: Callable) -> None:
        """Register a custom transform function.

        Args:
            name: Transform name to use in config
            func: Callable that takes a value and returns transformed value
        """
        _TRANSFORMS[name] = func
        logger.info(f"Registered custom transform: {name}")
