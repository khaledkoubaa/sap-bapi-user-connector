"""Mock SAP BAPI layer for development and testing without SAP access.

Simulates RFC function calls with realistic response structures matching
actual SAP BAPI return formats.
"""

from __future__ import annotations

import copy
from datetime import date, datetime
from typing import Any

from src.utils.logger import ConnectorLogger

logger = ConnectorLogger.get_logger("mock")


# ---------------------------------------------------------------------------
# Mock user database
# ---------------------------------------------------------------------------
_MOCK_USERS: dict[str, dict[str, Any]] = {
    "JDOE001": {
        "ADDRESS": {
            "FIRSTNAME": "John",
            "LASTNAME": "Doe",
            "E_MAIL": "john.doe@example.com",
            "DEPARTMENT": "Finance",
            "FUNCTION": "Senior Analyst",
            "TEL_NUMBER": "+1-555-0101",
        },
        "LOGONDATA": {
            "GLTGV": "20220101",  # valid from
            "GLTGB": "99991231",  # valid to
            "USTYP": "A",         # Dialog user
        },
        "ISLOCKED": {"WRNG_LOGON": "", "LOCAL_LOCK": "", "GLOB_LOCK": "", "NO_USER_PW": ""},
        "ACTIVITYGROUPS": [
            {"AGR_NAME": "Z_FINANCE_APPROVER", "FROM_DAT": "20220101", "TO_DAT": "99991231", "ORG_FLAG": ""},
            {"AGR_NAME": "Z_PURCHASE_VIEW", "FROM_DAT": "20230601", "TO_DAT": "99991231", "ORG_FLAG": ""},
            {"AGR_NAME": "Z_REPORT_VIEWER", "FROM_DAT": "20210101", "TO_DAT": "20231231", "ORG_FLAG": ""},
        ],
        "UCLASS": {"UFLAG": "0"},
    },
    "ASMITH02": {
        "ADDRESS": {
            "FIRSTNAME": "Alice",
            "LASTNAME": "Smith",
            "E_MAIL": "alice.smith@example.com",
            "DEPARTMENT": "IT",
            "FUNCTION": "System Administrator",
            "TEL_NUMBER": "+1-555-0102",
        },
        "LOGONDATA": {
            "GLTGV": "20210601",
            "GLTGB": "99991231",
            "USTYP": "A",
        },
        "ISLOCKED": {"WRNG_LOGON": "", "LOCAL_LOCK": "", "GLOB_LOCK": "", "NO_USER_PW": ""},
        "ACTIVITYGROUPS": [
            {"AGR_NAME": "Z_IT_ADMIN", "FROM_DAT": "20210601", "TO_DAT": "99991231", "ORG_FLAG": ""},
            {"AGR_NAME": "Z_USER_MANAGEMENT", "FROM_DAT": "20210601", "TO_DAT": "99991231", "ORG_FLAG": ""},
            {"AGR_NAME": "SAP_ALL", "FROM_DAT": "20210601", "TO_DAT": "99991231", "ORG_FLAG": ""},
        ],
        "UCLASS": {"UFLAG": "0"},
    },
    "BJONES03": {
        "ADDRESS": {
            "FIRSTNAME": "Bob",
            "LASTNAME": "Jones",
            "E_MAIL": "bob.jones@example.com",
            "DEPARTMENT": "HR",
            "FUNCTION": "HR Manager",
            "TEL_NUMBER": "+1-555-0103",
        },
        "LOGONDATA": {
            "GLTGV": "20200301",
            "GLTGB": "99991231",
            "USTYP": "A",
        },
        "ISLOCKED": {"WRNG_LOGON": "X", "LOCAL_LOCK": "X", "GLOB_LOCK": "", "NO_USER_PW": ""},
        "ACTIVITYGROUPS": [
            {"AGR_NAME": "Z_HR_MANAGER", "FROM_DAT": "20200301", "TO_DAT": "99991231", "ORG_FLAG": ""},
            {"AGR_NAME": "Z_PAYROLL_VIEW", "FROM_DAT": "20200301", "TO_DAT": "99991231", "ORG_FLAG": ""},
        ],
        "UCLASS": {"UFLAG": "32"},
    },
    "CWILSON04": {
        "ADDRESS": {
            "FIRSTNAME": "Carol",
            "LASTNAME": "Wilson",
            "E_MAIL": "carol.wilson@example.com",
            "DEPARTMENT": "Procurement",
            "FUNCTION": "Procurement Lead",
            "TEL_NUMBER": "+1-555-0104",
        },
        "LOGONDATA": {
            "GLTGV": "20230101",
            "GLTGB": "99991231",
            "USTYP": "A",
        },
        "ISLOCKED": {"WRNG_LOGON": "", "LOCAL_LOCK": "", "GLOB_LOCK": "", "NO_USER_PW": ""},
        "ACTIVITYGROUPS": [
            {"AGR_NAME": "Z_PURCHASE_APPROVER", "FROM_DAT": "20230101", "TO_DAT": "99991231", "ORG_FLAG": ""},
            {"AGR_NAME": "Z_VENDOR_MANAGEMENT", "FROM_DAT": "20230101", "TO_DAT": "99991231", "ORG_FLAG": ""},
        ],
        "UCLASS": {"UFLAG": "0"},
    },
    "SVC_RFC": {
        "ADDRESS": {
            "FIRSTNAME": "RFC",
            "LASTNAME": "Service",
            "E_MAIL": "rfc.service@example.com",
            "DEPARTMENT": "IT",
            "FUNCTION": "Service Account",
            "TEL_NUMBER": "",
        },
        "LOGONDATA": {
            "GLTGV": "20200101",
            "GLTGB": "99991231",
            "USTYP": "B",   # System user
        },
        "ISLOCKED": {"WRNG_LOGON": "", "LOCAL_LOCK": "", "GLOB_LOCK": "", "NO_USER_PW": ""},
        "ACTIVITYGROUPS": [
            {"AGR_NAME": "Z_RFC_ACCESS", "FROM_DAT": "20200101", "TO_DAT": "99991231", "ORG_FLAG": ""},
        ],
        "UCLASS": {"UFLAG": "0"},
    },
}


