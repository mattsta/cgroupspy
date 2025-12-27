"""
Test fixtures for cgroupspy tests.

Provides mock cgroup v1 and v2 filesystems for testing on systems
without actual cgroups.
"""

import tempfile
from collections.abc import Generator
from pathlib import Path

import pytest


@pytest.fixture
def mock_cgroupv1() -> Generator[Path]:
    """
    Create mock cgroups v1 filesystem.

    Creates a temporary directory structure mimicking cgroups v1
    multi-hierarchy layout with common controllers and test data.

    Yields:
        Path to the mock cgroup root directory
    """
    with tempfile.TemporaryDirectory() as tmpdir:
        root = Path(tmpdir)

        # Create v1 controller directories
        controllers = {
            "memory": {
                "memory.limit_in_bytes": "1073741824\n",  # 1GB
                "memory.usage_in_bytes": "536870912\n",  # 512MB
                "memory.max_usage_in_bytes": "805306368\n",  # 768MB
                "memory.soft_limit_in_bytes": "536870912\n",
                "memory.stat": "cache 12345\nrss 67890\nmapped_file 11111\n",
                "memory.failcnt": "0\n",
                "memory.swappiness": "60\n",
            },
            "cpu": {
                "cpu.shares": "1024\n",
                "cpu.cfs_quota_us": "100000\n",
                "cpu.cfs_period_us": "100000\n",
                "cpu.stat": "nr_periods 10\nnr_throttled 2\nthrottled_time 50000\n",
            },
            "cpuset": {
                "cpuset.cpus": "0-3\n",
                "cpuset.mems": "0\n",
                "cpuset.cpu_exclusive": "0\n",
                "cpuset.mem_exclusive": "0\n",
            },
            "cpuacct": {
                "cpuacct.usage": "12345678901234\n",
                "cpuacct.stat": "user 1000\nsystem 500\n",
                "cpuacct.usage_percpu": "123456 234567 345678 456789\n",
            },
            "blkio": {
                "blkio.weight": "500\n",
                "blkio.throttle.read_bps_device": "8:0 1048576\n",
                "blkio.throttle.write_bps_device": "8:0 1048576\n",
            },
            "devices": {
                "devices.list": "c 1:3 rwm\nb 8:0 rwm\na *:* rwm\n",
            },
        }

        for controller, files in controllers.items():
            ctrl_dir = root / controller
            ctrl_dir.mkdir()

            # Create common files
            (ctrl_dir / "tasks").write_text("1234\n5678\n9012\n")
            (ctrl_dir / "cgroup.procs").write_text("1234\n5678\n")
            (ctrl_dir / "notify_on_release").write_text("0\n")

            # Create controller-specific files
            for filename, content in files.items():
                (ctrl_dir / filename).write_text(content)

            # Create a test subgroup
            subgroup = ctrl_dir / "testgroup"
            subgroup.mkdir()
            (subgroup / "tasks").write_text("")
            (subgroup / "cgroup.procs").write_text("")

            # Copy controller files to subgroup
            for filename in files:
                if filename.endswith((".list", ".stat", ".usage_percpu")):
                    continue  # Readonly files may have different values
                (subgroup / filename).write_text(files[filename])

        yield root


