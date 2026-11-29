"""PostgreSQL authentication on the database host.

A local OS account must not reach the database as the administrator without a
password, over TCP or over the Unix socket. The application user logs in with
its password only.
"""
import pytest
from conftest import hosts_in, is_listening, run_as, DB_NAME, DB_USER, DB_PASSWORD, PGBOUNCER_PORT, POSTGRESQL_PORT

testinfra_hosts = hosts_in('db')

ADMIN_USER = "postgres"

# (address, port, required): the TCP endpoints of PostgreSQL and PGBouncer on the
# database host. A required endpoint must listen. PostgreSQL listens on ::1 only
# when the container has IPv6 on the loopback interface.
ENDPOINTS = [("127.0.0.1", POSTGRESQL_PORT, True), ("::1", POSTGRESQL_PORT, False), ("127.0.0.1", PGBOUNCER_PORT, True)]

# The endpoints that the application user connects to
USER_PORTS = [POSTGRESQL_PORT, PGBOUNCER_PORT]


def has_ipv6_loopback(host):
    """Return True when the loopback interface has an IPv6 address."""
    inet6 = host.file("/proc/net/if_inet6")
    return inet6.exists and any(
        line.split()[-1] == "lo" for line in inet6.content_string.splitlines() if line.strip())


@pytest.mark.parametrize("os_user", ["root", "nobody"])
@pytest.mark.parametrize("address,port,required", ENDPOINTS)
def test_admin_tcp_login_needs_password(host, os_user, address, port, required):
    """The administrator cannot log in over TCP without a password."""
    if address == "::1" and not has_ipv6_loopback(host):
        pytest.skip("The loopback interface has no IPv6 address")
    if not is_listening(host, address, port):
        assert not required, f"Nothing listens on {address}:{port}"
        pytest.skip(f"Nothing listens on {address}:{port}")
    dsn = f"host={address} port={port} user={ADMIN_USER} dbname=postgres connect_timeout=5"
    # psql -w never prompts for a password. A missing PGPASSFILE keeps libpq from
    # reading a password file of the OS user, and libpq stays silent about it.
    result = run_as(host, os_user, f"PGPASSFILE=/nonexistent psql -w '{dsn}' -tAc 'SELECT current_user'")
    assert result.rc != 0, \
        f"{os_user} logged in as {ADMIN_USER} on {address}:{port} without a password: {result.stdout}"


def psql(host, port, password=None):
    """Log in as the application user on a local port and return the command result.

    psql -w never prompts for a password. Without a password, a missing
    PGPASSFILE keeps libpq from reading a password file of the OS user.
    """
    env = f"PGPASSWORD={password}" if password else "PGPASSFILE=/nonexistent"
    dsn = f"host=127.0.0.1 port={port} user={DB_USER} dbname={DB_NAME} connect_timeout=5"
    return host.run(f"{env} psql -w '{dsn}' -tAc 'SELECT current_user'")


@pytest.mark.parametrize("port", USER_PORTS)
def test_app_user_logs_in_with_password(host, port):
    result = psql(host, port, DB_PASSWORD)
    assert result.rc == 0, f"{DB_USER} cannot log in on port {port}: {result.stderr}"
    assert result.stdout.strip() == DB_USER


@pytest.mark.parametrize("password", [None, "wrong"], ids=["no-password", "wrong-password"])
@pytest.mark.parametrize("port", USER_PORTS)
def test_app_user_needs_password(host, port, password):
    """The application user cannot log in without its password.

    test_app_user_logs_in_with_password makes the same login with the password,
    so the password is the reason for the rejection.
    """
    result = psql(host, port, password)
    assert result.rc != 0, f"{DB_USER} logged in on port {port} without its password: {result.stdout}"


def test_admin_socket_login_needs_os_user(host):
    """Over the Unix socket, only the postgres OS user logs in as the administrator."""
    result = run_as(host, "nobody", f"psql -w -U {ADMIN_USER} -d postgres -tAc 'SELECT 1'")
    assert result.rc != 0, f"nobody logged in as {ADMIN_USER} over the Unix socket"

    result = run_as(host, "postgres", "psql -w -d postgres -tAc 'SELECT 1'")
    assert result.rc == 0, f"The postgres OS user cannot log in over the Unix socket: {result.stderr}"
