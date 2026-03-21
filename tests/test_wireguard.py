import pytest

from autowire.wireguard import render_install_script, validate_template_inputs


def test_render_install_script_defaults():
    script = render_install_script(server_ip="1.2.3.4")
    assert "PORT=51820" in script
    assert 'CLIENT="autowire"' in script
    assert 'DNS="1.1.1.1, 1.0.0.1"' in script
    assert 'SERVER_IP="1.2.3.4"' in script
    assert "#!/bin/bash" in script


def test_render_install_script_custom():
    script = render_install_script(
        server_ip="10.0.0.1",
        port=9999,
        dns="8.8.8.8, 8.8.4.4",
        client_name="mydevice",
    )
    assert "PORT=9999" in script
    assert 'CLIENT="mydevice"' in script
    assert 'DNS="8.8.8.8, 8.8.4.4"' in script
    assert 'SERVER_IP="10.0.0.1"' in script


def test_render_install_script_contains_wireguard_setup():
    script = render_install_script(server_ip="1.2.3.4")
    assert "wg genkey" in script
    assert "wg genpsk" in script
    assert "/etc/wireguard/wg0.conf" in script
    assert "wg-quick@wg0" in script


def test_render_install_script_has_os_detection():
    script = render_install_script(server_ip="1.2.3.4")
    assert "ubuntu" in script
    assert "debian" in script
    assert "centos" in script
    assert "fedora" in script


def test_render_install_script_has_boringtun_fallback():
    script = render_install_script(server_ip="1.2.3.4")
    assert "boringtun" in script


def test_validate_rejects_shell_injection_in_client_name():
    with pytest.raises(ValueError, match="Invalid client_name"):
        validate_template_inputs("1.2.3.4", 51820, "1.1.1.1", '"; rm -rf / #')


def test_validate_rejects_path_traversal_in_client_name():
    with pytest.raises(ValueError, match="Invalid client_name"):
        validate_template_inputs("1.2.3.4", 51820, "1.1.1.1", "../../etc/shadow")


def test_validate_rejects_bad_dns():
    with pytest.raises(ValueError, match="Invalid DNS"):
        validate_template_inputs("1.2.3.4", 51820, "not-a-dns; whoami", "autowire")


def test_validate_rejects_bad_server_ip():
    with pytest.raises(ValueError, match="Invalid server IP"):
        validate_template_inputs("not-an-ip", 51820, "1.1.1.1", "autowire")


def test_validate_rejects_bad_port():
    with pytest.raises(ValueError, match="Invalid port"):
        validate_template_inputs("1.2.3.4", 99999, "1.1.1.1", "autowire")


def test_validate_rejects_string_port():
    with pytest.raises(ValueError, match="Invalid port"):
        validate_template_inputs("1.2.3.4", "51820; whoami", "1.1.1.1", "autowire")


def test_validate_accepts_valid_inputs():
    validate_template_inputs("10.0.0.1", 51820, "8.8.8.8, 8.8.4.4", "my-device_01")
