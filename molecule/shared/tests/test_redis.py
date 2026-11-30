"""Redis tier.

The connection test runs the client on a MiaRec Web host.
"""
import pytest
from conftest import (
    hosts_in, shares_host, has_remote_clients, is_listening, listening_on_all_interfaces,
    miarecweb_client, redis_ping, redis_service, PGBOUNCER_PORT, POSTGRESQL_PORT, REDIS_PORT,
)

testinfra_hosts = hosts_in('redis')


def test_service(host):
    service = redis_service(host)
    s = host.service(service)
    assert s.is_enabled, f"Service {service} is not enabled"
    assert s.is_running, f"Service {service} is not running"


def test_listening(host):
    """Redis is open to other hosts only when they need it."""
    if has_remote_clients(host):
        assert listening_on_all_interfaces(host, REDIS_PORT), "Redis is not open to the other hosts"
    else:
        assert is_listening(host, "127.0.0.1", REDIS_PORT), f"Nothing listens on 127.0.0.1:{REDIS_PORT}"
        assert not listening_on_all_interfaces(host, REDIS_PORT), \
            "Redis must not listen on all interfaces without remote clients"


def test_client_connects():
    """A MiaRec Web host sends PING."""
    result = redis_ping(miarecweb_client())
    assert result.rc == 0, f"Redis connection failed: {result.stderr}"
    assert result.stdout.strip() == "True"


def test_no_database(host):
    """PostgreSQL and PGBouncer run on the database host in the decoupled scenario."""
    if shares_host(host, "db"):
        pytest.skip("The database runs on this host")
    assert not host.socket(f"tcp://127.0.0.1:{POSTGRESQL_PORT}").is_listening
    assert not listening_on_all_interfaces(host, PGBOUNCER_PORT)


def test_no_application(host):
    """The Redis host carries no application in the decoupled scenario."""
    if any(shares_host(host, group) for group in ["web", "celery", "recorder", "screen"]):
        pytest.skip("An application runs on this host")
    for comm in ["miarec", "miarec_screen", "celery", "miarec_livemon"]:
        assert host.run("ps -C %s", comm).rc != 0, f"{comm} must not run on the Redis host"
