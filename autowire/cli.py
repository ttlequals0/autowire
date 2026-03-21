import tempfile
from pathlib import Path
from typing import Any, Optional

import typer
from botocore.exceptions import ClientError
from rich.console import Console
from rich.table import Table

from autowire.config import load_config, resolve_option
from autowire.ec2 import (
    create_instance,
    create_keypair,
    delete_keypair,
    delete_security_group,
    get_instances,
    get_keypairs,
    get_or_create_security_group,
    get_security_groups,
    terminate_all_instances,
    terminate_instance,
)
from autowire.ssh import SSHSession, wait_for_ssh
from autowire.version import __version__
from autowire.wireguard import render_install_script

app = typer.Typer(
    help="Autowire - On-demand AWS WireGuard endpoint deployment tool.",
    invoke_without_command=True,
)
console = Console()

_config: dict = {}


def _require(name: str, cli_value: Any, config: dict, key: str) -> Any:
    """Resolve an option and exit if it's missing."""
    value = resolve_option(cli_value, config, key)
    if not value:
        console.print(f"[red]--{name} is required[/red]")
        raise typer.Exit(1)
    return value


@app.callback()
def main(
    ctx: typer.Context,
    config: Optional[Path] = typer.Option(
        None, "--config", "-c", help="Path to TOML config file."
    ),
):
    """Autowire - deploy WireGuard VPN endpoints on AWS."""
    global _config
    _config = load_config(config)
    if ctx.invoked_subcommand is None:
        console.print(ctx.get_help())


@app.command()
def create(
    region: Optional[str] = typer.Option(None, "--region", "-r", help="AWS region."),
    key_name: Optional[str] = typer.Option(None, "--key-name", "-k", help="AWS keypair name."),
    instance_type: Optional[str] = typer.Option(
        None, "--instance-type", "-i", help="EC2 instance type."
    ),
    port: Optional[int] = typer.Option(None, "--port", "-p", help="WireGuard UDP port."),
    dns: Optional[str] = typer.Option(None, "--dns", "-d", help="DNS servers for client."),
    client_name: Optional[str] = typer.Option(
        None, "--client-name", help="Name for the WireGuard client."
    ),
    ssh_user: Optional[str] = typer.Option(None, "--ssh-user", "-u", help="SSH username."),
    skip_confirm: bool = typer.Option(False, "--yes", "-y", help="Skip confirmation prompt."),
):
    """Create a WireGuard VPN endpoint on AWS."""
    region = _require("region", region, _config, "region")
    key_name = _require("key-name", key_name, _config, "key_name")
    instance_type = resolve_option(instance_type, _config, "instance_type")
    port = int(resolve_option(port, _config, "port"))
    dns = resolve_option(dns, _config, "dns")
    client_name = resolve_option(client_name, _config, "client_name")
    ssh_user = resolve_option(ssh_user, _config, "ssh_user")

    key_path = Path(f"{key_name}.pem")
    if not key_path.exists():
        key_path = Path.home() / f"{key_name}.pem"
    if not key_path.exists():
        console.print(
            f"[red]Cannot find key file for '{key_name}'. Run 'autowire keygen' first.[/red]"
        )
        raise typer.Exit(1)

    if not skip_confirm:
        typer.confirm(
            f"Create WireGuard endpoint in {region} with {instance_type}?", abort=True
        )

    console.print(f"Creating EC2 instance in {region}...")
    sg_id = get_or_create_security_group(region, wg_port=port)
    result = create_instance(region, key_name, instance_type, sg_id)
    console.print(f"[green]Instance {result.instance_id} created at {result.public_ip}[/green]")

    console.print("Waiting for SSH...")
    try:
        wait_for_ssh(result.public_ip)
    except TimeoutError:
        console.print(
            f"[red]SSH not reachable on {result.public_ip} after 120s. "
            f"Instance {result.instance_id} is running -- check security groups and retry.[/red]"
        )
        raise typer.Exit(1)

    console.print("Installing WireGuard...")
    script_content = render_install_script(
        server_ip=result.public_ip, port=port, dns=dns, client_name=client_name
    )

    with tempfile.NamedTemporaryFile(mode="w", suffix=".sh", delete=False) as f:
        f.write(script_content)
        local_script = f.name

    try:
        remote_script = "/tmp/wireguard-install.sh"
        with SSHSession(result.public_ip, ssh_user, key_path) as ssh:
            ssh.upload_file(local_script, remote_script)
            exec_result = ssh.execute(
                f"chmod +x {remote_script} && {remote_script}", sudo=True
            )
            if exec_result.exit_code != 0:
                console.print(f"[red]WireGuard install failed:[/red]\n{exec_result.stderr}")
                raise typer.Exit(1)

            local_conf = Path.cwd() / f"{region}_{client_name}.conf"
            ssh.download_file(f"/tmp/{client_name}.conf", str(local_conf))

        console.print(f"[green]WireGuard config saved to {local_conf}[/green]")
        console.print(f"Connect with: wg-quick up {local_conf}")
    finally:
        Path(local_script).unlink(missing_ok=True)


