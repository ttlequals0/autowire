# Changelog

## [0.2.0] - 2026-03-20

### Added
- `autowire cleanup` command to remove all autowire-tagged resources in a region
- `--include-keys` flag for cleanup to optionally delete keypairs
- `Project=autowire` tags on security groups and keypairs at creation time
- Lookup functions for tagged security groups and keypairs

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
