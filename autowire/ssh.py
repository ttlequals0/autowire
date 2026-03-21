import shlex
import socket
import time
from pathlib import Path
from typing import NamedTuple

import paramiko


class ExecResult(NamedTuple):
    stdout: str
    stderr: str
    exit_code: int


def wait_for_ssh(host: str, port: int = 22, timeout: int = 120, interval: int = 10) -> bool:
    """Poll until SSH is reachable on the host. Returns True when ready."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            sock = socket.create_connection((host, port), timeout=5)
            sock.close()
            return True
        except (socket.timeout, socket.error, OSError):
            time.sleep(interval)
    raise TimeoutError(f"SSH on {host}:{port} not reachable after {timeout}s")


class SSHSession:
    """Holds a single SSH connection for multiple operations."""

    def __init__(self, host: str, user: str, key_path: str | Path):
        self.host = host
        self.user = user
        self.key_path = str(key_path)
        self._client: paramiko.SSHClient | None = None

    def __enter__(self):
        self._client = paramiko.SSHClient()
        self._client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
        self._client.connect(
            hostname=self.host,
            username=self.user,
            key_filename=self.key_path,
            timeout=30,
            look_for_keys=False,
            allow_agent=False,
        )
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        if self._client:
            self._client.close()
            self._client = None
        return False

    def execute(self, command: str, sudo: bool = False) -> ExecResult:
        """Run a command on the remote host."""
        if sudo:
            command = f"sudo bash -c {shlex.quote(command)}"
        stdin, stdout, stderr = self._client.exec_command(command)
        # Drain stdout/stderr BEFORE recv_exit_status to avoid paramiko deadlock.
        # If the remote command fills the channel buffer, recv_exit_status blocks
        # waiting for exit while the process blocks waiting for the buffer to drain.
        out = stdout.read().decode("utf-8", errors="replace")
        err = stderr.read().decode("utf-8", errors="replace")
        exit_code = stdout.channel.recv_exit_status()
        return ExecResult(stdout=out, stderr=err, exit_code=exit_code)

    def upload_file(self, local_path: str | Path, remote_path: str) -> None:
        """Upload a local file to the remote host via SFTP."""
        sftp = self._client.open_sftp()
        sftp.put(str(local_path), remote_path)
        sftp.close()

    def download_file(self, remote_path: str, local_path: str | Path) -> None:
        """Download a file from the remote host via SFTP."""
        sftp = self._client.open_sftp()
        sftp.get(remote_path, str(local_path))
        sftp.close()
