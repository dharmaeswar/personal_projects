import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from iam_platform.eks_access import EKSAccess

ADMIN = "arn:aws:iam::100000000002:role/ClusterAdmin"
VIEWER = "arn:aws:iam::100000000002:user/eng-ana"


def test_add_and_list_entries():
    eks = EKSAccess()
    eks.add_entry("prod-eks", VIEWER, "STANDARD", ["AmazonEKSViewPolicy"],
                  namespaces=["comms"])
    entries = eks.entries_for_cluster("prod-eks")
    assert len(entries) == 1
    assert entries[0].namespaces == ["comms"]
    assert eks.cluster_admins("prod-eks") == []


def test_cluster_admins_detected():
    eks = EKSAccess()
    eks.add_entry("prod-eks", ADMIN, "STANDARD", ["AmazonEKSClusterAdminPolicy"])
    assert eks.cluster_admins("prod-eks") == [ADMIN]


def test_duplicate_entry_rejected():
    eks = EKSAccess()
    eks.add_entry("prod-eks", VIEWER, "STANDARD", ["AmazonEKSViewPolicy"])
    with pytest.raises(ValueError, match="already exists"):
        eks.add_entry("prod-eks", VIEWER, "STANDARD", ["AmazonEKSViewPolicy"])


def test_bad_arn_and_type_rejected():
    eks = EKSAccess()
    with pytest.raises(ValueError, match="not an IAM ARN"):
        eks.add_entry("prod-eks", "not-an-arn", "STANDARD", [])
    with pytest.raises(ValueError, match="unknown entry type"):
        eks.add_entry("prod-eks", VIEWER, "FARGATE", [])


def test_remove_entry():
    eks = EKSAccess()
    eks.add_entry("prod-eks", VIEWER, "STANDARD", ["AmazonEKSViewPolicy"])
    eks.remove_entry("prod-eks", VIEWER)
    assert eks.entries_for_cluster("prod-eks") == []
    with pytest.raises(ValueError, match="no access entry"):
        eks.remove_entry("prod-eks", VIEWER)


def test_irsa_association():
    eks = EKSAccess()
    assoc = eks.associate_irsa("prod-eks", "comms", "comms-api",
                               "arn:aws:iam::100000000002:role/comms-api")
    assert assoc.service_account == "comms-api"
    with pytest.raises(ValueError, match="already associated"):
        eks.associate_irsa("prod-eks", "comms", "comms-api",
                           "arn:aws:iam::100000000002:role/comms-api")
    with pytest.raises(ValueError, match="not an IAM role ARN"):
        eks.associate_irsa("prod-eks", "comms", "other", "bad-arn")