@app.command()
def status(
    region: Optional[str] = typer.Option(None, "--region", "-r", help="AWS region."),
):
    """List running autowire instances in a region."""
    region = _require("region", region, _config, "region")

    instances = get_instances(region)
    if not instances:
        console.print(f"No autowire instances running in {region}.")
        return

    table = Table(title=f"Autowire instances in {region}")
    table.add_column("Instance ID")
    table.add_column("Public IP")
    table.add_column("Type")
    table.add_column("Launched")

    for inst in instances:
        table.add_row(inst.instance_id, inst.public_ip, inst.instance_type, inst.launch_time)
    console.print(table)


@app.command()
def terminate(
    region: Optional[str] = typer.Option(None, "--region", "-r", help="AWS region."),
    instance_id: str = typer.Option(..., "--instance-id", "-z", help="EC2 instance ID."),
    skip_confirm: bool = typer.Option(False, "--yes", "-y", help="Skip confirmation prompt."),
):
    """Terminate a WireGuard endpoint."""
    region = _require("region", region, _config, "region")

    if not skip_confirm:
        typer.confirm(
            f"Terminate instance {instance_id} in {region}? This is not reversible.",
            abort=True,
        )

    terminate_instance(region, instance_id)
    console.print(f"[green]{instance_id} terminated.[/green]")


@app.command()
def keygen(
    region: Optional[str] = typer.Option(None, "--region", "-r", help="AWS region."),
):
    """Generate a new AWS SSH keypair for a region."""
    region = _require("region", region, _config, "region")

    key_name = f"{region}_vpnkey"
    key_path = create_keypair(region, key_name, save_dir=Path.cwd())
    console.print(f"[green]Keypair created: {key_path}[/green]")
    console.print(f"Use --key-name {key_name} when creating endpoints.")
    console.print(f"Add to ssh-agent: ssh-add {key_path}")


@app.command(name="delete-key")
def delete_key(
    region: Optional[str] = typer.Option(None, "--region", "-r", help="AWS region."),
    key_name: str = typer.Option(..., "--key-name", "-k", help="Name of keypair to delete."),
    skip_confirm: bool = typer.Option(False, "--yes", "-y", help="Skip confirmation prompt."),
):
    """Delete an AWS keypair."""
    region = _require("region", region, _config, "region")

    if not skip_confirm:
        typer.confirm(
            f"Delete keypair {key_name} in {region}? This is not reversible.",
            abort=True,
        )

    delete_keypair(region, key_name)
    console.print(f"[green]{key_name} deleted from {region}.[/green]")
    console.print("Remember to remove the local .pem file if you no longer need it.")


@app.command()
def cleanup(
    region: Optional[str] = typer.Option(None, "--region", "-r", help="AWS region."),
    skip_confirm: bool = typer.Option(False, "--yes", "-y", help="Skip confirmation prompt."),
    include_keys: bool = typer.Option(
        False, "--include-keys", help="Also delete keypairs (local .pem files are not recreatable)."
    ),
):
    """Remove all autowire-tagged resources in a region."""
    region = _require("region", region, _config, "region")

    instances = get_instances(
        region, states=["pending", "running", "stopping", "stopped"]
    )
    sgs = get_security_groups(region)
    keypairs = get_keypairs(region) if include_keys else []

    if not instances and not sgs and not keypairs:
        console.print(f"No autowire resources found in {region}.")
        return

    table = Table(title=f"Autowire resources in {region} to delete")
    table.add_column("Type")
    table.add_column("ID")
    table.add_column("Details")

    for inst in instances:
        table.add_row("Instance", inst.instance_id, f"{inst.public_ip} ({inst.instance_type})")
    for sg in sgs:
        table.add_row("Security Group", sg["GroupId"], sg["GroupName"])
    for kp in keypairs:
        table.add_row("Keypair", kp["KeyPairId"], kp["KeyName"])

    console.print(table)

    if not skip_confirm:
        typer.confirm("Delete all listed resources? This is not reversible.", abort=True)

    if instances:
        console.print("Terminating instances...")
        instance_ids = [inst.instance_id for inst in instances]
        terminated = terminate_all_instances(region, instance_ids)
        console.print(f"[green]Terminated {len(terminated)} instance(s).[/green]")

    for sg in sgs:
        try:
            delete_security_group(region, sg["GroupId"])
            console.print(f"[green]Deleted security group {sg['GroupId']}.[/green]")
        except ClientError as e:
            console.print(f"[red]Failed to delete SG {sg['GroupId']}: {e}[/red]")

    for kp in keypairs:
        try:
            delete_keypair(region, kp["KeyName"])
            console.print(f"[green]Deleted keypair {kp['KeyName']}.[/green]")
        except ClientError as e:
            console.print(f"[red]Failed to delete keypair {kp['KeyName']}: {e}[/red]")

    console.print("[green]Cleanup complete.[/green]")


@app.command()
def version():
    """Print the autowire version."""
    console.print(f"autowire {__version__}")


if __name__ == "__main__":
    app()
