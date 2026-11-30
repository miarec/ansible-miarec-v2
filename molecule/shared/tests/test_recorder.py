"""Recorder tier: the call recorder.

miarec_apps.py holds the checks that the recorder shares with the screen
controller.
"""
import pytest
import miarec_apps
from conftest import hosts_in, process_owners, listening_on_all_interfaces, run_as, \
    MIAREC_VERSION, RECORDER_REST_PORT

testinfra_hosts = hosts_in('recorder')

GROUP = "recorder"
PORT = RECORDER_REST_PORT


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
    miarec_apps.assert_health_from_web(GROUP, PORT)


def test_registered_in_database(host):
    miarec_apps.assert_registered(host, "recorders", "TRUE", "miarec")


@pytest.mark.parametrize("client_group", miarec_apps.REST_CLIENT_GROUPS)
def test_rest_api_allows_miarecweb(host, client_group):
    miarec_apps.assert_rest_api_allows(GROUP, PORT, client_group, MIAREC_VERSION)


@pytest.mark.parametrize("client_name", miarec_apps.other_hosts_params(GROUP))
def test_rest_api_rejects_other_hosts(host, client_name):
    miarec_apps.assert_rest_api_rejects(GROUP, PORT, client_name)
