"""Endpoint Fleet Management Platform.

A portfolio project for a Senior Client Platform Engineer role: the
server-side logic of an endpoint-management platform — device enrollment
across macOS, Windows, Linux, Android and iOS/iPadOS; configuration
profiles (Wi-Fi, VPN, security controls); staged app deployment; OS
update / patch compliance; certificate issuance and rotation for Wi-Fi
and VPN; and a fleet compliance report. Partner-facing fleets are
scoped so a partner organisation only ever sees its own devices.

All devices, people, partners, apps and certificates here are synthetic
examples. Nothing here describes a real company's fleet, a real MDM
vendor (Jamf, JumpCloud, Hexnode, Iru or any other), or a real
deployment. This is a demo of the platform logic in plain Python,
standard library only, with no OS-specific code and no real device
management protocol.
"""

from .devices import Device, DeviceRegistry, SUPPORTED_PLATFORMS
from .profiles import ConfigProfile, ProfileStore
from .apps import AppDeployment, AppStore
from .patching import PatchPolicy, PatchTracker
from .certs import CertStore, Certificate
from .compliance import ComplianceChecker
from .sensor_quality import (
    ReleaseSignals,
    RepoHealth,
    SensorQualityStore,
)
from .edge_provisioning import (
    EdgeDevice,
    EdgeProvisioner,
    OSImage,
    HARDWARE_PLATFORMS,
)

__all__ = [
    "Device",
    "DeviceRegistry",
    "SUPPORTED_PLATFORMS",
    "ConfigProfile",
    "ProfileStore",
    "AppDeployment",
    "AppStore",
    "PatchPolicy",
    "PatchTracker",
    "CertStore",
    "ComplianceChecker",
    "ReleaseSignals",
    "RepoHealth",
    "SensorQualityStore",
    "EdgeDevice",
    "EdgeProvisioner",
    "OSImage",
    "HARDWARE_PLATFORMS",
]
