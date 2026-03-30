"""SAP RFC connection manager with pooling and auto-reconnect.

Wraps either pyrfc.Connection (production) or SAPMockClient (dev/test),
providing a unified interface for BAPI calls.
"""

from __future__ import annotations

import threading
from contextlib import contextmanager
from queue import Empty, Queue
from typing import Any, Generator

from src.utils.logger import ConnectorLogger

logger = ConnectorLogger.get_logger("rfc_client")


class SAPConnectionError(Exception):
    """Raised when SAP RFC connection fails."""


class SAPBAPIError(Exception):
    """Raised when a BAPI call returns an error."""

    def __init__(self, message: str, return_data: list[dict] | None = None):
        super().__init__(message)
        self.return_data = return_data or []


class SAPClient:
    """Manages a pool of SAP RFC connections.

    Supports both real pyrfc connections and the mock client.
    Thread-safe connection checkout/return via a queue.
    """

    def __init__(
        self,
        connection_params: dict[str, str],
        pool_size: int = 5,
        use_mock: bool = False,
        timeout: int = 30,
    ) -> None:
        self._params = connection_params
        self._pool_size = pool_size
        self._use_mock = use_mock
        self._timeout = timeout
        self._pool: Queue = Queue(maxsize=pool_size)
        self._lock = threading.Lock()
        self._initialized = False

    def initialize(self) -> None:
        """Pre-fill the connection pool."""
        if self._initialized:
            return
        with self._lock:
            if self._initialized:
                return
            for i in range(self._pool_size):
                conn = self._create_connection()
                self._pool.put(conn)
                logger.debug(f"Pool connection {i + 1}/{self._pool_size} created")
            self._initialized = True
            logger.info(
                f"SAP connection pool initialized (size={self._pool_size}, mock={self._use_mock})"
            )

    def _create_connection(self) -> Any:
        """Create a single RFC connection (real or mock)."""
        try:
            if self._use_mock:
                from mock.sap_mock import SAPMockClient
                return SAPMockClient(**self._params)
            else:
                try:
                    import pyrfc
                except ImportError:
                    raise ImportError(
                        "pyrfc is not installed. Install it with: pip install pyrfc\n"
                        "Also ensure SAP NetWeaver RFC SDK is installed on this machine.\n"
                        "For development/testing, use use_mock=True."
                    )
                return pyrfc.Connection(**self._params)
        except Exception as e:
            raise SAPConnectionError(f"Failed to create SAP connection: {e}") from e

    @contextmanager
    def connection(self) -> Generator[Any, None, None]:
        """Check out a connection from the pool, auto-return on exit.

        Usage:
            with client.connection() as conn:
                result = conn.call("BAPI_USER_GETLIST")
        """
        if not self._initialized:
            self.initialize()

        conn = None
        try:
            conn = self._pool.get(timeout=self._timeout)

            # Verify connection is alive; reconnect if not
            if hasattr(conn, "alive") and not conn.alive():
                logger.warning("Stale connection detected, reconnecting...")
                try:
                    conn.close()
                except Exception:
                    pass
                conn = self._create_connection()

            yield conn

        except Empty:
            raise SAPConnectionError(
                f"No available connections in pool (timeout={self._timeout}s)"
            )
        finally:
            if conn is not None:
                self._pool.put(conn)

    def call_bapi(self, function_name: str, **params: Any) -> dict[str, Any]:
        """Execute a BAPI function call using a pooled connection.

        Args:
            function_name: SAP BAPI function module name
            **params: BAPI input parameters

        Returns:
            Raw BAPI response dict

        Raises:
            SAPBAPIError: If the BAPI returns an error in RETURN
        """
        correlation_id = ConnectorLogger.new_correlation_id()
        logger.info(
            f"[{correlation_id}] Calling {function_name}",
            extra={"extra_data": {"params_keys": list(params.keys())}},
        )

        with self.connection() as conn:
            try:
                result = conn.call(function_name, **params)
            except Exception as e:
                logger.error(f"[{correlation_id}] RFC call failed: {e}")
                raise SAPBAPIError(f"RFC call {function_name} failed: {e}") from e

        # Check RETURN for errors
        return_data = result.get("RETURN", [])
        if isinstance(return_data, dict):
            return_data = [return_data]

        errors = [r for r in return_data if r.get("TYPE") in ("E", "A")]
        if errors:
            error_msgs = "; ".join(r.get("MESSAGE", "Unknown error") for r in errors)
            logger.error(f"[{correlation_id}] BAPI error: {error_msgs}")
            raise SAPBAPIError(error_msgs, return_data=errors)

        logger.info(f"[{correlation_id}] {function_name} completed successfully")
        return result

    def commit(self) -> None:
        """Commit the current BAPI transaction."""
        self.call_bapi("BAPI_TRANSACTION_COMMIT", WAIT="X")

    def rollback(self) -> None:
        """Rollback the current BAPI transaction."""
        self.call_bapi("BAPI_TRANSACTION_ROLLBACK")

    def close_all(self) -> None:
        """Close all connections in the pool."""
        closed = 0
        while not self._pool.empty():
            try:
                conn = self._pool.get_nowait()
                conn.close()
                closed += 1
            except Exception:
                pass
        self._initialized = False
        logger.info(f"Closed {closed} pooled connections")
