# SAP BAPI User Connector

A Python 3.10+ connector for SAP ECC user and role management via BAPI/RFC calls. Designed for identity governance (IGA) workflows — supports user provisioning, role assignment, and attribute synchronization with MySQL-backed caching.

## Architecture

```
┌──────────────┐     ┌──────────────────┐     ┌─────────────┐
│  IGA Platform │────▶│  SAP Connector   │────▶│  SAP ECC    │
│  / Scheduler  │     │  (This Project)  │     │  (RFC/BAPI) │
└──────────────┘     └────────┬─────────┘     └─────────────┘
                              │
                     ┌────────▼─────────┐
                     │   MySQL Cache    │
                     │  (Config/State)  │
                     └──────────────────┘
```

## Features

- **User Operations**: List, get details, create, lock/unlock SAP users via BAPI
- **Role Management**: Read, assign, and revoke SAP activity groups (roles)
- **Attribute Mapping**: Configurable SAP ↔ external attribute mapping with transformation rules
- **MySQL Caching**: Local cache for user/role data to reduce SAP round-trips
- **Connection Pooling**: Reusable RFC connections with automatic reconnection
- **Mock Layer**: Full BAPI mock for development/testing without SAP access
- **Structured Logging**: JSON-formatted logs with correlation IDs for traceability

## Supported BAPIs

| BAPI | Description |
|------|-------------|
| `BAPI_USER_GETLIST` | List all SAP users with optional filters |
| `BAPI_USER_GET_DETAIL` | Get full user profile and role assignments |
| `BAPI_USER_CREATE1` | Create a new SAP user account |
| `BAPI_USER_CHANGE` | Modify user attributes |
| `BAPI_USER_LOCK` | Lock (disable) a user account |
| `BAPI_USER_UNLOCK` | Unlock (enable) a user account |
| `BAPI_USER_ACTGROUPS_ASSIGN` | Assign activity groups (roles) to a user |
| `BAPI_TRANSACTION_COMMIT` | Commit BAPI transactions |
| `BAPI_TRANSACTION_ROLLBACK` | Rollback BAPI transactions |

## Project Structure

```
sap-bapi-user-connector/
├── config/
│   └── config.yaml              # Connection & mapping configuration
├── src/
│   ├── connector.py             # Main SAPConnector orchestrator
│   ├── bapi/
│   │   ├── client.py            # RFC connection manager
│   │   ├── user.py              # User BAPI operations
│   │   └── role.py              # Role BAPI operations
│   ├── models/
│   │   └── user.py              # User & Role dataclasses
│   ├── cache/
│   │   └── mysql_cache.py       # MySQL caching layer
│   ├── mappers/
│   │   └── attribute_mapper.py  # Attribute mapping engine
│   └── utils/
│       ├── logger.py            # Logging configuration
│       └── config_loader.py     # YAML config loader
├── mock/
│   └── sap_mock.py              # Mock BAPI responses for testing
├── tests/
│   ├── test_connector.py        # Integration tests
│   ├── test_user_bapi.py        # User BAPI unit tests
│   └── test_cache.py            # Cache layer tests
├── examples/
│   └── usage_example.py         # End-to-end usage examples
├── requirements.txt
├── setup.py
└── README.md
```

## Quick Start

### Prerequisites

- Python 3.10+
- MySQL 5.7+ (for caching)
- SAP NetWeaver RFC SDK (for production — not needed for mock mode)

### Installation

```bash
git clone https://github.com/yourusername/sap-bapi-user-connector.git
cd sap-bapi-user-connector
pip install -r requirements.txt
```

### Configuration

Copy and edit the config file:

```bash
cp config/config.yaml config/config.local.yaml
```

Edit `config.local.yaml` with your SAP and MySQL credentials.

### Run with Mock (Development)

```python
from src.connector import SAPConnector

connector = SAPConnector(config_path="config/config.yaml", use_mock=True)

# List all users
users = connector.list_users()

# Get user details with roles
user = connector.get_user("JDOE001")

# Assign a role
connector.assign_roles("JDOE001", ["Z_FINANCE_APPROVER", "Z_PURCHASE_VIEW"])
```

### Run with Real SAP

```python
connector = SAPConnector(config_path="config/config.local.yaml", use_mock=False)
users = connector.list_users(max_rows=100)
```

### Run Tests

```bash
python -m pytest tests/ -v
```

## Configuration Reference

See [`config/config.yaml`](config/config.yaml) for all available options including:

- SAP RFC connection parameters (host, sysnr, client, credentials)
- MySQL cache settings (TTL, connection pool)
- Attribute mapping rules (SAP field → external field + transformations)
- Logging verbosity and output format

## Use Cases

This connector is designed for:

- **IGA Platform Connectors** — plug into SailPoint, Saviynt, One Identity, etc.
- **User Provisioning Pipelines** — automate user creation and role assignment
- **Access Certification** — pull current user-role mappings for review
- **Compliance Auditing** — extract and cache SAP access data for reporting

## License

MIT
