"""Data models for SAP users, roles, and BAPI responses."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from enum import Enum
from typing import Any


class UserLockStatus(Enum):
    """SAP user lock flags."""
    UNLOCKED = 0
    LOCKED_BY_ADMIN = 32
    LOCKED_BY_FAILED_LOGINS = 64
    LOCKED_BOTH = 128


@dataclass
class SAPRole:
    """Represents an SAP activity group (role) assignment."""
    role_name: str                          # AGR_NAME
    from_date: date | None = None           # FROM_DAT
    to_date: date | None = None             # TO_DAT
    org_flag: str = ""                      # ORG_FLAG

    def is_active(self) -> bool:
        today = date.today()
        if self.from_date and today < self.from_date:
            return False
        if self.to_date and today > self.to_date:
            return False
        return True

    def to_dict(self) -> dict[str, Any]:
        return {
            "role_name": self.role_name,
            "from_date": self.from_date.isoformat() if self.from_date else None,
            "to_date": self.to_date.isoformat() if self.to_date else None,
            "org_flag": self.org_flag,
            "is_active": self.is_active(),
        }


@dataclass
class SAPUser:
    """Represents a SAP user account with profile and role data."""
    username: str                           # USERNAME / BNAME
    first_name: str = ""                    # FIRSTNAME
    last_name: str = ""                     # LASTNAME
    email: str = ""                         # E_MAIL (from ADDRESS data)
    department: str = ""                    # DEPARTMENT
    job_title: str = ""                     # FUNCTION
    phone: str = ""                         # TEL_NUMBER
    user_type: str = ""                     # USTYP (Dialog, System, etc.)
    lock_status: UserLockStatus = UserLockStatus.UNLOCKED  # UFLAG
    valid_from: date | None = None          # GLTGV
    valid_to: date | None = None            # GLTGB
    last_logon: datetime | None = None      # LTIME / TRDAT
    roles: list[SAPRole] = field(default_factory=list)
    raw_data: dict = field(default_factory=dict, repr=False)

    @property
    def full_name(self) -> str:
        return f"{self.first_name} {self.last_name}".strip()

    @property
    def is_locked(self) -> bool:
        return self.lock_status != UserLockStatus.UNLOCKED

    @property
    def active_roles(self) -> list[SAPRole]:
        return [r for r in self.roles if r.is_active()]

    @property
    def role_names(self) -> list[str]:
        return [r.role_name for r in self.roles]

    def to_dict(self) -> dict[str, Any]:
        return {
            "username": self.username,
            "first_name": self.first_name,
            "last_name": self.last_name,
            "full_name": self.full_name,
            "email": self.email,
            "department": self.department,
            "job_title": self.job_title,
            "phone": self.phone,
            "user_type": self.user_type,
            "is_locked": self.is_locked,
            "lock_status": self.lock_status.name,
            "valid_from": self.valid_from.isoformat() if self.valid_from else None,
            "valid_to": self.valid_to.isoformat() if self.valid_to else None,
            "roles": [r.to_dict() for r in self.roles],
            "active_role_count": len(self.active_roles),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "SAPUser":
        """Reconstruct a SAPUser from a to_dict() output (e.g. cache)."""
        roles = []
        for r in data.get("roles", []):
            roles.append(SAPRole(
                role_name=r.get("role_name", ""),
                from_date=date.fromisoformat(r["from_date"]) if r.get("from_date") else None,
                to_date=date.fromisoformat(r["to_date"]) if r.get("to_date") else None,
                org_flag=r.get("org_flag", ""),
            ))

        lock_name = data.get("lock_status", "UNLOCKED")
        try:
            lock = UserLockStatus[lock_name]
        except KeyError:
            lock = UserLockStatus.UNLOCKED

        return cls(
            username=data.get("username", ""),
            first_name=data.get("first_name", ""),
            last_name=data.get("last_name", ""),
            email=data.get("email", ""),
            department=data.get("department", ""),
            job_title=data.get("job_title", ""),
            phone=data.get("phone", ""),
            user_type=data.get("user_type", ""),
            lock_status=lock,
            valid_from=date.fromisoformat(data["valid_from"]) if data.get("valid_from") else None,
            valid_to=date.fromisoformat(data["valid_to"]) if data.get("valid_to") else None,
            roles=roles,
        )


@dataclass
class BAPIReturn:
    """Represents a BAPI RETURN structure (success/error messages)."""
    type: str = ""       # S=Success, E=Error, W=Warning, I=Info, A=Abort
    id: str = ""         # Message class
    number: str = ""     # Message number
    message: str = ""    # Message text
    log_no: str = ""     # Log number
    log_msg_no: str = "" # Log message number

    @property
    def is_success(self) -> bool:
        return self.type in ("S", "", " ")

    @property
    def is_error(self) -> bool:
        return self.type in ("E", "A")

    @classmethod
    def from_sap(cls, data: dict) -> BAPIReturn:
        return cls(
            type=data.get("TYPE", ""),
            id=data.get("ID", ""),
            number=data.get("NUMBER", ""),
            message=data.get("MESSAGE", ""),
            log_no=data.get("LOG_NO", ""),
            log_msg_no=data.get("LOG_MSG_NO", ""),
        )


@dataclass
class BAPIResult:
    """Wraps the result of any BAPI call with return messages and data."""
    success: bool
    data: Any = None
    return_messages: list[BAPIReturn] = field(default_factory=list)
    raw_response: dict = field(default_factory=dict, repr=False)

    @property
    def error_message(self) -> str:
        errors = [r.message for r in self.return_messages if r.is_error]
        return "; ".join(errors) if errors else ""

    @classmethod
    def from_bapi_response(cls, response: dict, data: Any = None) -> BAPIResult:
        """Parse a standard BAPI response with RETURN table."""
        returns = []
        return_data = response.get("RETURN", [])

        # RETURN can be a single dict or a list
        if isinstance(return_data, dict):
            return_data = [return_data]

        for entry in return_data:
            returns.append(BAPIReturn.from_sap(entry))

        has_error = any(r.is_error for r in returns)

        return cls(
            success=not has_error,
            data=data,
            return_messages=returns,
            raw_response=response,
        )
