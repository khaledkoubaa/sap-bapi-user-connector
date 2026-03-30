"""User-focused BAPI operations: list, get detail, create, modify, lock/unlock."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from src.bapi.client import SAPClient
from src.models.user import BAPIResult, SAPRole, SAPUser, UserLockStatus
from src.utils.logger import ConnectorLogger

logger = ConnectorLogger.get_logger("bapi.user")


def _parse_sap_date(date_str: str) -> date | None:
    """Parse SAP date string (YYYYMMDD) to Python date."""
    if not date_str or date_str.strip() == "" or date_str == "00000000":
        return None
    try:
        return datetime.strptime(date_str, "%Y%m%d").date()
    except ValueError:
        logger.warning(f"Could not parse SAP date: {date_str}")
        return None


def _parse_lock_flag(uflag: str) -> UserLockStatus:
    """Convert SAP UFLAG to UserLockStatus enum."""
    try:
        return UserLockStatus(int(uflag))
    except (ValueError, KeyError):
        return UserLockStatus.UNLOCKED


def _build_user_from_detail(username: str, response: dict) -> SAPUser:
    """Construct a SAPUser from BAPI_USER_GET_DETAIL response."""
    address = response.get("ADDRESS", {})
    logon = response.get("LOGONDATA", {})
    uclass = response.get("UCLASS", {})
    raw_roles = response.get("ACTIVITYGROUPS", [])

    roles = [
        SAPRole(
            role_name=r.get("AGR_NAME", ""),
            from_date=_parse_sap_date(r.get("FROM_DAT", "")),
            to_date=_parse_sap_date(r.get("TO_DAT", "")),
            org_flag=r.get("ORG_FLAG", ""),
        )
        for r in raw_roles
    ]

    return SAPUser(
        username=username,
        first_name=address.get("FIRSTNAME", ""),
        last_name=address.get("LASTNAME", ""),
        email=address.get("E_MAIL", ""),
        department=address.get("DEPARTMENT", ""),
        job_title=address.get("FUNCTION", ""),
        phone=address.get("TEL_NUMBER", ""),
        user_type=logon.get("USTYP", ""),
        lock_status=_parse_lock_flag(uclass.get("UFLAG", "0")),
        valid_from=_parse_sap_date(logon.get("GLTGV", "")),
        valid_to=_parse_sap_date(logon.get("GLTGB", "")),
        roles=roles,
        raw_data=response,
    )


class UserBAPI:
    """High-level interface for SAP user BAPI operations."""

    def __init__(self, client: SAPClient) -> None:
        self._client = client

    def list_users(
        self,
        max_rows: int = 0,
        username_pattern: str = "",
    ) -> BAPIResult:
        """List SAP users, optionally filtered by username pattern.

        Args:
            max_rows: Maximum number of users to return (0 = all)
            username_pattern: Filter pattern (e.g. "J*" for names starting with J)

        Returns:
            BAPIResult with data = list of usernames
        """
        params: dict[str, Any] = {"MAX_ROWS": max_rows}

        if username_pattern:
            params["SELECTION_RANGE"] = [
                {"PARAMETER": "USERNAME", "SIGN": "I", "OPTION": "CP", "LOW": username_pattern}
            ]

        response = self._client.call_bapi("BAPI_USER_GETLIST", **params)

        usernames = [entry["USERNAME"] for entry in response.get("USERLIST", [])]
        logger.info(f"Listed {len(usernames)} users")

        return BAPIResult.from_bapi_response(response, data=usernames)

    def get_detail(self, username: str) -> BAPIResult:
        """Get full user details including roles.

        Args:
            username: SAP username (BNAME)

        Returns:
            BAPIResult with data = SAPUser object
        """
        response = self._client.call_bapi("BAPI_USER_GET_DETAIL", USERNAME=username)
        user = _build_user_from_detail(username, response)
        logger.info(
            f"Retrieved user {username}: {user.full_name}, "
            f"{len(user.roles)} roles, locked={user.is_locked}"
        )
        return BAPIResult.from_bapi_response(response, data=user)

    def create_user(
        self,
        username: str,
        first_name: str,
        last_name: str,
        email: str = "",
        department: str = "",
        job_title: str = "",
        password: str = "",
        user_type: str = "A",
        commit: bool = True,
    ) -> BAPIResult:
        """Create a new SAP user.

        Args:
            username: SAP username (max 12 chars, uppercase)
            first_name: User's first name
            last_name: User's last name
            email: Email address
            department: Department name
            job_title: Job title / function
            password: Initial password
            user_type: A=Dialog, B=System, C=Communication, etc.
            commit: Whether to auto-commit the transaction

        Returns:
            BAPIResult indicating success/failure
        """
        username = username.upper()

        address = {
            "FIRSTNAME": first_name,
            "LASTNAME": last_name,
            "E_MAIL": email,
            "DEPARTMENT": department,
            "FUNCTION": job_title,
        }

        logon = {
            "GLTGV": date.today().strftime("%Y%m%d"),
            "GLTGB": "99991231",
            "USTYP": user_type,
        }

        params: dict[str, Any] = {
            "USERNAME": username,
            "ADDRESS": address,
            "LOGONDATA": logon,
        }

        if password:
            params["PASSWORD"] = {"BAPIPWD": password}

        response = self._client.call_bapi("BAPI_USER_CREATE1", **params)

        if commit:
            self._client.commit()

        logger.info(f"Created user {username} ({first_name} {last_name})")
        return BAPIResult.from_bapi_response(response)

    def change_user(
        self,
        username: str,
        changes: dict[str, str],
        commit: bool = True,
    ) -> BAPIResult:
        """Modify user attributes.

        Args:
            username: SAP username
            changes: Dict of ADDRESS fields to change, e.g. {"E_MAIL": "new@example.com"}
            commit: Whether to auto-commit

        Returns:
            BAPIResult indicating success/failure
        """
        address = {}
        addressx = {}

        for field_name, value in changes.items():
            address[field_name] = value
            addressx[field_name] = "X"

        response = self._client.call_bapi(
            "BAPI_USER_CHANGE",
            USERNAME=username,
            ADDRESS=address,
            ADDRESSX=addressx,
        )

        if commit:
            self._client.commit()

        logger.info(f"Updated user {username}: fields={list(changes.keys())}")
        return BAPIResult.from_bapi_response(response)

    def lock_user(self, username: str, commit: bool = True) -> BAPIResult:
        """Lock (disable) a user account.

        Args:
            username: SAP username
            commit: Whether to auto-commit

        Returns:
            BAPIResult indicating success/failure
        """
        response = self._client.call_bapi("BAPI_USER_LOCK", USERNAME=username)
        if commit:
            self._client.commit()
        logger.info(f"Locked user {username}")
        return BAPIResult.from_bapi_response(response)

    def unlock_user(self, username: str, commit: bool = True) -> BAPIResult:
        """Unlock (enable) a user account.

        Args:
            username: SAP username
            commit: Whether to auto-commit

        Returns:
            BAPIResult indicating success/failure
        """
        response = self._client.call_bapi("BAPI_USER_UNLOCK", USERNAME=username)
        if commit:
            self._client.commit()
        logger.info(f"Unlocked user {username}")
        return BAPIResult.from_bapi_response(response)

    def get_users_bulk(self, usernames: list[str]) -> list[SAPUser]:
        """Fetch details for multiple users.

        Args:
            usernames: List of SAP usernames

        Returns:
            List of SAPUser objects (skips users that fail)
        """
        users = []
        for username in usernames:
            try:
                result = self.get_detail(username)
                if result.success and result.data:
                    users.append(result.data)
            except Exception as e:
                logger.warning(f"Failed to fetch user {username}: {e}")
        logger.info(f"Bulk fetched {len(users)}/{len(usernames)} users")
        return users
