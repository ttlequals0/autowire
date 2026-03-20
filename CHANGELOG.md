# Changelog

## [0.1.0] - 2026-03-20

### Added
- Initial modernization from autovpn to autowire
- Python CLI with Typer (replaces bash entrypoint)
- WireGuard support (replaces OpenVPN)
- boto3 for AWS operations (replaces legacy boto)
- Dynamic AMI lookup via SSM parameter store
- TOML config file support with CLI overrides
- Paramiko-based SSH transport
- uv-managed project with pyproject.toml