def _success_return(message: str = "Operation successful") -> dict:
    return {"TYPE": "S", "ID": "", "NUMBER": "000", "MESSAGE": message, "LOG_NO": "", "LOG_MSG_NO": ""}


def _error_return(message: str) -> dict:
    return {"TYPE": "E", "ID": "01", "NUMBER": "224", "MESSAGE": message, "LOG_NO": "", "LOG_MSG_NO": ""}


class SAPMockClient:
    """Simulates SAP RFC function calls with realistic responses.

    Drop-in replacement for pyrfc.Connection — implements the same
    `call(function_name, **params)` interface.

    All instances share the same user data so pooled connections
    see each other's mutations (mirrors real SAP behaviour).
    """

    _shared_users: dict[str, dict[str, Any]] | None = None

    @classmethod
    def _reset_shared_state(cls) -> None:
        """Reset shared state — useful between test runs."""
        cls._shared_users = copy.deepcopy(_MOCK_USERS)

    def __init__(self, **connection_params: Any) -> None:
        self._params = connection_params
        self._connected = True
        # All mock instances share the same mutable dict
        if SAPMockClient._shared_users is None:
            SAPMockClient._shared_users = copy.deepcopy(_MOCK_USERS)
        self._users = SAPMockClient._shared_users
        logger.info(f"Mock SAP connection established (host={connection_params.get('ashost', 'mock')})")

    def call(self, function_name: str, **params: Any) -> dict[str, Any]:
        """Route a BAPI call to the appropriate mock handler."""
        if not self._connected:
            raise ConnectionError("Mock SAP connection is closed")

        handler = {
            "BAPI_USER_GETLIST": self._bapi_user_getlist,
            "BAPI_USER_GET_DETAIL": self._bapi_user_get_detail,
            "BAPI_USER_CREATE1": self._bapi_user_create,
            "BAPI_USER_CHANGE": self._bapi_user_change,
            "BAPI_USER_LOCK": self._bapi_user_lock,
            "BAPI_USER_UNLOCK": self._bapi_user_unlock,
            "BAPI_USER_ACTGROUPS_ASSIGN": self._bapi_user_actgroups_assign,
            "BAPI_TRANSACTION_COMMIT": self._bapi_commit,
            "BAPI_TRANSACTION_ROLLBACK": self._bapi_rollback,
        }.get(function_name)

        if handler is None:
            raise ValueError(f"Mock does not support function: {function_name}")

        logger.debug(f"Mock BAPI call: {function_name}({params})")
        return handler(**params)

    def close(self) -> None:
        self._connected = False
        logger.info("Mock SAP connection closed")

    def alive(self) -> bool:
        return self._connected

    # ------------------------------------------------------------------
    # BAPI Implementations
    # ------------------------------------------------------------------

    def _bapi_user_getlist(self, **params: Any) -> dict:
        max_rows = params.get("MAX_ROWS", 0)
        selection_range = params.get("SELECTION_RANGE", [])

        users = list(self._users.keys())

        # Apply selection filter if provided
        if selection_range:
            pattern = selection_range[0].get("LOW", "") if selection_range else ""
            if pattern:
                users = [u for u in users if pattern.upper() in u.upper()]

        if max_rows and max_rows > 0:
            users = users[:max_rows]

        userlist = [{"USERNAME": u, "TRDAT": "20240101", "LTIME": "120000"} for u in users]

        return {
            "USERLIST": userlist,
            "RETURN": [_success_return(f"Found {len(userlist)} user(s)")],
        }

    def _bapi_user_get_detail(self, **params: Any) -> dict:
        username = params.get("USERNAME", "")

        if username not in self._users:
            return {"RETURN": [_error_return(f"User {username} does not exist")]}

        user_data = self._users[username]
        return {
            "ADDRESS": user_data["ADDRESS"],
            "LOGONDATA": user_data["LOGONDATA"],
            "ISLOCKED": user_data["ISLOCKED"],
            "ACTIVITYGROUPS": user_data["ACTIVITYGROUPS"],
            "UCLASS": user_data["UCLASS"],
            "RETURN": [_success_return()],
        }

    def _bapi_user_create(self, **params: Any) -> dict:
        username = params.get("USERNAME", "")
        if not username:
            return {"RETURN": [_error_return("USERNAME is required")]}

        if username in self._users:
            return {"RETURN": [_error_return(f"User {username} already exists")]}

        address = params.get("ADDRESS", {})
        logon = params.get("LOGONDATA", {})

        self._users[username] = {
            "ADDRESS": address,
            "LOGONDATA": logon,
            "ISLOCKED": {"WRNG_LOGON": "", "LOCAL_LOCK": "", "GLOB_LOCK": "", "NO_USER_PW": ""},
            "ACTIVITYGROUPS": [],
            "UCLASS": {"UFLAG": "0"},
        }
        return {"RETURN": [_success_return(f"User {username} created successfully")]}

    def _bapi_user_change(self, **params: Any) -> dict:
        username = params.get("USERNAME", "")
        if username not in self._users:
            return {"RETURN": [_error_return(f"User {username} does not exist")]}

        address = params.get("ADDRESS", {})
        addressx = params.get("ADDRESSX", {})

        # Apply changes for fields flagged in ADDRESSX
        current = self._users[username]["ADDRESS"]
        for field_name, flag in addressx.items():
            if flag == "X" and field_name in address:
                current[field_name] = address[field_name]

        return {"RETURN": [_success_return(f"User {username} updated successfully")]}

    def _bapi_user_lock(self, **params: Any) -> dict:
        username = params.get("USERNAME", "")
        if username not in self._users:
            return {"RETURN": [_error_return(f"User {username} does not exist")]}

        self._users[username]["ISLOCKED"]["LOCAL_LOCK"] = "X"
        self._users[username]["UCLASS"]["UFLAG"] = "32"
        return {"RETURN": [_success_return(f"User {username} locked")]}

    def _bapi_user_unlock(self, **params: Any) -> dict:
        username = params.get("USERNAME", "")
        if username not in self._users:
            return {"RETURN": [_error_return(f"User {username} does not exist")]}

        self._users[username]["ISLOCKED"] = {
            "WRNG_LOGON": "", "LOCAL_LOCK": "", "GLOB_LOCK": "", "NO_USER_PW": ""
        }
        self._users[username]["UCLASS"]["UFLAG"] = "0"
        return {"RETURN": [_success_return(f"User {username} unlocked")]}

    def _bapi_user_actgroups_assign(self, **params: Any) -> dict:
        username = params.get("USERNAME", "")
        if username not in self._users:
            return {"RETURN": [_error_return(f"User {username} does not exist")]}

        new_roles = params.get("ACTIVITYGROUPS", [])
        if not new_roles:
            return {"RETURN": [_error_return("No roles provided")]}

        self._users[username]["ACTIVITYGROUPS"] = new_roles
        role_names = [r["AGR_NAME"] for r in new_roles]
        return {"RETURN": [_success_return(f"Roles assigned to {username}: {', '.join(role_names)}")]}

    def _bapi_commit(self, **params: Any) -> dict:
        return {"RETURN": [_success_return("Transaction committed")]}

    def _bapi_rollback(self, **params: Any) -> dict:
        return {"RETURN": [_success_return("Transaction rolled back")]}
