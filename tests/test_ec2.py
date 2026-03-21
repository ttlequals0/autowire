from unittest.mock import MagicMock, patch

import pytest
from botocore.exceptions import ClientError

from autowire.ec2 import (
    delete_security_group,
    get_instances,
    get_keypairs,
    get_latest_ubuntu_ami,
    get_or_create_security_group,
    get_security_groups,
    terminate_all_instances,
    terminate_instance,
)


@patch("autowire.ec2.get_ssm_client")
def test_get_latest_ubuntu_ami_ssm(mock_get_ssm):
    mock_ssm = MagicMock()
    mock_ssm.get_parameter.return_value = {"Parameter": {"Value": "ami-abc123"}}
    mock_get_ssm.return_value = mock_ssm

    result = get_latest_ubuntu_ami("us-east-1")
    assert result == "ami-abc123"
    mock_ssm.get_parameter.assert_called_once()


@patch("autowire.ec2.get_ec2_client")
@patch("autowire.ec2.get_ssm_client")
def test_get_latest_ubuntu_ami_fallback(mock_get_ssm, mock_get_ec2):
    mock_ssm = MagicMock()
    mock_ssm.get_parameter.side_effect = ClientError(
        {"Error": {"Code": "ParameterNotFound", "Message": "not found"}}, "GetParameter"
    )
    mock_get_ssm.return_value = mock_ssm

    mock_ec2 = MagicMock()
    mock_ec2.describe_images.return_value = {
        "Images": [
            {"ImageId": "ami-fallback1", "CreationDate": "2026-01-01T00:00:00Z"},
            {"ImageId": "ami-fallback2", "CreationDate": "2026-03-01T00:00:00Z"},
        ]
    }
    mock_get_ec2.return_value = mock_ec2

    result = get_latest_ubuntu_ami("us-east-1")
    assert result == "ami-fallback2"  # newest by creation date


@patch("autowire.ec2.get_ec2_client")
def test_get_or_create_security_group_existing(mock_get_ec2):
    mock_ec2 = MagicMock()
    mock_ec2.describe_vpcs.return_value = {"Vpcs": [{"VpcId": "vpc-123"}]}
    mock_ec2.describe_security_groups.return_value = {
        "SecurityGroups": [{"GroupId": "sg-existing"}]
    }
    mock_get_ec2.return_value = mock_ec2

    result = get_or_create_security_group("us-east-1", wg_port=51820)
    assert result == "sg-existing"
    mock_ec2.create_security_group.assert_not_called()


@patch("autowire.ec2.get_ec2_client")
def test_get_or_create_security_group_new(mock_get_ec2):
    mock_ec2 = MagicMock()
    mock_ec2.describe_vpcs.return_value = {"Vpcs": [{"VpcId": "vpc-123"}]}
    mock_ec2.describe_security_groups.return_value = {"SecurityGroups": []}
    mock_ec2.create_security_group.return_value = {"GroupId": "sg-new"}
    mock_get_ec2.return_value = mock_ec2

    result = get_or_create_security_group("us-east-1")
    assert result == "sg-new"
    mock_ec2.create_security_group.assert_called_once()
    mock_ec2.authorize_security_group_ingress.assert_called_once()


@patch("autowire.ec2.get_ec2_client")
def test_get_instances(mock_get_ec2):
    mock_ec2 = MagicMock()
    mock_paginator = MagicMock()
    mock_paginator.paginate.return_value = [
        {
            "Reservations": [
                {
                    "Instances": [
                        {
                            "InstanceId": "i-abc123",
                            "PublicIpAddress": "1.2.3.4",
                            "InstanceType": "t3.micro",
                            "LaunchTime": "2026-03-20T10:00:00Z",
                        }
                    ]
                }
            ]
        }
    ]
    mock_ec2.get_paginator.return_value = mock_paginator
    mock_get_ec2.return_value = mock_ec2

    result = get_instances("us-east-1")
    assert len(result) == 1
    assert result[0].instance_id == "i-abc123"
    assert result[0].public_ip == "1.2.3.4"


@patch("autowire.ec2.get_ec2_client")
def test_get_instances_empty(mock_get_ec2):
    mock_ec2 = MagicMock()
    mock_paginator = MagicMock()
    mock_paginator.paginate.return_value = [{"Reservations": []}]
    mock_ec2.get_paginator.return_value = mock_paginator
    mock_get_ec2.return_value = mock_ec2

    result = get_instances("us-east-1")
    assert result == []


