"""Recorder tier: the call recorder.

The recorder registers in the database when it starts, reports the state of
its database and Redis connections on the /health endpoint of its REST API, and
answers other REST requests only from the addresses that the playbooks allow.
"""
import pytest
from conftest import (
    hosts_in, address_of, db_rows, get_json, host_of, host_named, hostname, miarecweb_client,
    process_age, process_owners, listening_on_all_interfaces, run_as,
    MIAREC_VERSION, RECORDER_REST_PORT, REST_USER, REST_PASSWORD,
)

testinfra_hosts = hosts_in('recorder')

GROUP = "recorder"
PORT = RECORDER_REST_PORT
# The hosts that MiaRec Web runs on. They may call the REST API.
REST_CLIENT_GROUPS = ["web", "celery"]


def other_hosts():
    """Return the hosts that may not call the REST API, or one skipped parameter when there is none.

    They run no MiaRec Web, and they are not the recorder host itself, which
    reaches its own REST API over the loopback interface.
    """
    allowed = {name for group in REST_CLIENT_GROUPS + [GROUP] for name in hosts_in(group)}
    return [name for name in hosts_in("all") if name not in allowed] or \
        [pytest.param(None, marks=pytest.mark.skip(reason="No other host"))]


def test_service(host):
    s = host.service("miarec")
    assert s.is_enabled
    assert s.is_running


def test_process_user(host):
    assert process_owners(host, "miarec") == {("miarec", "miarec")}


def test_recorder_can_write_recordings(host):
    """The service user can create files in the recordings directory.

    miarec_instance_name defaults to the inventory hostname.
    """
    directory = f"/var/recordings/{host.ansible.get_variables()['inventory_hostname']}"
    probe = f"{directory}/.molecule-write-test"
    result = run_as(host, "miarec", f"touch {probe} && rm {probe}")
    assert result.rc == 0, f"The miarec user cannot write to {directory}: {result.stderr}"


def test_listening(host):
    # SIP, RTSP live monitoring, REST API, and the internal HTTP port
    for port in [5080, 6554, PORT, 9080]:
        assert listening_on_all_interfaces(host, port), f"The recorder does not listen on port {port}"


def test_health_endpoint(host):
    """The web host reaches the REST API, and the recorder reaches PostgreSQL and Redis."""
    web = host_of("web")
    status, payload = get_json(web, f"http://{address_of(web, GROUP)}:{PORT}/health")
    assert status == 200, f"Unexpected health status {status}: {payload}"
    assert payload.get("database") == "ok", f"Unexpected database status: {payload}"
    assert payload.get("redis") == "ok", f"Unexpected Redis status: {payload}"


def test_registered_in_database(host):
    """The running recorder wrote its start time to the database.

    The row is not older than the process, so the process that runs now wrote it.
    """
    rows = db_rows(
        miarecweb_client(),
        "SELECT extract(epoch FROM now() - start_time) AS age FROM recorders "
        "WHERE host_name = %s AND stop_time IS NULL",
        [hostname(host)],
    )
    assert len(rows) == 1, f"Expected one running recorder on {hostname(host)}: {rows}"
    # One second of tolerance for rounding
    assert float(rows[0]["age"]) <= process_age(host, "miarec") + 1, \
        "The recorders table has a start time from before the running miarec process started"


@pytest.mark.parametrize("client_group", REST_CLIENT_GROUPS)
def test_rest_api_allows_miarecweb(host, client_group):
    """A MiaRec Web host calls the REST API and gets the version of the running recorder."""
    client = host_of(client_group)
    url = f"http://{address_of(client, GROUP)}:{PORT}/api/version.json"
    status, payload = get_json(client, url, REST_USER, REST_PASSWORD)
    assert status == 200, f"The {client_group} host cannot call the REST API: {status} {payload}"
    assert payload["data"]["version"] == MIAREC_VERSION


@pytest.mark.parametrize("client_name", other_hosts())
def test_rest_api_rejects_other_hosts(host, client_name):
    """A host without MiaRec Web cannot call the REST API, even with the right password."""
    client = host_named(client_name)
    url = f"http://{address_of(client, GROUP)}:{PORT}/api/version.json"
    status, _ = get_json(client, url, REST_USER, REST_PASSWORD)
    assert status == 401, f"{client_name} called the REST API: HTTP {status}"
