# Autowire Modernization Design

## Context

autovpn is about 10 years old. It deploys on-demand OpenVPN endpoints on AWS EC2 using bash, the deprecated `boto` library, and hardcoded AMI IDs. None of that aged well.

This rewrites the tool as "autowire" -- all Python, WireGuard instead of OpenVPN, boto3, and uv for packaging.

What changes:
- OpenVPN -> WireGuard
- `boto` -> `boto3`
- Bash entrypoint -> Python CLI (Typer)
- Hardcoded AMIs -> dynamic lookup via SSM
- No config file -> TOML config with CLI overrides
- `requirements.txt` -> `pyproject.toml` managed by uv

## Architecture

### Project Structure

```
autowire/
  __init__.py
  cli.py            # Typer app with subcommands
  config.py         # TOML config loading + CLI merge
  ec2.py            # boto3 EC2 operations
  wireguard.py      # Jinja2 template rendering for WG install script
  ssh.py            # Paramiko SSH/SCP wrapper
  version.py        # Version string
scripts/
  wireguard-install.sh.j2   # Jinja2 template of non-interactive WG installer
tests/
  test_config.py
  test_ec2.py
  test_wireguard.py
  test_ssh.py
  test_cli.py
docs/
pyproject.toml
autowire.toml.example       # Example config
CHANGELOG.md
README.md
```

### Dependencies

**Runtime:** boto3, paramiko, typer[all], jinja2, rich
**Dev:** pytest, ruff
**Managed with:** uv

### Entry Point

`pyproject.toml` defines: `[project.scripts] autowire = "autowire.cli:app"`

## CLI Interface (`cli.py`)

Six subcommands:

| Command | Description | Required Options | Optional Options |
|---------|-------------|------------------|------------------|
| `autowire create` | Spin up WireGuard endpoint | `--region`, `--key-name` | `--instance-type`, `--port`, `--dns`, `--client-name`, `--ssh-user`, `-y` (skip confirm) |
| `autowire terminate` | Tear down endpoint | `--region`, `--instance-id` | `-y` |
| `autowire status` | List running autowire instances | `--region` | |
| `autowire keygen` | Generate AWS SSH keypair | `--region` | |
| `autowire delete-key` | Delete keypair from AWS | `--region`, `--key-name` | `-y` |
| `autowire version` | Print version | | |

Global `@app.callback()` handles `--config` to specify TOML config path (defaults to `~/.autowire.toml`).

Option resolution priority: CLI flag > config file > hardcoded default.

## Config Layer (`config.py`)

TOML config file at `~/.autowire.toml`:

```toml
[defaults]
region = "us-east-1"
instance_type = "t3.micro"
port = 51820
dns = "1.1.1.1, 1.0.0.1"
client_name = "autowire"
ssh_user = "ubuntu"
```

- `load_config(path)` -- reads TOML, returns dict
- `resolve_option(cli_value, config_key, default)` -- implements the priority chain
- Uses Python stdlib `tomllib` (Python 3.11+) for parsing

## AWS Layer (`ec2.py`)

### AMI lookup

Grabs the latest Ubuntu 24.04 AMI per region from SSM:
```
/aws/service/canonical/ubuntu/server/24.04/stable/current/amd64/hvm/ebs-gp3/ami-id
```
If SSM is unavailable, falls back to `ec2.describe_images()` filtered by Canonical owner + `ubuntu/images/hvm-ssd-gp3/ubuntu-noble-24.04-amd64-server-*`.

### Security Group

Creates `autowire_wg` security group:
- SSH (22/tcp) from 0.0.0.0/0
- WireGuard port (default 51820/udp) from 0.0.0.0/0

Idempotent: reuses existing group if found. Adds WireGuard port rule if using a non-default port.

### Functions

- `get_or_create_security_group(ec2_client, vpc_id, wg_port)` -> security_group_id
- `get_latest_ubuntu_ami(region)` -> ami_id
- `create_instance(region, key_name, instance_type, ami_id, sg_id)` -> instance dict (id, ip)
  - Tags: `{"Name": "autowire", "Project": "autowire"}`
  - Waits for running state via boto3 waiter
