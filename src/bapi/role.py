"""Role-focused BAPI operations: assign, revoke, and read role assignments."""

from __future__ import annotations

from datetime import date
from typing import Any

from src.bapi.client import SAPClient
from src.bapi.user import UserBAPI
from src.models.user import BAPIResult, SAPRole
from src.utils.logger import ConnectorLogger

logger = ConnectorLogger.get_logger("bapi.role")


class RoleBAPI:
    """High-level interface for SAP role/activity group operations."""

    def __init__(self, client: SAPClient, user_bapi: UserBAPI | None = None) -> None:
        self._client = client
        self._user_bapi = user_bapi or UserBAPI(client)

    def get_user_roles(
        self,
        username: str,
        active_only: bool = False,
        include_prefixes: list[str] | None = None,
        exclude_prefixes: list[str] | None = None,
    ) -> list[SAPRole]:
        """Get all roles assigned to a user, with optional filtering.

        Args:
            username: SAP username
            active_only: Only return currently active roles
            include_prefixes: Only include roles starting with these prefixes
            exclude_prefixes: Exclude roles starting with these prefixes

        Returns:
            Filtered list of SAPRole objects
        """
        result = self._user_bapi.get_detail(username)
        if not result.success or not result.data:
            logger.warning(f"Could not fetch roles for user {username}")
            return []

        roles = result.data.roles

        if active_only:
            roles = [r for r in roles if r.is_active()]

        if include_prefixes:
            roles = [
                r for r in roles
                if any(r.role_name.startswith(p) for p in include_prefixes)
            ]

        if exclude_prefixes:
            roles = [
                r for r in roles
                if not any(r.role_name.startswith(p) for p in exclude_prefixes)
            ]

        logger.info(f"User {username}: {len(roles)} roles after filtering")
        return roles

    def assign_roles(
        self,
        username: str,
        role_names: list[str],
        valid_from: date | None = None,
        valid_to: date | None = None,
        replace_existing: bool = False,
        commit: bool = True,
    ) -> BAPIResult:
        """Assign one or more roles to a user.

        Args:
            username: SAP username
            role_names: List of role/activity group names to assign
            valid_from: Start date for the assignment (default: today)
            valid_to: End date for the assignment (default: 9999-12-31)
            replace_existing: If True, replaces all roles; if False, merges with existing
            commit: Whether to auto-commit

        Returns:
            BAPIResult indicating success/failure
        """
        from_dat = (valid_from or date.today()).strftime("%Y%m%d")
        to_dat = (valid_to or date(9999, 12, 31)).strftime("%Y%m%d")

        # Build the new role entries
        new_entries = [
            {"AGR_NAME": name.upper(), "FROM_DAT": from_dat, "TO_DAT": to_dat}
            for name in role_names
        ]

        if not replace_existing:
            # Merge: get existing roles and add new ones
            existing_roles = self.get_user_roles(username)
            existing_entries = [
                {
                    "AGR_NAME": r.role_name,
                    "FROM_DAT": r.from_date.strftime("%Y%m%d") if r.from_date else from_dat,
                    "TO_DAT": r.to_date.strftime("%Y%m%d") if r.to_date else to_dat,
                }
                for r in existing_roles
            ]

            # Deduplicate: new roles override existing ones with the same name
            existing_names = {e["AGR_NAME"] for e in new_entries}
            merged = [e for e in existing_entries if e["AGR_NAME"] not in existing_names]
            merged.extend(new_entries)
            new_entries = merged

        response = self._client.call_bapi(
            "BAPI_USER_ACTGROUPS_ASSIGN",
            USERNAME=username,
            ACTIVITYGROUPS=new_entries,
        )

        if commit:
            self._client.commit()

        logger.info(
            f"Assigned {len(role_names)} role(s) to {username}: {role_names} "
            f"(replace={replace_existing})"
        )
        return BAPIResult.from_bapi_response(response)

    def revoke_roles(
        self,
        username: str,
        role_names: list[str],
        commit: bool = True,
    ) -> BAPIResult:
        """Remove specific roles from a user.

        Works by fetching all current roles, removing the specified ones,
        then re-assigning the remaining roles.

        Args:
            username: SAP username
            role_names: List of role names to remove
            commit: Whether to auto-commit

        Returns:
            BAPIResult indicating success/failure
        """
        revoke_set = {name.upper() for name in role_names}

        existing_roles = self.get_user_roles(username)
        remaining = [r for r in existing_roles if r.role_name.upper() not in revoke_set]

        if len(remaining) == len(existing_roles):
            logger.warning(f"None of the specified roles found on user {username}")
            return BAPIResult(success=True, data="No roles matched for revocation")

        remaining_entries = [
            {
                "AGR_NAME": r.role_name,
                "FROM_DAT": r.from_date.strftime("%Y%m%d") if r.from_date else "20200101",
                "TO_DAT": r.to_date.strftime("%Y%m%d") if r.to_date else "99991231",
            }
            for r in remaining
        ]

        response = self._client.call_bapi(
            "BAPI_USER_ACTGROUPS_ASSIGN",
            USERNAME=username,
            ACTIVITYGROUPS=remaining_entries if remaining_entries else [],
        )

        if commit:
            self._client.commit()

        revoked_count = len(existing_roles) - len(remaining)
        logger.info(f"Revoked {revoked_count} role(s) from {username}: {role_names}")
        return BAPIResult.from_bapi_response(response)

    def compare_roles(
        self,
        username: str,
        expected_roles: list[str],
    ) -> dict[str, list[str]]:
        """Compare a user's current roles against an expected set.

        Useful for access certification and reconciliation.

        Args:
            username: SAP username
            expected_roles: List of role names the user should have

        Returns:
            Dict with 'missing', 'extra', and 'matched' role lists
        """
        current_roles = self.get_user_roles(username, active_only=True)
        current_names = {r.role_name.upper() for r in current_roles}
        expected_set = {name.upper() for name in expected_roles}

        result = {
            "matched": sorted(current_names & expected_set),
            "missing": sorted(expected_set - current_names),
            "extra": sorted(current_names - expected_set),
        }

        logger.info(
            f"Role comparison for {username}: "
            f"{len(result['matched'])} matched, "
            f"{len(result['missing'])} missing, "
            f"{len(result['extra'])} extra"
        )
        return result
