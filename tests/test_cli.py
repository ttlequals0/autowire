from unittest.mock import patch

from typer.testing import CliRunner

from autowire.cli import app
from autowire.ec2 import InstanceStatus
from autowire.version import __version__

runner = CliRunner()


def test_version():
    result = runner.invoke(app, ["version"])
    assert result.exit_code == 0
    assert __version__ in result.output


def test_help():
    result = runner.invoke(app, ["--help"])
    assert result.exit_code == 0
    assert "create" in result.output
    assert "terminate" in result.output
    assert "status" in result.output
    assert "keygen" in result.output
    assert "delete-key" in result.output
    assert "version" in result.output


def test_status_requires_region():
    result = runner.invoke(app, ["status"])
    assert result.exit_code == 1
    assert "region" in result.output.lower()


@patch("autowire.cli.get_instances")
def test_status_no_instances(mock_get):
    mock_get.return_value = []
    result = runner.invoke(app, ["status", "--region", "us-east-1"])
    assert result.exit_code == 0
    assert "No autowire instances" in result.output


@patch("autowire.cli.get_instances")
def test_status_with_instances(mock_get):
    mock_get.return_value = [
        InstanceStatus(
            instance_id="i-abc123",
            public_ip="1.2.3.4",
            instance_type="t3.micro",
            launch_time="2026-03-20",
        )
    ]
    result = runner.invoke(app, ["status", "--region", "us-east-1"])
    assert result.exit_code == 0
    assert "i-abc123" in result.output
    assert "1.2.3.4" in result.output


@patch("autowire.cli.terminate_instance")
def test_terminate(mock_term):
    mock_term.return_value = True
    result = runner.invoke(
        app, ["terminate", "--region", "us-east-1", "--instance-id", "i-abc123", "-y"]
    )
    assert result.exit_code == 0
    assert "terminated" in result.output


def test_terminate_requires_region():
    result = runner.invoke(app, ["terminate", "--instance-id", "i-abc123", "-y"])
    assert result.exit_code == 1


def test_create_requires_region():
    result = runner.invoke(app, ["create", "--key-name", "mykey", "-y"])
    assert result.exit_code == 1
    assert "region" in result.output.lower()


def test_create_requires_key_name():
    result = runner.invoke(app, ["create", "--region", "us-east-1", "-y"])
    assert result.exit_code == 1
    assert "key-name" in result.output.lower()


def test_cleanup_in_help():
    result = runner.invoke(app, ["--help"])
    assert "cleanup" in result.output


def test_cleanup_requires_region():
    result = runner.invoke(app, ["cleanup"])
    assert result.exit_code == 1
    assert "region" in result.output.lower()


@patch("autowire.cli.get_keypairs")
@patch("autowire.cli.get_security_groups")
@patch("autowire.cli.get_instances")
def test_cleanup_no_resources(mock_instances, mock_sgs, mock_kps):
    mock_instances.return_value = []
    mock_sgs.return_value = []
    mock_kps.return_value = []
    result = runner.invoke(app, ["cleanup", "--region", "us-east-1", "-y", "--include-keys"])
    assert result.exit_code == 0
    assert "No autowire resources" in result.output


@patch("autowire.cli.delete_security_group")
@patch("autowire.cli.terminate_all_instances")
@patch("autowire.cli.get_security_groups")
@patch("autowire.cli.get_instances")
def test_cleanup_with_resources(mock_instances, mock_sgs, mock_terminate, mock_del_sg):
    mock_instances.return_value = [
        InstanceStatus(
            instance_id="i-abc123",
            public_ip="1.2.3.4",
            instance_type="t3.micro",
            launch_time="2026-03-20",
        )
    ]
    mock_sgs.return_value = [{"GroupId": "sg-111", "GroupName": "autowire_wg"}]
    mock_terminate.return_value = ["i-abc123"]
    mock_del_sg.return_value = True

    result = runner.invoke(app, ["cleanup", "--region", "us-east-1", "-y"])
    assert result.exit_code == 0
    assert "Terminated 1 instance" in result.output
    assert "Deleted security group sg-111" in result.output
    assert "Cleanup complete" in result.output
    mock_terminate.assert_called_once_with("us-east-1", ["i-abc123"])


@patch("autowire.cli.delete_keypair")
@patch("autowire.cli.terminate_all_instances")
@patch("autowire.cli.get_keypairs")
@patch("autowire.cli.get_security_groups")
@patch("autowire.cli.get_instances")
def test_cleanup_include_keys(mock_instances, mock_sgs, mock_kps, mock_terminate, mock_del_kp):
    mock_instances.return_value = []
    mock_sgs.return_value = []
    mock_kps.return_value = [{"KeyPairId": "key-111", "KeyName": "us-east-1_vpnkey"}]
    mock_terminate.return_value = []
    mock_del_kp.return_value = True

    result = runner.invoke(app, ["cleanup", "--region", "us-east-1", "-y", "--include-keys"])
    assert result.exit_code == 0
    assert "Deleted keypair us-east-1_vpnkey" in result.output
