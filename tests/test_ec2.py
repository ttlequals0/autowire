from unittest.mock import MagicMock, patch

from autowire.ec2 import (
    get_instances,
    get_latest_ubuntu_ami,
    get_or_create_security_group,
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
    from botocore.exceptions import ClientError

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
