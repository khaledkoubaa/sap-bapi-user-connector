"""End-to-end usage examples for the SAP BAPI User Connector.

Run: python -m examples.usage_example
"""

from __future__ import annotations

import json
import sys

# Ensure project root is on path
sys.path.insert(0, ".")

from src.connector import SAPConnector


def print_section(title: str) -> None:
    print(f"\n{'='*60}")
    print(f"  {title}")
    print(f"{'='*60}\n")


def demo_list_users(connector: SAPConnector) -> None:
    print_section("1. List All Users")
    users = connector.list_users()
    print(f"Found {len(users)} users:")
    for u in users:
        print(f"  - {u}")


def demo_get_user_detail(connector: SAPConnector) -> None:
    print_section("2. Get User Detail (SAP format)")
    user = connector.get_user("JDOE001")
    if user:
        print(f"Username:   {user.username}")
        print(f"Full Name:  {user.full_name}")
        print(f"Email:      {user.email}")
        print(f"Department: {user.department}")
        print(f"Job Title:  {user.job_title}")
        print(f"Locked:     {user.is_locked}")
        print(f"User Type:  {user.user_type}")
        print(f"Roles ({len(user.roles)}):")
        for role in user.roles:
            status = "ACTIVE" if role.is_active() else "EXPIRED"
            print(f"  - {role.role_name} [{status}] ({role.from_date} → {role.to_date})")


def demo_get_user_external(connector: SAPConnector) -> None:
    print_section("3. Get User Detail (External/IGA format)")
    ext = connector.get_user_external("ASMITH02")
    if ext:
        print(json.dumps(ext, indent=2, default=str))


def demo_create_user(connector: SAPConnector) -> None:
    print_section("4. Create a New User")
    result = connector.create_user(
        username="MNEWBIE01",
        first_name="Mike",
        last_name="Newbie",
        email="mike.newbie@example.com",
        department="Sales",
    )
    print(f"Success: {result.success}")
    if result.success:
        user = connector.get_user("MNEWBIE01")
        if user:
            print(f"Created: {user.full_name} ({user.email})")


def demo_update_user(connector: SAPConnector) -> None:
    print_section("5. Update User via External Fields")
    result = connector.update_user("JDOE001", {
        "email": "j.doe.updated@example.com",
        "phone": "+1-555-9999",
    })
    print(f"Update success: {result.success}")


def demo_role_operations(connector: SAPConnector) -> None:
    print_section("6. Role Operations")

    # Get current roles
    print("Current roles for CWILSON04:")
    roles = connector.get_user_roles("CWILSON04")
    for r in roles:
        print(f"  - {r['role_name']} (active={r['is_active']})")

    # Assign new roles
    print("\nAssigning Z_BUDGET_APPROVER...")
    result = connector.assign_roles("CWILSON04", ["Z_BUDGET_APPROVER"])
    print(f"Assign success: {result.success}")

    # Verify
    print("\nUpdated roles:")
    roles = connector.get_user_roles("CWILSON04", active_only=False)
    for r in roles:
        print(f"  - {r['role_name']}")

    # Revoke a role
    print("\nRevoking Z_VENDOR_MANAGEMENT...")
    result = connector.revoke_roles("CWILSON04", ["Z_VENDOR_MANAGEMENT"])
    print(f"Revoke success: {result.success}")


def demo_role_reconciliation(connector: SAPConnector) -> None:
    print_section("7. Role Reconciliation (Access Certification)")
    expected = ["Z_FINANCE_APPROVER", "Z_PURCHASE_VIEW", "Z_MISSING_ROLE"]
    comparison = connector.reconcile_roles("JDOE001", expected)
    print(f"Expected roles: {expected}")
    print(f"Matched:  {comparison['matched']}")
    print(f"Missing:  {comparison['missing']}")
    print(f"Extra:    {comparison['extra']}")


def demo_lock_unlock(connector: SAPConnector) -> None:
    print_section("8. Lock / Unlock User")

    # Lock
    result = connector.lock_user("CWILSON04")
    print(f"Lock result:   {result.success}")
    user = connector.get_user("CWILSON04", use_cache=False)
    print(f"Is locked:     {user.is_locked if user else 'N/A'}")

    # Unlock
    result = connector.unlock_user("CWILSON04")
    print(f"Unlock result: {result.success}")
    user = connector.get_user("CWILSON04", use_cache=False)
    print(f"Is locked:     {user.is_locked if user else 'N/A'}")


def demo_full_pull(connector: SAPConnector) -> None:
    print_section("9. Full User Pull (IGA Reconciliation)")
    all_users = connector.pull_all_users()
    print(f"Pulled {len(all_users)} users in external format.\n")
    print("Sample (first 2 users):")
    for u in all_users[:2]:
        print(json.dumps(u, indent=2, default=str))
        print()


def main() -> None:
    print("\n" + "=" * 60)
    print("  SAP BAPI User Connector — Demo")
    print("  Running in MOCK mode (no SAP connection required)")
    print("=" * 60)

    connector = SAPConnector(config_path="config/config.yaml", use_mock=True)

    try:
        demo_list_users(connector)
        demo_get_user_detail(connector)
        demo_get_user_external(connector)
        demo_create_user(connector)
        demo_update_user(connector)
        demo_role_operations(connector)
        demo_role_reconciliation(connector)
        demo_lock_unlock(connector)
        demo_full_pull(connector)

        print_section("Done!")
        print("All operations completed successfully.")
        print("Switch use_mock=False and provide real SAP credentials for production.\n")
    finally:
        connector.close()


if __name__ == "__main__":
    main()
