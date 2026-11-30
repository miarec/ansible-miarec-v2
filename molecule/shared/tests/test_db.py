"""Database tier: PostgreSQL and PGBouncer.

The connection tests run the client on a MiaRec Web host. The applications
connect to the same port.
"""
import pytest
from conftest import (
    hosts_in, shares_host, has_remote_clients, is_listening, listening_on_all_interfaces,
    miarecweb_client, db_query, postgresql_service, PGBOUNCER_PORT, POSTGRESQL_PORT, REDIS_PORT,
)

testinfra_hosts = hosts_in('db')


def test_service(host):
    for service in [postgresql_service(host), "pgbouncer"]:
        s = host.service(service)
        assert s.is_enabled, f"Service {service} is not enabled"
        assert s.is_running, f"Service {service} is not running"


def test_listening(host):
    """PGBouncer is open to other hosts only when they need it. PostgreSQL stays on the loopback interface."""
    assert is_listening(host, "127.0.0.1", POSTGRESQL_PORT), "PostgreSQL does not listen on 127.0.0.1"
    assert not listening_on_all_interfaces(host, POSTGRESQL_PORT), \
        "PostgreSQL must not listen on all interfaces behind PGBouncer"
    if has_remote_clients(host):
        assert listening_on_all_interfaces(host, PGBOUNCER_PORT), "PGBouncer is not open to the other hosts"
    else:
        assert is_listening(host, "127.0.0.1", PGBOUNCER_PORT), f"Nothing listens on 127.0.0.1:{PGBOUNCER_PORT}"
        assert not listening_on_all_interfaces(host, PGBOUNCER_PORT), \
            "PGBouncer must not listen on all interfaces without remote clients"


def test_client_connects():
    """A MiaRec Web host logs in with the application credentials."""
    result = db_query(miarecweb_client(), "SELECT 1 AS one")
    assert result.rc == 0, f"Database connection failed: {result.stderr}"


def test_no_redis(host):
    """Redis runs on its own host in the decoupled scenario."""
    if shares_host(host, "redis"):
        pytest.skip("Redis runs on this host")
    assert not host.socket(f"tcp://127.0.0.1:{REDIS_PORT}").is_listening
    assert not listening_on_all_interfaces(host, REDIS_PORT)
    assert not host.exists("redis-server"), "Redis must not be installed on the database host"


def test_no_application(host):
    """The database host carries no application in the decoupled scenario."""
    if any(shares_host(host, group) for group in ["web", "celery", "recorder", "screen"]):
        pytest.skip("An application runs on this host")
    for comm in ["miarec", "miarec_screen", "celery", "miarec_livemon"]:
        assert host.run("ps -C %s", comm).rc != 0, f"{comm} must not run on the database host"