@patch("autowire.ec2.get_ec2_client")
def test_terminate_instance(mock_get_ec2):
    mock_ec2 = MagicMock()
    mock_get_ec2.return_value = mock_ec2

    result = terminate_instance("us-east-1", "i-abc123")
    assert result is True
    mock_ec2.terminate_instances.assert_called_once_with(InstanceIds=["i-abc123"])


@patch("autowire.ec2.get_ec2_client")
def test_get_or_create_security_group_tags_on_create(mock_get_ec2):
    mock_ec2 = MagicMock()
    mock_ec2.describe_vpcs.return_value = {"Vpcs": [{"VpcId": "vpc-123"}]}
    mock_ec2.describe_security_groups.return_value = {"SecurityGroups": []}
    mock_ec2.create_security_group.return_value = {"GroupId": "sg-tagged"}
    mock_get_ec2.return_value = mock_ec2

    get_or_create_security_group("us-east-1")

    call_kwargs = mock_ec2.create_security_group.call_args[1]
    tag_spec = call_kwargs["TagSpecifications"][0]
    assert tag_spec["ResourceType"] == "security-group"
    tag_keys = {t["Key"] for t in tag_spec["Tags"]}
    assert "Project" in tag_keys
    assert "Name" in tag_keys


@patch("autowire.ec2.get_ec2_client")
def test_get_security_groups(mock_get_ec2):
    mock_ec2 = MagicMock()
    mock_ec2.describe_security_groups.return_value = {
        "SecurityGroups": [
            {"GroupId": "sg-111", "GroupName": "autowire_wg"},
        ]
    }
    mock_get_ec2.return_value = mock_ec2

    result = get_security_groups("us-east-1")
    assert len(result) == 1
    assert result[0]["GroupId"] == "sg-111"


@patch("autowire.ec2.get_ec2_client")
def test_get_keypairs(mock_get_ec2):
    mock_ec2 = MagicMock()
    mock_ec2.describe_key_pairs.return_value = {
        "KeyPairs": [
            {"KeyName": "us-east-1_vpnkey", "KeyPairId": "key-111"},
        ]
    }
    mock_get_ec2.return_value = mock_ec2

    result = get_keypairs("us-east-1")
    assert len(result) == 1
    assert result[0]["KeyName"] == "us-east-1_vpnkey"


@patch("autowire.ec2.get_ec2_client")
def test_terminate_all_instances(mock_get_ec2):
    mock_ec2 = MagicMock()
    mock_waiter = MagicMock()
    mock_ec2.get_waiter.return_value = mock_waiter
    mock_get_ec2.return_value = mock_ec2

    result = terminate_all_instances("us-east-1", ["i-111", "i-222"])
    assert result == ["i-111", "i-222"]
    mock_ec2.terminate_instances.assert_called_once_with(InstanceIds=["i-111", "i-222"])
    mock_waiter.wait.assert_called_once()


@patch("autowire.ec2.get_ec2_client")
def test_terminate_all_instances_empty(mock_get_ec2):
    mock_ec2 = MagicMock()
    mock_get_ec2.return_value = mock_ec2

    result = terminate_all_instances("us-east-1", [])
    assert result == []
    mock_ec2.terminate_instances.assert_not_called()


@patch("autowire.ec2.time.sleep")
@patch("autowire.ec2.get_ec2_client")
def test_delete_security_group_retries_on_dependency(mock_get_ec2, mock_sleep):
    mock_ec2 = MagicMock()
    dependency_error = ClientError(
        {"Error": {"Code": "DependencyViolation", "Message": "has a dependent object"}},
        "DeleteSecurityGroup",
    )
    mock_ec2.delete_security_group.side_effect = [dependency_error, None]
    mock_get_ec2.return_value = mock_ec2

    result = delete_security_group("us-east-1", "sg-123", retries=3, delay=1)
    assert result is True
    assert mock_ec2.delete_security_group.call_count == 2
    mock_sleep.assert_called_once_with(1)


@patch("autowire.ec2.time.sleep")
@patch("autowire.ec2.get_ec2_client")
def test_delete_security_group_raises_after_retries_exhausted(mock_get_ec2, mock_sleep):
    mock_ec2 = MagicMock()
    dependency_error = ClientError(
        {"Error": {"Code": "DependencyViolation", "Message": "has a dependent object"}},
        "DeleteSecurityGroup",
    )
    mock_ec2.delete_security_group.side_effect = dependency_error
    mock_get_ec2.return_value = mock_ec2

    with pytest.raises(ClientError):
        delete_security_group("us-east-1", "sg-123", retries=2, delay=1)
    assert mock_ec2.delete_security_group.call_count == 2
