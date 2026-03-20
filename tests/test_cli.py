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
