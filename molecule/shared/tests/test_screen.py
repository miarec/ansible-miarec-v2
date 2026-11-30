"""Screen tier: the screen recording controller.

miarec_apps.py holds the checks that the screen controller shares with the
recorder.
"""
import pytest
import miarec_apps
from conftest import hosts_in, process_owners, listening_on_all_interfaces, \
    MIAREC_SCREEN_VERSION, SCREEN_REST_PORT

testinfra_hosts = hosts_in('screen')

GROUP = "screen"
PORT = SCREEN_REST_PORT


def test_service(host):
    s = host.service("miarec_screen")
    assert s.is_enabled
    assert s.is_running


def test_process_user(host):
    assert process_owners(host, "miarec_screen") == {("miarec", "miarec")}


def test_listening(host):
    # REST API, and the client connections over TCP and TLS. Without TLS
    # settings from the playbooks, the controller creates its own certificate.
    for port in [PORT, 6091, 6092]:
        assert listening_on_all_interfaces(host, port), f"The screen controller does not listen on port {port}"


def test_health_endpoint(host):
    miarec_apps.assert_health_from_web(GROUP, PORT)


def test_registered_in_database(host):
    miarec_apps.assert_registered(host, "modules", "app_type = 'screen_rec'", "miarec_screen")


@pytest.mark.parametrize("client_group", miarec_apps.REST_CLIENT_GROUPS)
def test_rest_api_allows_miarecweb(host, client_group):
    miarec_apps.assert_rest_api_allows(GROUP, PORT, client_group, MIAREC_SCREEN_VERSION)


@pytest.mark.parametrize("client_name", miarec_apps.other_hosts_params(GROUP))
def test_rest_api_rejects_other_hosts(host, client_name):
    miarec_apps.assert_rest_api_rejects(GROUP, PORT, client_name)
