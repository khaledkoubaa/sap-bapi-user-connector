"""Integration tests for the main SAPConnector orchestrator."""

import pytest

from src.connector import SAPConnector
from src.utils.logger import ConnectorLogger

ConnectorLogger.setup(level="WARNING", log_format="text")


@pytest.fixture
def connector() -> SAPConnector:
    from mock.sap_mock import SAPMockClient
    SAPMockClient._reset_shared_state()
    conn = SAPConnector(config_path="config/config.yaml", use_mock=True)
    yield conn
    conn.close()


class TestConnectorUserOps:
    def test_list_users(self, connector: SAPConnector) -> None:
        users = connector.list_users()
        assert isinstance(users, list)
        assert len(users) >= 4
        assert "JDOE001" in users

    def test_list_users_cached(self, connector: SAPConnector) -> None:
        """Second call should hit cache."""
        first = connector.list_users()
        second = connector.list_users()
        assert first == second

    def test_get_user(self, connector: SAPConnector) -> None:
        user = connector.get_user("JDOE001")
        assert user is not None
        assert user.username == "JDOE001"
        assert user.first_name == "John"
        assert user.last_name == "Doe"
        assert user.email == "john.doe@example.com"

    def test_get_user_not_found(self, connector: SAPConnector) -> None:
        user = connector.get_user("ZZZZNOTEXIST")
        assert user is None

    def test_get_user_external(self, connector: SAPConnector) -> None:
        ext = connector.get_user_external("JDOE001")
        assert ext is not None
        assert ext["account_id"] == "JDOE001"
        assert ext["first_name"] == "John"
        assert ext["last_name"] == "Doe"
        assert ext["email"] == "john.doe@example.com"
        assert "roles" in ext

    def test_create_user(self, connector: SAPConnector) -> None:
        result = connector.create_user(
            username="TESTCR01",
            first_name="Test",
            last_name="Created",
            email="test.created@example.com",
            department="QA",
        )
        assert result.success

        user = connector.get_user("TESTCR01")
        assert user is not None
        assert user.first_name == "Test"

    def test_update_user_with_external_fields(self, connector: SAPConnector) -> None:
        result = connector.update_user("JDOE001", {
            "email": "john.updated@example.com",
            "first_name": "Jonathan",
        })
        assert result.success

    def test_lock_unlock(self, connector: SAPConnector) -> None:
        result = connector.lock_user("CWILSON04")
        assert result.success

        user = connector.get_user("CWILSON04", use_cache=False)
        assert user.is_locked

        result = connector.unlock_user("CWILSON04")
        assert result.success

        user = connector.get_user("CWILSON04", use_cache=False)
        assert not user.is_locked


class TestConnectorRoleOps:
    def test_get_user_roles(self, connector: SAPConnector) -> None:
        roles = connector.get_user_roles("JDOE001")
        assert isinstance(roles, list)
        assert len(roles) >= 1
        role_names = [r["role_name"] for r in roles]
        assert "Z_FINANCE_APPROVER" in role_names

    def test_assign_roles(self, connector: SAPConnector) -> None:
        result = connector.assign_roles("CWILSON04", ["Z_NEW_ROLE_TEST"])
        assert result.success

        roles = connector.get_user_roles("CWILSON04", active_only=False)
        role_names = [r["role_name"] for r in roles]
        assert "Z_NEW_ROLE_TEST" in role_names
        # Existing roles should still be present (merge mode)
        assert "Z_PURCHASE_APPROVER" in role_names

    def test_revoke_roles(self, connector: SAPConnector) -> None:
        result = connector.revoke_roles("JDOE001", ["Z_PURCHASE_VIEW"])
        assert result.success

    def test_reconcile_roles(self, connector: SAPConnector) -> None:
        comparison = connector.reconcile_roles(
            "JDOE001",
            expected_roles=["Z_FINANCE_APPROVER", "Z_MISSING_ROLE"],
        )
        assert "Z_FINANCE_APPROVER" in comparison["matched"]
        assert "Z_MISSING_ROLE" in comparison["missing"]


class TestConnectorBulkOps:
    def test_pull_all_users(self, connector: SAPConnector) -> None:
        all_users = connector.pull_all_users()
        assert isinstance(all_users, list)
        assert len(all_users) >= 4
        # Each should be in external format
        first = all_users[0]
        assert "account_id" in first
        assert "first_name" in first

    def test_pull_all_users_with_limit(self, connector: SAPConnector) -> None:
        limited = connector.pull_all_users(max_rows=2)
        assert len(limited) <= 2
