from pathlib import Path

from jinja2 import Environment, FileSystemLoader

from autowire.config import DEFAULTS

TEMPLATE_DIR = Path(__file__).resolve().parent.parent / "scripts"
TEMPLATE_NAME = "wireguard-install.sh.j2"

_env = Environment(
    loader=FileSystemLoader(str(TEMPLATE_DIR)),
    keep_trailing_newline=True,
)


def render_install_script(
    server_ip: str,
    port: int = DEFAULTS["port"],
    dns: str = DEFAULTS["dns"],
    client_name: str = DEFAULTS["client_name"],
) -> str:
    """Render the non-interactive WireGuard install script with the given parameters."""
    template = _env.get_template(TEMPLATE_NAME)
    return template.render(
        server_ip=server_ip,
        port=port,
        dns=dns,
        client_name=client_name,
    )
