"""
Pytest configuration and fixture discovery.

Imports fixtures from fixtures.py to make them available to all tests.
"""

from cgroupspy.test.fixtures import (
    mock_cgroup_any_version,
    mock_cgroupv1,
    mock_cgroupv2,
    mock_vm_cgroup,
)

__all__ = [
    "mock_cgroupv1",
    "mock_cgroupv2",
    "mock_vm_cgroup",
    "mock_cgroup_any_version",
]
