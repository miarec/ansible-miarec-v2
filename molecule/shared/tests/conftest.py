"""Shared helpers for the tests of every scenario.

The scenarios differ in where the components run:

    default    all components on one host
    decoupled  one host per tier

The tests treat the components as black boxes. They connect to the services,
call their APIs, and read the data that the services write, but they never read
a configuration file. Each test file covers one inventory group and runs on its
hosts.
"""
import json
import os
import time

import testinfra
import testinfra.utils.ansible_runner

runner = testinfra.utils.ansible_runner.AnsibleRunner(os.environ['MOLECULE_INVENTORY_FILE'])

MIARECWEB_VERSION = os.environ.get("MIARECWEB_VERSION")
MIAREC_VERSION = os.environ.get("MIAREC_VERSION")
MIAREC_SCREEN_VERSION = os.environ.get("MIAREC_SCREEN_VERSION")
POSTGRESQL_VERSION = os.environ.get("POSTGRESQL_VERSION")

DB_NAME = "miarecdb"
DB_USER = "miarec"
DB_PASSWORD = "password"
PGBOUNCER_PORT = 6432
POSTGRESQL_PORT = 5432
# The applications connect to PGBouncer (install_pgbouncer in group_vars/all.yml).
DB_PORT = PGBOUNCER_PORT
REDIS_PORT = 6379
RECORDER_REST_PORT = 6088
SCREEN_REST_PORT = 6089

# The REST API user of the recorder and the screen controller. The roles set its
# allowed addresses. The password is the default of the INI files that ship with
# the applications.
REST_USER = "webui"
REST_PASSWORD = "password"

# The groups whose hosts connect to the database and Redis
CLIENT_GROUPS = ["web", "celery", "celerybeat", "recorder", "screen"]

MIARECWEB_PYTHON = "/opt/miarecweb/current/pyenv/bin/python"


# ---------------------------------------------------------------------------
# Hosts and addresses
# ---------------------------------------------------------------------------

def hosts_in(group):
    """Return the inventory host names in a group."""
    return runner.get_hosts(group)


def host_named(name):
    """Return a testinfra host for an inventory host.

    Uses the Ansible backend, like the hosts that the tests run on, so that
    host.ansible() works. runner.get_host() returns a Docker backend instead.
    """
    return testinfra.get_host(f"ansible://{name}", ansible_inventory=os.environ['MOLECULE_INVENTORY_FILE'])


def host_of(group):
    """Return a testinfra host for the first host in a group."""
    return host_named(hosts_in(group)[0])


def name_of(host):
    """Return the inventory name of a testinfra host."""
    return host.backend.get_hostname()


def shares_host(host, group):
    """Return True when the host also belongs to a group."""
    return name_of(host) in hosts_in(group)


def has_remote_clients(host):
    """Return True when a host that connects to the database or Redis is another host."""
    return any(name != name_of(host) for group in CLIENT_GROUPS for name in hosts_in(group))


def resolve(host, name):
    """Resolve a container name to its IPv4 address from inside a container."""
    result = host.run("getent ahostsv4 %s", name)
    assert result.rc == 0, f"Cannot resolve {name}: {result.stderr}"
    return result.stdout.split()[0]


def address_of(host, group):
    """Return the address at which a host reaches the first host of a group.

    Components on the same host connect over the loopback interface, as in the
    single-host scenario.
    """
    peer = hosts_in(group)[0]
    if peer == name_of(host):
        return "127.0.0.1"
    return resolve(host, peer)


def hostname(host):
    """Return the kernel hostname. The RHEL images have no hostname command."""
    return host.file("/proc/sys/kernel/hostname").content_string.strip()


# ---------------------------------------------------------------------------
# Processes and sockets
# ---------------------------------------------------------------------------

def process_owners(host, comm):
    """Return the set of (user, group) pairs of the processes with a command name."""
    result = host.run("ps -C %s -o user:32=,group:32=", comm)
    assert result.rc == 0, f"No {comm} process is running"
    return {tuple(line.split()) for line in result.stdout.splitlines() if line.strip()}


def process_age(host, comm):
    """Return the age in seconds of the oldest process with a command name."""
    result = host.run("ps -C %s -o etimes=", comm)
    assert result.rc == 0, f"No {comm} process is running"
    return max(int(age) for age in result.stdout.split())


def is_listening(host, address, port):
    """Return True when a TCP port is bound to an address, or to the wildcard that covers it.

    testinfra does not count a wildcard socket (0.0.0.0 or ::) as listening on a
    specific address.
    """
    wildcard = "0.0.0.0" if "." in address else "::"
    sockets = host.socket.get_listening_sockets()
    return f"tcp://{address}:{port}" in sockets or f"tcp://{wildcard}:{port}" in sockets


