import socket
from unittest.mock import MagicMock, patch

import pytest

from autowire.ssh import SSHSession, wait_for_ssh


@patch("autowire.ssh.socket.create_connection")
def test_wait_for_ssh_success(mock_conn):
    mock_sock = MagicMock()
    mock_conn.return_value = mock_sock
    result = wait_for_ssh("1.2.3.4", timeout=5, interval=1)
    assert result is True
    mock_sock.close.assert_called_once()


@patch("autowire.ssh.socket.create_connection")
def test_wait_for_ssh_timeout(mock_conn):
    mock_conn.side_effect = socket.timeout("timed out")
    with pytest.raises(TimeoutError, match="not reachable"):
        wait_for_ssh("1.2.3.4", timeout=2, interval=1)


@patch("autowire.ssh.paramiko.SSHClient")
def test_session_execute(mock_ssh_cls):
    mock_client = MagicMock()
    mock_ssh_cls.return_value = mock_client
    mock_stdout = MagicMock()
    mock_stdout.read.return_value = b"hello world\n"
    mock_stdout.channel.recv_exit_status.return_value = 0
    mock_stderr = MagicMock()
    mock_stderr.read.return_value = b""
    mock_client.exec_command.return_value = (MagicMock(), mock_stdout, mock_stderr)

    with SSHSession("1.2.3.4", "ubuntu", "/path/to/key.pem") as ssh:
        result = ssh.execute("echo hello")

    assert result.stdout == "hello world\n"
    assert result.exit_code == 0
    mock_client.close.assert_called_once()


@patch("autowire.ssh.paramiko.SSHClient")
def test_session_execute_with_sudo(mock_ssh_cls):
    mock_client = MagicMock()
    mock_ssh_cls.return_value = mock_client
    mock_stdout = MagicMock()
    mock_stdout.read.return_value = b""
    mock_stdout.channel.recv_exit_status.return_value = 0
    mock_stderr = MagicMock()
    mock_stderr.read.return_value = b""
    mock_client.exec_command.return_value = (MagicMock(), mock_stdout, mock_stderr)

    with SSHSession("1.2.3.4", "ubuntu", "/path/to/key.pem") as ssh:
        ssh.execute("apt update", sudo=True)

    mock_client.exec_command.assert_called_once_with("sudo bash -c 'apt update'")


@patch("autowire.ssh.paramiko.SSHClient")
def test_session_execute_nonzero_exit(mock_ssh_cls):
    mock_client = MagicMock()
    mock_ssh_cls.return_value = mock_client
    mock_stdout = MagicMock()
    mock_stdout.read.return_value = b""
    mock_stdout.channel.recv_exit_status.return_value = 1
    mock_stderr = MagicMock()
    mock_stderr.read.return_value = b"command not found\n"
    mock_client.exec_command.return_value = (MagicMock(), mock_stdout, mock_stderr)

    with SSHSession("1.2.3.4", "ubuntu", "/path/to/key.pem") as ssh:
        result = ssh.execute("bad_command")

    assert result.exit_code == 1
    assert "command not found" in result.stderr


@patch("autowire.ssh.paramiko.SSHClient")
def test_session_reuses_connection(mock_ssh_cls):
    """Verify that multiple operations within one session use one connection."""
    mock_client = MagicMock()
    mock_ssh_cls.return_value = mock_client
    mock_stdout = MagicMock()
    mock_stdout.read.return_value = b""
    mock_stdout.channel.recv_exit_status.return_value = 0
    mock_stderr = MagicMock()
    mock_stderr.read.return_value = b""
    mock_client.exec_command.return_value = (MagicMock(), mock_stdout, mock_stderr)

    with SSHSession("1.2.3.4", "ubuntu", "/path/to/key.pem") as ssh:
        ssh.upload_file("/tmp/local", "/tmp/remote")
        ssh.execute("ls")
        ssh.download_file("/tmp/remote", "/tmp/local")

    # Only one connect call despite three operations
    mock_client.connect.assert_called_once()
    mock_client.close.assert_called_once()
