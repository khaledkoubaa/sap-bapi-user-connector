"""Unit tests for User BAPI operations."""

import pytest

from src.bapi.client import SAPClient
from src.bapi.user import UserBAPI
from src.models.user import UserLockStatus
from src.utils.logger import ConnectorLogger

# Setup logging for tests
ConnectorLogger.setup(level="WARNING", log_format="text")


@pytest.fixture
def user_bapi() -> UserBAPI:
    client = SAPClient(
        connection_params={"ashost": "mock", "sysnr": "00", "client": "100", "user": "TEST", "passwd": "test"},
        pool_size=1,
        use_mock=True,
    )
    client.initialize()
    return UserBAPI(client)


class TestListUsers:
    def test_list_all_users(self, user_bapi: UserBAPI) -> None:
        result = user_bapi.list_users()
        assert result.success
        assert isinstance(result.data, list)
        assert len(result.data) >= 4
        assert "JDOE001" in result.data

    def test_list_users_with_max(self, user_bapi: UserBAPI) -> None:
        result = user_bapi.list_users(max_rows=2)
        assert result.success
        assert len(result.data) <= 2

    def test_list_users_with_pattern(self, user_bapi: UserBAPI) -> None:
        result = user_bapi.list_users(username_pattern="JDOE")
        assert result.success
        assert all("JDOE" in u for u in result.data)


class TestGetDetail:
    def test_get_existing_user(self, user_bapi: UserBAPI) -> None:
        result = user_bapi.get_detail("JDOE001")
        assert result.success
        user = result.data
        assert user.username == "JDOE001"
        assert user.first_name == "John"
        assert user.last_name == "Doe"
        assert user.email == "john.doe@example.com"
        assert user.department == "Finance"

    def test_get_user_roles(self, user_bapi: UserBAPI) -> None:
        result = user_bapi.get_detail("JDOE001")
        user = result.data
        assert len(user.roles) == 3
        role_names = user.role_names
        assert "Z_FINANCE_APPROVER" in role_names
        assert "Z_PURCHASE_VIEW" in role_names

    def test_get_locked_user(self, user_bapi: UserBAPI) -> None:
        result = user_bapi.get_detail("BJONES03")
        user = result.data
        assert user.is_locked
        assert user.lock_status == UserLockStatus.LOCKED_BY_ADMIN

    def test_get_nonexistent_user(self, user_bapi: UserBAPI) -> None:
        with pytest.raises(Exception):
            user_bapi.get_detail("NONEXIST")

    def test_user_full_name(self, user_bapi: UserBAPI) -> None:
        result = user_bapi.get_detail("ASMITH02")
        assert result.data.full_name == "Alice Smith"

    def test_user_to_dict(self, user_bapi: UserBAPI) -> None:
        result = user_bapi.get_detail("JDOE001")
        d = result.data.to_dict()
        assert d["username"] == "JDOE001"
        assert d["full_name"] == "John Doe"
        assert isinstance(d["roles"], list)
        assert d["is_locked"] is False


class TestCreateUser:
    def test_create_new_user(self, user_bapi: UserBAPI) -> None:
        result = user_bapi.create_user(
            username="NEWUSER01",
            first_name="New",
            last_name="User",
            email="new.user@example.com",
            department="Marketing",
        )
        assert result.success

        # Verify the user was created
        verify = user_bapi.get_detail("NEWUSER01")
        assert verify.success
        assert verify.data.first_name == "New"

    def test_create_duplicate_user(self, user_bapi: UserBAPI) -> None:
        with pytest.raises(Exception):
            user_bapi.create_user(
                username="JDOE001",
                first_name="Duplicate",
                last_name="User",
            )


class TestChangeUser:
    def test_change_email(self, user_bapi: UserBAPI) -> None:
        result = user_bapi.change_user(
            username="JDOE001",
            changes={"E_MAIL": "john.doe.new@example.com"},
        )
        assert result.success

    def test_change_multiple_fields(self, user_bapi: UserBAPI) -> None:
        result = user_bapi.change_user(
            username="ASMITH02",
            changes={
                "DEPARTMENT": "Engineering",
                "FUNCTION": "Lead Engineer",
            },
        )
        assert result.success


class TestLockUnlock:
    def test_lock_user(self, user_bapi: UserBAPI) -> None:
        result = user_bapi.lock_user("JDOE001")
        assert result.success

        verify = user_bapi.get_detail("JDOE001")
        assert verify.data.is_locked

    def test_unlock_user(self, user_bapi: UserBAPI) -> None:
        result = user_bapi.unlock_user("BJONES03")
        assert result.success

        verify = user_bapi.get_detail("BJONES03")
        assert not verify.data.is_locked


class TestBulkFetch:
    def test_bulk_get(self, user_bapi: UserBAPI) -> None:
        users = user_bapi.get_users_bulk(["JDOE001", "ASMITH02", "NONEXIST"])
        assert len(users) == 2
        names = [u.username for u in users]
        assert "JDOE001" in names
        assert "ASMITH02" in names