def listening_on_all_interfaces(host, port):
    """Return True when a TCP port is bound to the wildcard address."""
    sockets = host.socket.get_listening_sockets()
    return f"tcp://0.0.0.0:{port}" in sockets or f"tcp://:::{port}" in sockets


def run_as(host, user, command):
    """Run a command as an OS user, from a directory that every user can read."""
    if user == "root":
        return host.run(f"cd /tmp && {command}")
    return host.run("cd /tmp && su -s /bin/sh %s -c %s", user, command)


def is_ubuntu(host):
    return host.system_info.distribution == "ubuntu"


def apache_service(host):
    return "apache2" if is_ubuntu(host) else "httpd"


def postgresql_service(host):
    return "postgresql" if is_ubuntu(host) else f"postgresql-{POSTGRESQL_VERSION}"


def redis_service(host):
    return "redis-server" if is_ubuntu(host) else "redis"


# ---------------------------------------------------------------------------
# HTTP
# ---------------------------------------------------------------------------

def http_get(host, url, user=None, password=None, timeout=10):
    """Send a GET request from a host and return (status, body).

    Uses the Ansible uri module, which works also on hosts without curl.
    Follows redirects and does not verify server certificates.
    """
    args = {
        "url": url,
        "return_content": True,
        "validate_certs": False,
        "timeout": timeout,
        # Report every status instead of failing on it
        "status_code": list(range(100, 600)),
    }
    if user is not None:
        args.update(url_username=user, url_password=password, force_basic_auth=True)
    result = host.ansible("uri", json.dumps(args), check=False)
    return result.get("status", -1), result.get("content", "")


def get_json(host, url, user=None, password=None, timeout=10):
    """Send a GET request and return (status, decoded JSON body or {})."""
    status, body = http_get(host, url, user, password, timeout)
    try:
        return status, json.loads(body)
    except ValueError:
        return status, {}


def wait_for(check, timeout=90, interval=2):
    """Call check() until it returns a true value or the timeout expires.

    Returns the last value, so the caller can assert on it.
    """
    deadline = time.monotonic() + timeout
    while True:
        value = check()
        if value or time.monotonic() >= deadline:
            return value
        time.sleep(interval)


# ---------------------------------------------------------------------------
# Database and Redis clients
#
# The clients run on a MiaRec Web host, which has Python with psycopg2 and
# redis-py.
# ---------------------------------------------------------------------------

def miarecweb_client():
    """Return the host that runs the database and Redis clients."""
    return host_of("celery")


_DB_QUERY = """
import json, sys, psycopg2
conn = psycopg2.connect(sys.argv[1], connect_timeout=5)
conn.autocommit = True
cur = conn.cursor()
cur.execute(sys.argv[2], json.loads(sys.argv[3]))
columns = [column[0] for column in cur.description]
print(json.dumps([dict(zip(columns, row)) for row in cur.fetchall()], default=str))
"""


def db_query(client, sql, params=None, dbname=DB_NAME, user=DB_USER, password=DB_PASSWORD):
    """Run a query on the database tier from a MiaRec Web host.

    Connects to the port that the applications use. Returns the command result.
    Its stdout holds the rows as a JSON list of objects.
    """
    dsn = f"host={address_of(client, 'db')} port={DB_PORT} dbname={dbname} user={user} sslmode=disable"
    if password is not None:
        dsn += f" password={password}"
    return client.run("%s -c %s %s %s %s", MIARECWEB_PYTHON, _DB_QUERY, dsn, sql, json.dumps(params))


def db_rows(client, sql, params=None, **kwargs):
    """Run a query that must succeed and return its rows as a list of dicts."""
    result = db_query(client, sql, params, **kwargs)
    assert result.rc == 0, f"Query failed: {result.stderr}"
    return json.loads(result.stdout.strip().splitlines()[-1])


def admin_query(client, sql="SELECT current_user"):
    """Log in to the database tier as the PostgreSQL administrator, without a password."""
    return db_query(client, sql, dbname="postgres", user="postgres", password=None)


_REDIS_PING = """
import sys, redis
print(redis.Redis(host=sys.argv[1], port=int(sys.argv[2]), socket_connect_timeout=5, socket_timeout=5).ping())
"""


def redis_ping(client):
    """Send PING to the Redis tier from a MiaRec Web host."""
    return client.run("%s -c %s %s %s", MIARECWEB_PYTHON, _REDIS_PING, address_of(client, 'redis'), str(REDIS_PORT))
