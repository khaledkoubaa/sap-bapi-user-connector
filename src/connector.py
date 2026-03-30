"""Main SAP Connector — high-level orchestrator tying together
RFC client, BAPI operations, caching, and attribute mapping.

This is the primary entry point for consuming applications and IGA platform SDKs.
"""

from __future__ import annotations

from typing import Any

from src.bapi.client import SAPClient
from src.bapi.role import RoleBAPI
from src.bapi.user import UserBAPI
from src.cache.mysql_cache import MySQLCache
from src.mappers.attribute_mapper import AttributeMapper
from src.models.user import BAPIResult, SAPUser
from src.utils.config_loader import ConnectorConfig
from src.utils.logger import ConnectorLogger

logger = ConnectorLogger.get_logger("connector")


class SAPConnector:
    """Unified interface for SAP user and role operations.

    Combines RFC connection management, BAPI calls, caching,
    and attribute mapping into a single, easy-to-use API.
    """

    def __init__(
        self,
        config_path: str = "config/config.yaml",
        use_mock: bool = False,
    ) -> None:
        # Load config
        self._config = ConnectorConfig(config_path)

        # Setup logging
        ConnectorLogger.setup(
            level=self._config.log_level,
            log_format=self._config.log_format,
            log_file=self._config.log_file,
        )

        # Initialize SAP RFC client
        self._client = SAPClient(
            connection_params=self._config.sap_connection_params,
            pool_size=self._config.sap_pool_size,
            use_mock=use_mock,
            timeout=self._config.sap_timeout,
        )
        self._client.initialize()

        # Initialize BAPI operation layers
        self._user_bapi = UserBAPI(self._client)
        self._role_bapi = RoleBAPI(self._client, self._user_bapi)

        # Initialize cache
        if self._config.cache_enabled and not use_mock:
            self._cache = MySQLCache(
                mysql_params=self._config.mysql_params,
                default_ttl=self._config.cache_ttl,
            )
        else:
            self._cache = MySQLCache(use_memory=True, default_ttl=self._config.cache_ttl)

        # Initialize attribute mapper
        self._mapper = AttributeMapper(
            user_field_config=self._config.user_field_mappings,
            role_field_config=self._config.role_field_mappings,
        )

        logger.info(f"SAPConnector initialized (mock={use_mock})")

    # ------------------------------------------------------------------
    # User Operations
    # ------------------------------------------------------------------

    def list_users(self, max_rows: int = 0, pattern: str = "") -> list[str]:
        """List SAP usernames.

        Args:
            max_rows: Max users to return (0 = all)
            pattern: Username filter pattern

        Returns:
            List of SAP usernames
        """
        cache_key = f"user_list:{pattern}:{max_rows}"
        cached = self._cache.get(cache_key)
        if cached is not None:
            logger.info(f"Returning cached user list ({len(cached)} users)")
            return cached

        result = self._user_bapi.list_users(max_rows=max_rows, username_pattern=pattern)
        if result.success:
            self._cache.set(
                cache_key,
                result.data,
                ttl=self._config.cache_user_list_ttl,
                entity_type="user_list",
            )
        return result.data or []

    def get_user(self, username: str, use_cache: bool = True) -> SAPUser | None:
        """Get full user details including roles.

        Args:
            username: SAP username
            use_cache: Whether to check cache first

        Returns:
            SAPUser object or None if not found
        """
        cache_key = f"user:{username}"

        if use_cache:
            cached = self._cache.get(cache_key)
            if cached is not None:
                logger.info(f"Returning cached user: {username}")
                return SAPUser.from_dict(cached) if isinstance(cached, dict) else cached

        try:
            result = self._user_bapi.get_detail(username)
        except Exception as e:
            logger.warning(f"Failed to get user {username}: {e}")
            return None

        if result.success and result.data:
            user: SAPUser = result.data
            self._cache.set(cache_key, user.to_dict(), entity_type="user")
            return user
        return None

    def get_user_external(self, username: str) -> dict[str, Any] | None:
        """Get user details mapped to external/canonical field names.

        This is the method IGA platforms typically call to pull user data.

        Args:
            username: SAP username

        Returns:
            Dict with external field names, or None
        """
        user = self.get_user(username)
        if user:
            return self._mapper.sap_user_to_external(user)
        return None

    def create_user(
        self,
        username: str,
        first_name: str,
        last_name: str,
        email: str = "",
        department: str = "",
        password: str = "",
    ) -> BAPIResult:
        """Create a new SAP user.

        Args:
            username: SAP username (max 12 chars)
            first_name: First name
            last_name: Last name
            email: Email address
            department: Department
            password: Initial password

        Returns:
            BAPIResult
        """
        result = self._user_bapi.create_user(
            username=username,
            first_name=first_name,
            last_name=last_name,
            email=email,
            department=department,
            password=password,
        )
        if result.success:
            self._cache.invalidate_entity("user_list")
        return result

    def update_user(self, username: str, external_data: dict[str, Any]) -> BAPIResult:
        """Update a SAP user from external/canonical field names.

        This is the method IGA platforms typically call to push user changes.

        Args:
            username: SAP username
            external_data: Dict with external field names and new values

        Returns:
            BAPIResult
        """
        sap_fields = self._mapper.external_to_sap_fields(external_data)
        if not sap_fields:
            return BAPIResult(success=True, data="No mappable fields to update")

        result = self._user_bapi.change_user(username, sap_fields)
        if result.success:
            self._cache.delete(f"user:{username}")
        return result

    def lock_user(self, username: str) -> BAPIResult:
        """Lock (disable) a SAP user account."""
        result = self._user_bapi.lock_user(username)
        if result.success:
            self._cache.delete(f"user:{username}")
        return result

    def unlock_user(self, username: str) -> BAPIResult:
        """Unlock (enable) a SAP user account."""
        result = self._user_bapi.unlock_user(username)
        if result.success:
            self._cache.delete(f"user:{username}")
        return result

    # ------------------------------------------------------------------
    # Role Operations
    # ------------------------------------------------------------------

    def get_user_roles(
        self,
        username: str,
        active_only: bool = True,
    ) -> list[dict[str, Any]]:
        """Get a user's role assignments.

        Args:
            username: SAP username
            active_only: Only return currently active roles

        Returns:
            List of role dicts
        """
        roles = self._role_bapi.get_user_roles(
            username,
            active_only=active_only,
            include_prefixes=self._config.role_include_prefixes or None,
            exclude_prefixes=self._config.role_exclude_prefixes or None,
        )
        return [r.to_dict() for r in roles]

    def assign_roles(self, username: str, role_names: list[str]) -> BAPIResult:
        """Assign roles to a user (merges with existing).

        Args:
            username: SAP username
            role_names: List of role names to assign

        Returns:
            BAPIResult
        """
        result = self._role_bapi.assign_roles(username, role_names, replace_existing=False)
        if result.success:
            self._cache.delete(f"user:{username}")
        return result

    def revoke_roles(self, username: str, role_names: list[str]) -> BAPIResult:
        """Remove specific roles from a user.

        Args:
            username: SAP username
            role_names: List of role names to revoke

        Returns:
            BAPIResult
        """
        result = self._role_bapi.revoke_roles(username, role_names)
        if result.success:
            self._cache.delete(f"user:{username}")
        return result

    def reconcile_roles(
        self,
        username: str,
        expected_roles: list[str],
    ) -> dict[str, list[str]]:
        """Compare actual vs expected roles for access certification.

        Args:
            username: SAP username
            expected_roles: Roles the user should have

        Returns:
            Dict with 'matched', 'missing', 'extra' role lists
        """
        return self._role_bapi.compare_roles(username, expected_roles)

    # ------------------------------------------------------------------
    # Bulk Operations
    # ------------------------------------------------------------------

    def pull_all_users(self, max_rows: int = 0) -> list[dict[str, Any]]:
        """Pull all users from SAP mapped to external format.

        This is the full reconciliation pull an IGA platform would trigger.

        Args:
            max_rows: Limit (0 = all)

        Returns:
            List of user dicts in external/canonical format
        """
        usernames = self.list_users(max_rows=max_rows)
        results = []

        for username in usernames:
            ext = self.get_user_external(username)
            if ext:
                results.append(ext)

        logger.info(f"Full pull completed: {len(results)} users")
        return results

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------

    def close(self) -> None:
        """Shut down connections and clean up resources."""
        self._client.close_all()
        logger.info("SAPConnector shut down")