@pytest.fixture
def mock_cgroupv2() -> Generator[Path]:
    """
    Create mock cgroups v2 filesystem.

    Creates a temporary directory structure mimicking cgroups v2
    unified hierarchy with common controllers and test data.

    Yields:
        Path to the mock cgroup root directory
    """
    with tempfile.TemporaryDirectory() as tmpdir:
        root = Path(tmpdir)

        # Create v2 unified hierarchy marker
        (root / "cgroup.controllers").write_text("cpu memory io pids\n")
        (root / "cgroup.subtree_control").write_text("cpu memory\n")
        (root / "cgroup.procs").write_text("1234\n5678\n")
        (root / "cgroup.threads").write_text("1234\n5678\n")

        # CPU controller files
        (root / "cpu.max").write_text("100000 100000\n")  # quota period
        (root / "cpu.weight").write_text("100\n")
        (root / "cpu.weight.nice").write_text("0\n")
        (root / "cpu.stat").write_text(
            "usage_usec 12345678\nuser_usec 8000000\nsystem_usec 4345678\n"
        )
        (root / "cpu.pressure").write_text(
            "some avg10=0.00 avg60=0.00 avg300=0.00 total=0\n"
            "full avg10=0.00 avg60=0.00 avg300=0.00 total=0\n"
        )

        # Memory controller files
        (root / "memory.max").write_text("1073741824\n")  # 1GB
        (root / "memory.current").write_text("536870912\n")  # 512MB
        (root / "memory.high").write_text("805306368\n")  # 768MB
        (root / "memory.min").write_text("0\n")
        (root / "memory.low").write_text("0\n")
        (root / "memory.stat").write_text(
            "anon 12345\nfile 67890\nkernel_stack 1024\nslab 2048\n"
        )
        (root / "memory.pressure").write_text(
            "some avg10=0.00 avg60=0.00 avg300=0.00 total=0\n"
            "full avg10=0.00 avg60=0.00 avg300=0.00 total=0\n"
        )

        # Create a test subgroup
        subgroup = root / "testgroup"
        subgroup.mkdir()

        (subgroup / "cgroup.procs").write_text("")
        (subgroup / "cgroup.threads").write_text("")
        (subgroup / "cgroup.type").write_text("domain\n")

        # Controller files for subgroup
        (subgroup / "cpu.max").write_text("50000 100000\n")
        (subgroup / "cpu.weight").write_text("200\n")
        (subgroup / "memory.max").write_text("536870912\n")  # 512MB
        (subgroup / "memory.current").write_text("268435456\n")  # 256MB

        yield root


@pytest.fixture
def mock_vm_cgroup() -> Generator[Path]:
    """
    Create mock cgroup filesystem with libvirt VM structure.

    Creates a structure typical of libvirt/QEMU VMs for testing VMTree.

    Yields:
        Path to the mock cgroup root directory
    """
    with tempfile.TemporaryDirectory() as tmpdir:
        root = Path(tmpdir)

        vm_uuid = "1ce10f47-fb4e-4b6a-8ee6-ba34940cdda7"
        vm_name = f"{vm_uuid}.libvirt-qemu"

        for controller in ["cpu", "memory", "cpuset"]:
            ctrl_dir = root / controller
            ctrl_dir.mkdir()

            # Create machine.slice
            machine = ctrl_dir / "machine.slice"
            machine.mkdir()

            # Create VM cgroup
            vm_dir = machine / vm_name
            vm_dir.mkdir()

            # VM files
            (vm_dir / "tasks").write_text("3456\n7890\n")
            (vm_dir / "cgroup.procs").write_text("3456\n")

            if controller == "cpu":
                (vm_dir / "cpu.shares").write_text("1024\n")
            elif controller == "memory":
                (vm_dir / "memory.limit_in_bytes").write_text("4294967296\n")  # 4GB
                (vm_dir / "memory.usage_in_bytes").write_text("2147483648\n")  # 2GB
            elif controller == "cpuset":
                (vm_dir / "cpuset.cpus").write_text("0-7\n")
                (vm_dir / "cpuset.mems").write_text("0\n")

            # Create vcpu and emulator subgroups
            for subgroup_name in ["vcpu0", "vcpu1", "emulator"]:
                subgroup = vm_dir / subgroup_name
                subgroup.mkdir()
                (subgroup / "tasks").write_text("")
                (subgroup / "cgroup.procs").write_text("")

                if controller == "cpuset":
                    if subgroup_name.startswith("vcpu"):
                        (subgroup / "cpuset.cpus").write_text("0-3\n")
                    else:  # emulator
                        (subgroup / "cpuset.cpus").write_text("4-7\n")
                    (subgroup / "cpuset.mems").write_text("0\n")

        yield root


@pytest.fixture(params=["v1", "v2"])
def mock_cgroup_any_version(request, mock_cgroupv1, mock_cgroupv2) -> tuple[Path, int]:
    """
    Parametrized fixture that provides both v1 and v2 mock filesystems.

    Useful for testing code that should work on both versions.

    Returns:
        Tuple of (root_path, version_number)
    """
    if request.param == "v1":
        return (mock_cgroupv1, 1)
    else:
        return (mock_cgroupv2, 2)
