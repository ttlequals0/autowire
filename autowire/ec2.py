from functools import lru_cache
from pathlib import Path
from typing import NamedTuple

import boto3
from botocore.exceptions import ClientError

PROJECT_TAG = "autowire"


class InstanceInfo(NamedTuple):
    instance_id: str
    public_ip: str


class InstanceStatus(NamedTuple):
    instance_id: str
    public_ip: str
    instance_type: str
    launch_time: str


@lru_cache
def get_ec2_client(region: str):
    return boto3.client("ec2", region_name=region)


@lru_cache
def get_ssm_client(region: str):
    return boto3.client("ssm", region_name=region)


def _wg_udp_rule(port: int) -> dict:
    return {
        "IpProtocol": "udp",
        "FromPort": port,
        "ToPort": port,
        "IpRanges": [{"CidrIp": "0.0.0.0/0"}],
    }


def get_latest_ubuntu_ami(region: str) -> str:
    """Get the latest Ubuntu 24.04 AMI ID for a region via SSM, with describe_images fallback."""
    ssm_param = (
        "/aws/service/canonical/ubuntu/server/24.04/stable/current/amd64/hvm/ebs-gp3/ami-id"
    )
    try:
        ssm = get_ssm_client(region)
        response = ssm.get_parameter(Name=ssm_param)
        return response["Parameter"]["Value"]
    except (ClientError, KeyError):
        pass

    ec2 = get_ec2_client(region)
    response = ec2.describe_images(
        Owners=["099720109477"],  # Canonical
        Filters=[
            {
                "Name": "name",
                "Values": ["ubuntu/images/hvm-ssd-gp3/ubuntu-noble-24.04-amd64-server-*"],
            },
            {"Name": "state", "Values": ["available"]},
        ],
    )
    images = sorted(response["Images"], key=lambda x: x["CreationDate"], reverse=True)
    if not images:
        raise RuntimeError(f"No Ubuntu 24.04 AMI found in {region}")
    return images[0]["ImageId"]


def get_default_vpc_id(ec2_client) -> str:
    response = ec2_client.describe_vpcs(Filters=[{"Name": "isDefault", "Values": ["true"]}])
    vpcs = response.get("Vpcs", [])
    if not vpcs:
        raise RuntimeError("No default VPC found. Create one or specify a VPC.")
    return vpcs[0]["VpcId"]


def get_or_create_security_group(
    region: str, wg_port: int = 51820, group_name: str = "autowire_wg"
) -> str:
    """Create or reuse the autowire security group. Returns security group ID."""
    ec2 = get_ec2_client(region)
    vpc_id = get_default_vpc_id(ec2)

    try:
        response = ec2.describe_security_groups(
            Filters=[
                {"Name": "group-name", "Values": [group_name]},
                {"Name": "vpc-id", "Values": [vpc_id]},
            ]
        )
        groups = response.get("SecurityGroups", [])
        if groups:
            sg_id = groups[0]["GroupId"]
            _ensure_ingress_rules(ec2, sg_id, wg_port)
            return sg_id
    except ClientError:
        pass

    response = ec2.create_security_group(
        GroupName=group_name,
        Description="Autowire WireGuard VPN security group",
        VpcId=vpc_id,
    )
    sg_id = response["GroupId"]

    ec2.authorize_security_group_ingress(
        GroupId=sg_id,
        IpPermissions=[
            {
                "IpProtocol": "tcp",
                "FromPort": 22,
                "ToPort": 22,
                "IpRanges": [{"CidrIp": "0.0.0.0/0"}],
            },
            _wg_udp_rule(wg_port),
        ],
    )
    return sg_id


def _ensure_ingress_rules(ec2_client, sg_id: str, wg_port: int):
    """Add WireGuard port rule if it doesn't already exist."""
    try:
        ec2_client.authorize_security_group_ingress(
            GroupId=sg_id,
            IpPermissions=[_wg_udp_rule(wg_port)],
        )
    except ClientError as e:
        if e.response["Error"]["Code"] == "InvalidPermission.Duplicate":
            pass
        else:
            raise


def create_instance(
    region: str,
    key_name: str,
    instance_type: str,
    sg_id: str,
    ami_id: str | None = None,
) -> InstanceInfo:
    """Launch an EC2 instance for WireGuard."""
    if ami_id is None:
        ami_id = get_latest_ubuntu_ami(region)

    ec2 = get_ec2_client(region)
    response = ec2.run_instances(
        ImageId=ami_id,
        InstanceType=instance_type,
        KeyName=key_name,
        SecurityGroupIds=[sg_id],
        MinCount=1,
        MaxCount=1,
        TagSpecifications=[
            {
                "ResourceType": "instance",
                "Tags": [
                    {"Key": "Name", "Value": PROJECT_TAG},
                    {"Key": "Project", "Value": PROJECT_TAG},
                ],
            }
        ],
    )
    instance_id = response["Instances"][0]["InstanceId"]

    waiter = ec2.get_waiter("instance_running")
    waiter.wait(InstanceIds=[instance_id])

    desc = ec2.describe_instances(InstanceIds=[instance_id])
    instance = desc["Reservations"][0]["Instances"][0]
    public_ip = instance.get("PublicIpAddress")
    if not public_ip:
        raise RuntimeError(f"Instance {instance_id} has no public IP. Check your VPC config.")

    return InstanceInfo(instance_id=instance_id, public_ip=public_ip)


def get_instances(region: str) -> list[InstanceStatus]:
    """List running autowire instances in a region."""
    ec2 = get_ec2_client(region)
    paginator = ec2.get_paginator("describe_instances")
    pages = paginator.paginate(
        Filters=[
            {"Name": "tag:Project", "Values": [PROJECT_TAG]},
            {"Name": "instance-state-name", "Values": ["running"]},
        ]
    )
    instances = []
    for page in pages:
        for reservation in page.get("Reservations", []):
            for inst in reservation.get("Instances", []):
                instances.append(
                    InstanceStatus(
                        instance_id=inst["InstanceId"],
                        public_ip=inst.get("PublicIpAddress", "N/A"),
                        instance_type=inst.get("InstanceType", "N/A"),
                        launch_time=str(inst.get("LaunchTime", "N/A")),
                    )
                )
    return instances


def terminate_instance(region: str, instance_id: str) -> bool:
    """Terminate an EC2 instance. Returns True on success."""
    ec2 = get_ec2_client(region)
    ec2.terminate_instances(InstanceIds=[instance_id])
    return True


def create_keypair(region: str, key_name: str, save_dir: str | Path = ".") -> Path:
    """Create an EC2 keypair and save the .pem file. Returns path to the .pem file."""
    ec2 = get_ec2_client(region)
    save_dir = Path(save_dir)

    try:
        response = ec2.create_key_pair(KeyName=key_name)
    except ClientError as e:
        if e.response["Error"]["Code"] == "InvalidKeyPair.Duplicate":
            raise RuntimeError(f"Keypair '{key_name}' already exists in {region}") from e
        raise

    key_path = save_dir / f"{key_name}.pem"
    key_path.write_text(response["KeyMaterial"])
    key_path.chmod(0o400)

    return key_path


def delete_keypair(region: str, key_name: str) -> bool:
    """Delete a keypair from AWS. Returns True on success."""
    ec2 = get_ec2_client(region)
    ec2.delete_key_pair(KeyName=key_name)
    return True
