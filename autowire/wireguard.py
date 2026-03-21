import re
from pathlib import Path

from jinja2 import Environment, FileSystemLoader

from autowire.config import DEFAULTS

TEMPLATE_DIR = Path(__file__).resolve().parent / "templates"
TEMPLATE_NAME = "wireguard-install.sh.j2"

_env = Environment(
    loader=FileSystemLoader(str(TEMPLATE_DIR)),
    keep_trailing_newline=True,
)

_SAFE_NAME_RE = re.compile(r"^[a-zA-Z0-9_-]+$")
_IP_ADDR_RE = re.compile(r"^[0-9]{1,3}(\.[0-9]{1,3}){3}$")
_DNS_RE = re.compile(r"^[0-9]{1,3}(\.[0-9]{1,3}){3}(,\s*[0-9]{1,3}(\.[0-9]{1,3}){3})*$")


def validate_template_inputs(
    server_ip: str, port: int, dns: str, client_name: str
) -> None:
    """Validate all values before they are rendered into a bash script."""
    if not _IP_ADDR_RE.match(server_ip):
        raise ValueError(f"Invalid server IP: {server_ip}")
    if not isinstance(port, int) or not (1 <= port <= 65535):
        raise ValueError(f"Invalid port (must be integer 1-65535): {port}")
    if not _DNS_RE.match(dns):
        raise ValueError(f"Invalid DNS (expected comma-separated IPs): {dns}")
    if not _SAFE_NAME_RE.match(client_name):
        raise ValueError(
            f"Invalid client_name (alphanumeric, underscore, hyphen only): {client_name}"
        )


def render_install_script(
    server_ip: str,
    port: int = DEFAULTS["port"],
    dns: str = DEFAULTS["dns"],
    client_name: str = DEFAULTS["client_name"],
) -> str:
    """Render the non-interactive WireGuard install script with the given parameters."""
    validate_template_inputs(server_ip, port, dns, client_name)
    template = _env.get_template(TEMPLATE_NAME)
    return template.render(
        server_ip=server_ip,
        port=port,
        dns=dns,
        client_name=client_name,
    )