- `get_instances(region)` -> list of instance dicts
  - Filters by `tag:Project=autowire` + `instance-state-name=running`
- `terminate_instance(region, instance_id)` -> success bool
- `create_keypair(region, key_name, save_dir)` -> key_path
  - Saves .pem with 0o600 permissions
- `delete_keypair(region, key_name)` -> success bool

## WireGuard provisioning (`wireguard.py` + `scripts/wireguard-install.sh.j2`)

### Template

Jinja2 template based on https://github.com/Nyr/wireguard-install, stripped of all interactive prompts. Values baked in via template variables: `{{ port }}`, `{{ dns }}`, `{{ client_name }}`, `{{ server_ip }}`.

Kept from the original:
- OS detection (Ubuntu/Debian/CentOS/Fedora)
- BoringTun fallback for containers
- Firewall setup (firewalld or iptables)

Changes from the original:
- IPv4 only by default
- Server private key generated on the remote host at runtime
- Client config written to `$HOME/<client_name>.conf`

### Renderer

- `render_install_script(server_ip, port, dns, client_name)` -> str
  - Loads `scripts/wireguard-install.sh.j2`, returns rendered script

## SSH transport (`ssh.py`)

Paramiko wrapper, four functions:

- `wait_for_ssh(host, port=22, timeout=120, interval=10)` -- polls until SSH connection succeeds
- `upload_file(host, user, key_path, local_path, remote_path)` -- SCP upload via paramiko SFTPClient
- `execute(host, user, key_path, command, sudo=False)` -- run remote command, return stdout/stderr/exit_code
- `download_file(host, user, key_path, remote_path, local_path)` -- SCP download

SSH options: StrictHostKeyChecking=no, connection timeout=30s.

## Create Command Flow

```
autowire create --region us-east-1 --key-name us-east-1_vpnkey
  |
  v
1. Load config, resolve all options
2. get_latest_ubuntu_ami(region)
3. get_or_create_security_group(region, wg_port)
4. create_instance(region, key_name, instance_type, ami, sg)
5. wait_for_ssh(instance_ip)
6. render_install_script(instance_ip, port, dns, client_name)
7. upload_file(rendered script -> /tmp/wireguard-install.sh)
8. execute("chmod +x /tmp/wireguard-install.sh && sudo bash /tmp/wireguard-install.sh")
9. download_file($HOME/<client_name>.conf -> ./<region>_<client_name>.conf)
10. Print success message with config file location
```

## Testing

- Unit tests mock boto3/paramiko, test config resolution and template rendering
- Integration tests (optional) require AWS credentials and create real infrastructure
- `uv run pytest` runs everything, `uv run ruff check` for linting

## Old files to remove

Once everything works:
- `autovpn` (replaced by `autowire/cli.py`)
- `scripts/create_ec2.py` (replaced by `autowire/ec2.py`)
- `scripts/get_status.py` (replaced by `autowire/ec2.py`)
- `scripts/terminate.py` (replaced by `autowire/ec2.py`)
- `scripts/keygen.py` (replaced by `autowire/ec2.py`)
- `scripts/delete_key.py` (replaced by `autowire/ec2.py`)
- `scripts/openvpn-autoinstall.sh` (replaced by WireGuard template)
- `requirements.txt` (replaced by `pyproject.toml`)

## Verification

1. `uv sync` -- installs all dependencies
2. `uv run ruff check` -- passes lint
3. `uv run pytest` -- all tests pass
4. `uv run autowire --help` -- shows help with all subcommands
5. `uv run autowire create --region us-east-1 --key-name test` -- creates endpoint (requires AWS creds)
6. `uv run autowire status --region us-east-1` -- shows running instance
7. `uv run autowire terminate --region us-east-1 --instance-id <id> -y` -- tears down
