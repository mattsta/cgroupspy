"""
Tests for cgroupspy.controllers module.

Comprehensive tests for all controller classes including validation,
security checks, v1/v2 compatibility, and bounds checking.
"""

from pathlib import Path

import pytest

from cgroupspy.controllers import (
    Controller,
    CpuController,
    CpuSetController,
    DevicesController,
    MemoryController,
)


class MockNode:
    """Mock Node for testing controllers."""

    def __init__(self, full_path: Path, cgroup_version: int = 1):
        from cgroupspy.nodes import Node

        self.full_path = full_path
        self.cgroup_version = cgroup_version
        self.name = str(full_path.name)
        self.parent: Node | None = None
        self.children: list[Node] = []
        self.controller_type: str | None = None
        self.controller: object | None = None


class TestControllerBase:
    """Tests for base Controller class."""

    def test_creation(self, tmp_path):
        """Test controller creation."""
        node = MockNode(tmp_path)
        controller = Controller(node)

        assert controller.node is node
        assert isinstance(controller._file_handles, dict)

    def test_version_property(self, tmp_path):
        """Test version property returns node version."""
        node_v1 = MockNode(tmp_path, cgroup_version=1)
        controller_v1 = Controller(node_v1)
        assert controller_v1.version == 1

        node_v2 = MockNode(tmp_path, cgroup_version=2)
        controller_v2 = Controller(node_v2)
        assert controller_v2.version == 2

    def test_version_is_cached(self, tmp_path):
        """Test version property caching."""
        node = MockNode(tmp_path, cgroup_version=1)
        controller = Controller(node)

        v1 = controller.version
        v2 = controller.version

        assert v1 == v2 == 1
        # Should use cached value
        assert controller._cached_version == 1

    def test_filepath_basic(self, tmp_path):
        """Test filepath returns correct path."""
        node = MockNode(tmp_path)
        controller = Controller(node)

        result = controller.filepath("test.file")

        assert result == tmp_path / "test.file"
        assert isinstance(result, Path)

    def test_filepath_caching(self, tmp_path):
        """Test filepath caches paths."""
        node = MockNode(tmp_path)
        controller = Controller(node)

        path1 = controller.filepath("test.file")
        path2 = controller.filepath("test.file")

        # Should return cached path
        assert path1 is path2
        assert "test.file" in controller._file_handles

    def test_filepath_path_traversal_prevention(self, tmp_path):
        """Test filepath prevents path traversal attacks."""
        node = MockNode(tmp_path)
        controller = Controller(node)

        # Should raise for .. paths
        with pytest.raises(ValueError, match="path traversal"):
            controller.filepath("../../../etc/passwd")

        with pytest.raises(ValueError, match="path traversal"):
            controller.filepath("subdir/../../etc/passwd")

    def test_filepath_absolute_path_prevention(self, tmp_path):
        """Test filepath prevents absolute paths."""
        node = MockNode(tmp_path)
        controller = Controller(node)

        with pytest.raises(ValueError, match="path traversal"):
            controller.filepath("/etc/passwd")

    def test_filepath_escape_detection(self, tmp_path):
        """Test filepath detects attempts to escape cgroup directory."""
        node = MockNode(tmp_path)
        controller = Controller(node)

        # Even sneaky attempts should be caught
        with pytest.raises(ValueError, match="path traversal"):
            controller.filepath("../outside")

    def test_get_property(self, tmp_path):
        """Test get_property reads file."""
        node = MockNode(tmp_path)
        controller = Controller(node)

        # Create test file
        test_file = tmp_path / "test.prop"
        test_file.write_text("test_value\n")

        result = controller.get_property("test.prop")

        assert result == "test_value"

    def test_set_property(self, tmp_path):
        """Test set_property writes file."""
        node = MockNode(tmp_path)
        controller = Controller(node)

        controller.set_property("test.prop", "new_value")

        # Verify file was written
        test_file = tmp_path / "test.prop"
        assert test_file.exists()
        assert test_file.read_text() == "new_value"

    def test_get_interface(self, tmp_path):
        """Test get_interface returns interface descriptor."""
        node = MockNode(tmp_path)
        controller = Controller(node)

        interface = controller.get_interface("tasks")

        assert interface is not None
        assert hasattr(interface, "filename")

    def test_get_interface_nonexistent(self, tmp_path):
        """Test get_interface returns None for invalid name."""
        node = MockNode(tmp_path)
        controller = Controller(node)

        result = controller.get_interface("nonexistent")

        assert result is None

    def test_list_interfaces(self, tmp_path):
        """Test list_interfaces returns all interfaces."""
        node = MockNode(tmp_path)
        controller = Controller(node)

        interfaces = controller.list_interfaces()

        assert isinstance(interfaces, dict)
        assert "tasks" in interfaces
        assert "procs" in interfaces


class TestCpuController:
    """Tests for CpuController."""

    def test_creation(self, tmp_path):
        """Test CpuController creation."""
        node = MockNode(tmp_path, cgroup_version=1)
        controller = CpuController(node)

        assert isinstance(controller, Controller)
        assert controller.version == 1

    def test_has_v1_interfaces(self, tmp_path):
        """Test v1 interface files exist."""
        assert hasattr(CpuController, "shares")
        assert hasattr(CpuController, "cfs_period_us")
        assert hasattr(CpuController, "cfs_quota_us")
        assert hasattr(CpuController, "stat")

    def test_has_v2_interfaces(self, tmp_path):
        """Test v2 interface files exist."""
        assert hasattr(CpuController, "weight")
        assert hasattr(CpuController, "weight_nice")
        assert hasattr(CpuController, "max")
        assert hasattr(CpuController, "pressure")

    def test_effective_shares_v1(self, tmp_path):
        """Test effective_shares for v1."""
        node = MockNode(tmp_path, cgroup_version=1)
        controller = CpuController(node)

        # Create file so descriptor can read it
        (tmp_path / "cpu.shares").write_text("2048\n")
        assert controller.effective_shares == 2048

    def test_effective_shares_v2(self, tmp_path):
        """Test effective_shares converts v2 weight."""
        node = MockNode(tmp_path, cgroup_version=2)
        controller = CpuController(node)

        # Create file with weight value
        (tmp_path / "cpu.weight").write_text("200\n")
        # weight 200 → shares 2048
        assert controller.effective_shares == 2048

    def test_effective_shares_v2_default(self, tmp_path):
        """Test effective_shares uses default for v2."""
        node = MockNode(tmp_path, cgroup_version=2)
        controller = CpuController(node)

        # Write -1 which IntegerFile converts to None
        (tmp_path / "cpu.weight").write_text("-1\n")
        # Default weight 100 → shares 1024
        assert controller.effective_shares == 1024

    def test_effective_shares_bounds_clamping(self, tmp_path):
        """Test effective_shares clamps to valid range."""
        node = MockNode(tmp_path, cgroup_version=1)
        controller = CpuController(node)

        # Test upper bound
        (tmp_path / "cpu.shares").write_text("999999\n")
        shares = controller.effective_shares
        assert shares <= controller.MAX_SHARES_V1

        # Test lower bound
        (tmp_path / "cpu.shares").write_text("1\n")
        shares = controller.effective_shares
        assert shares >= controller.MIN_SHARES_V1

    def test_set_shares_validated_valid(self, tmp_path):
        """Test set_shares_validated with valid value."""
        node = MockNode(tmp_path, cgroup_version=1)
        controller = CpuController(node)

        # Create shares file
        (tmp_path / "cpu.shares").write_text("1024\n")

        controller.set_shares_validated(2048)

        # Should have written to file
        assert (tmp_path / "cpu.shares").read_text() == "2048"

    def test_set_shares_validated_too_low(self, tmp_path):
        """Test set_shares_validated rejects values below minimum."""
        node = MockNode(tmp_path, cgroup_version=1)
        controller = CpuController(node)

        with pytest.raises(ValueError, match="must be between"):
            controller.set_shares_validated(1)  # Below MIN_SHARES_V1 (2)

    def test_set_shares_validated_too_high(self, tmp_path):
        """Test set_shares_validated rejects values above maximum."""
        node = MockNode(tmp_path, cgroup_version=1)
        controller = CpuController(node)

        with pytest.raises(ValueError, match="must be between"):
            controller.set_shares_validated(999999)  # Above MAX_SHARES_V1

    def test_set_shares_validated_v2_conversion(self, tmp_path):
        """Test set_shares_validated converts to weight for v2."""
        node = MockNode(tmp_path, cgroup_version=2)
        controller = CpuController(node)

        # Create weight file
        (tmp_path / "cpu.weight").write_text("100\n")

        controller.set_shares_validated(2048)

        # Should convert shares 2048 → weight 200
        assert (tmp_path / "cpu.weight").read_text() == "200"


class TestMemoryController:
    """Tests for MemoryController."""

    def test_creation(self, tmp_path):
        """Test MemoryController creation."""
        node = MockNode(tmp_path, cgroup_version=1)
        controller = MemoryController(node)

        assert isinstance(controller, Controller)

    def test_has_v1_interfaces(self, tmp_path):
        """Test v1 interface files exist."""
        assert hasattr(MemoryController, "limit_in_bytes")
        assert hasattr(MemoryController, "usage_in_bytes")
        assert hasattr(MemoryController, "soft_limit_in_bytes")
        assert hasattr(MemoryController, "stat")

    def test_has_v2_interfaces(self, tmp_path):
        """Test v2 interface files exist."""
        assert hasattr(MemoryController, "max_v2")
        assert hasattr(MemoryController, "current_v2")
        assert hasattr(MemoryController, "high_v2")
        assert hasattr(MemoryController, "low_v2")
        assert hasattr(MemoryController, "min_v2")
        assert hasattr(MemoryController, "pressure_v2")

    def test_effective_limit_v1(self, tmp_path):
        """Test effective_limit for v1."""
        node = MockNode(tmp_path, cgroup_version=1)
        controller = MemoryController(node)

        (tmp_path / "memory.limit_in_bytes").write_text("1073741824\n")
        assert controller.effective_limit == 1073741824

    def test_effective_limit_v2(self, tmp_path):
        """Test effective_limit for v2."""
        node = MockNode(tmp_path, cgroup_version=2)
        controller = MemoryController(node)

        (tmp_path / "memory.max").write_text("2147483648\n")
        assert controller.effective_limit == 2147483648

    def test_effective_usage_v1(self, tmp_path):
        """Test effective_usage for v1."""
        node = MockNode(tmp_path, cgroup_version=1)
        controller = MemoryController(node)

        (tmp_path / "memory.usage_in_bytes").write_text("536870912\n")
        assert controller.effective_usage == 536870912

    def test_effective_usage_v2(self, tmp_path):
        """Test effective_usage for v2."""
        node = MockNode(tmp_path, cgroup_version=2)
        controller = MemoryController(node)

        (tmp_path / "memory.current").write_text("268435456\n")
        assert controller.effective_usage == 268435456

    def test_effective_usage_defaults_to_zero(self, tmp_path):
        """Test effective_usage defaults to 0 if None."""
        node = MockNode(tmp_path, cgroup_version=1)
        controller = MemoryController(node)

        (tmp_path / "memory.usage_in_bytes").write_text("-1\n")
        assert controller.effective_usage == 0

    def test_set_limit_validated_valid(self, tmp_path):
        """Test set_limit_validated with valid value."""
        node = MockNode(tmp_path, cgroup_version=1)
        controller = MemoryController(node)

        (tmp_path / "memory.limit_in_bytes").write_text("0\n")

        # 1GB, page-aligned
        controller.set_limit_validated(1024 * 1024 * 1024)

        content = (tmp_path / "memory.limit_in_bytes").read_text()
        assert content == str(1024 * 1024 * 1024)

    def test_set_limit_validated_below_minimum(self, tmp_path):
        """Test set_limit_validated rejects values below minimum."""
        node = MockNode(tmp_path, cgroup_version=1)
        controller = MemoryController(node)

        with pytest.raises(ValueError, match="must be at least"):
            controller.set_limit_validated(1024)  # Below MIN_MEMORY_BYTES (4096)

    def test_set_limit_validated_not_page_aligned(self, tmp_path):
        """Test set_limit_validated warns for non-page-aligned values."""
        node = MockNode(tmp_path, cgroup_version=1)
        controller = MemoryController(node)

        (tmp_path / "memory.limit_in_bytes").write_text("0\n")

        # Not page-aligned (4097 instead of 4096)
        with pytest.warns(UserWarning, match="not page-aligned"):
            controller.set_limit_validated(4097)

    def test_validate_swappiness_valid(self, tmp_path):
        """Test validate_swappiness accepts valid range."""
        node = MockNode(tmp_path)
        controller = MemoryController(node)

        # Should not raise
        controller.validate_swappiness(0)
        controller.validate_swappiness(50)
        controller.validate_swappiness(100)

    def test_validate_swappiness_below_minimum(self, tmp_path):
        """Test validate_swappiness rejects negative values."""
        node = MockNode(tmp_path)
        controller = MemoryController(node)

        with pytest.raises(ValueError, match="must be between"):
            controller.validate_swappiness(-1)

    def test_validate_swappiness_above_maximum(self, tmp_path):
        """Test validate_swappiness rejects values > 100."""
        node = MockNode(tmp_path)
        controller = MemoryController(node)

        with pytest.raises(ValueError, match="must be between"):
            controller.validate_swappiness(101)


class TestCpuSetController:
    """Tests for CpuSetController."""

    def test_creation(self, tmp_path):
        """Test CpuSetController creation."""
        node = MockNode(tmp_path)
        controller = CpuSetController(node)

        assert isinstance(controller, Controller)

    def test_validate_cpu_set_valid(self, tmp_path):
        """Test validate_cpu_set accepts valid CPU IDs."""
        node = MockNode(tmp_path)
        controller = CpuSetController(node)

        # Should not raise
        controller.validate_cpu_set({0, 1, 2, 3})

    def test_validate_cpu_set_negative(self, tmp_path):
        """Test validate_cpu_set rejects negative CPU IDs."""
        node = MockNode(tmp_path)
        controller = CpuSetController(node)

        with pytest.raises(ValueError, match="must be non-negative"):
            controller.validate_cpu_set({0, 1, -1})

    def test_validate_cpu_set_warns_high_ids(self, tmp_path):
        """Test validate_cpu_set warns for IDs beyond system count."""
        node = MockNode(tmp_path)
        controller = CpuSetController(node)

        # Should warn (but not raise) for high CPU IDs
        with pytest.warns(UserWarning, match="system CPU count"):
            controller.validate_cpu_set({0, 1, 999})

    def test_validate_mem_set_valid(self, tmp_path):
        """Test validate_mem_set accepts valid memory node IDs."""
        node = MockNode(tmp_path)
        controller = CpuSetController(node)

        # Should not raise
        controller.validate_mem_set({0, 1})

    def test_validate_mem_set_negative(self, tmp_path):
        """Test validate_mem_set rejects negative IDs."""
        node = MockNode(tmp_path)
        controller = CpuSetController(node)

        with pytest.raises(ValueError, match="must be non-negative"):
            controller.validate_mem_set({0, -1})


class TestDevicesController:
    """Tests for DevicesController."""

    def test_v1_creation_no_warning(self, tmp_path):
        """Test DevicesController on v1 doesn't warn."""
        import warnings

        node = MockNode(tmp_path, cgroup_version=1)

        with warnings.catch_warnings(record=True) as warning_list:
            warnings.simplefilter("always")
            DevicesController(node)

        # No deprecation warnings
        device_warnings = [
            w for w in warning_list if issubclass(w.category, DeprecationWarning)
        ]
        assert len(device_warnings) == 0

    def test_v2_creation_warns(self, tmp_path):
        """Test DevicesController on v2 issues deprecation warning."""
        node = MockNode(tmp_path, cgroup_version=2)

        with pytest.warns(DeprecationWarning, match="v1 only"):
            DevicesController(node)


class TestControllerIntegration:
    """Integration tests for controllers."""

    def test_all_controllers_have_version(self, tmp_path):
        """Test all controllers have version property."""
        node_v1 = MockNode(tmp_path, cgroup_version=1)
        node_v2 = MockNode(tmp_path, cgroup_version=2)

        controllers = [
            Controller,
            CpuController,
            MemoryController,
            CpuSetController,
        ]

        for ControllerClass in controllers:
            ctrl_v1 = ControllerClass(node_v1)
            assert ctrl_v1.version == 1

            ctrl_v2 = ControllerClass(node_v2)
            assert ctrl_v2.version == 2


class TestSecurityValidation:
    """Security and validation tests for controllers."""

    def test_filepath_blocks_symlink_attacks(self, tmp_path):
        """Test filepath handles symlink attacks safely."""
        node = MockNode(tmp_path)
        controller = Controller(node)

        # Create symlink outside cgroup dir
        outside_dir = tmp_path.parent / "outside"
        outside_dir.mkdir(exist_ok=True)

        symlink = tmp_path / "evil_link"
        symlink.symlink_to(outside_dir)

        # Accessing through symlink should be detected
        # (resolve() in filepath() will catch this)
        with pytest.raises(ValueError, match="escape cgroup directory"):
            controller.filepath("evil_link")

    def test_cpu_shares_boundary_validation(self, tmp_path):
        """Test CPU shares boundaries are enforced."""
        node = MockNode(tmp_path, cgroup_version=1)
        controller = CpuController(node)

        # Exact bounds should work
        assert controller.MIN_SHARES_V1 == 2
        assert controller.MAX_SHARES_V1 == 262144

        # Just outside bounds should fail
        with pytest.raises(ValueError):
            controller.set_shares_validated(1)

        with pytest.raises(ValueError):
            controller.set_shares_validated(262145)

    def test_memory_minimum_enforced(self, tmp_path):
        """Test memory minimum (page size) is enforced."""
        node = MockNode(tmp_path, cgroup_version=1)
        controller = MemoryController(node)

        assert controller.MIN_MEMORY_BYTES == 4096

        with pytest.raises(ValueError):
            controller.set_limit_validated(2048)  # Below minimum

    def test_swappiness_bounds_enforced(self, tmp_path):
        """Test swappiness 0-100 range is enforced."""
        node = MockNode(tmp_path)
        controller = MemoryController(node)

        # Valid range
        controller.validate_swappiness(0)
        controller.validate_swappiness(100)

        # Out of range
        with pytest.raises(ValueError):
            controller.validate_swappiness(-1)

        with pytest.raises(ValueError):
            controller.validate_swappiness(101)


class TestControllerConstants:
    """Tests for controller validation constants."""

    def test_cpu_controller_constants(self):
        """Test CPU controller has correct constants."""
        assert CpuController.MIN_SHARES_V1 == 2
        assert CpuController.MAX_SHARES_V1 == 262144
        assert CpuController.DEFAULT_SHARES_V1 == 1024

        assert CpuController.MIN_WEIGHT_V2 == 1
        assert CpuController.MAX_WEIGHT_V2 == 10000
        assert CpuController.DEFAULT_WEIGHT_V2 == 100

    def test_memory_controller_constants(self):
        """Test Memory controller has correct constants."""
        assert MemoryController.MIN_MEMORY_BYTES == 4096
        assert MemoryController.PAGE_SIZE == 4096
        assert MemoryController.MIN_SWAPPINESS == 0
        assert MemoryController.MAX_SWAPPINESS == 100


class TestBlkIOController:
    """Tests for BlkIOController."""

    def test_creation(self, tmp_path):
        """Test BlkIOController creation."""
        from cgroupspy.controllers import BlkIOController

        node = MockNode(tmp_path, cgroup_version=1)
        controller = BlkIOController(node)

        assert isinstance(controller, Controller)

    def test_has_throttle_interfaces(self, tmp_path):
        """Test throttle interface files exist."""
        from cgroupspy.controllers import BlkIOController

        assert hasattr(BlkIOController, "throttle_read_bps_device")
        assert hasattr(BlkIOController, "throttle_write_bps_device")
        assert hasattr(BlkIOController, "throttle_read_iops_device")
        assert hasattr(BlkIOController, "throttle_write_iops_device")

    def test_has_weight_interface(self, tmp_path):
        """Test weight interface exists."""
        from cgroupspy.controllers import BlkIOController

        assert hasattr(BlkIOController, "weight")


class TestCpuAcctController:
    """Tests for CpuAcctController."""

    def test_creation(self, tmp_path):
        """Test CpuAcctController creation."""
        from cgroupspy.controllers import CpuAcctController

        node = MockNode(tmp_path, cgroup_version=1)
        controller = CpuAcctController(node)

        assert isinstance(controller, Controller)

    def test_has_stat_interface(self, tmp_path):
        """Test stat interface exists."""
        from cgroupspy.controllers import CpuAcctController

        assert hasattr(CpuAcctController, "acct_stat")
        assert hasattr(CpuAcctController, "usage")
        assert hasattr(CpuAcctController, "usage_percpu")


class TestNetClsController:
    """Tests for NetClsController."""

    def test_creation(self, tmp_path):
        """Test NetClsController creation."""
        from cgroupspy.controllers import NetClsController

        node = MockNode(tmp_path, cgroup_version=1)
        controller = NetClsController(node)

        assert isinstance(controller, Controller)

    def test_has_classid_interface(self, tmp_path):
        """Test classid interface exists."""
        from cgroupspy.controllers import NetClsController

        assert hasattr(NetClsController, "class_id")


class TestNetPrioController:
    """Tests for NetPrioController."""

    def test_creation(self, tmp_path):
        """Test NetPrioController creation."""
        from cgroupspy.controllers import NetPrioController

        node = MockNode(tmp_path, cgroup_version=1)
        controller = NetPrioController(node)

        assert isinstance(controller, Controller)

    def test_has_prioidx_interface(self, tmp_path):
        """Test prioidx interface exists."""
        from cgroupspy.controllers import NetPrioController

        assert hasattr(NetPrioController, "prioidx")
        assert hasattr(NetPrioController, "ifpriomap")


class TestCpuControllerAdvanced:
    """Advanced tests for CpuController."""

    def test_shares_to_weight_conversion(self, tmp_path):
        """Test shares to weight conversion formula."""
        node = MockNode(tmp_path, cgroup_version=2)
        controller = CpuController(node)

        # Test conversion formula: weight = shares / 10.24
        # shares 1024 -> weight 100 (default)
        # shares 2048 -> weight 200
        # shares 512 -> weight 50

        (tmp_path / "cpu.weight").write_text("100\n")
        assert controller.effective_shares == 1024  # 100 * 10.24

        (tmp_path / "cpu.weight").write_text("200\n")
        assert controller.effective_shares == 2048  # 200 * 10.24

        (tmp_path / "cpu.weight").write_text("50\n")
        assert controller.effective_shares == 512  # 50 * 10.24

    def test_weight_to_shares_conversion(self, tmp_path):
        """Test weight to shares conversion."""
        node = MockNode(tmp_path, cgroup_version=2)
        controller = CpuController(node)

        (tmp_path / "cpu.weight").write_text("100\n")

        # Set 1024 shares, should write weight 100
        controller.set_shares_validated(1024)
        assert (tmp_path / "cpu.weight").read_text() == "100"

        # Set 2048 shares, should write weight 200
        controller.set_shares_validated(2048)
        assert (tmp_path / "cpu.weight").read_text() == "200"

    def test_cfs_quota_us_read(self, tmp_path):
        """Test reading cfs_quota_us."""
        node = MockNode(tmp_path, cgroup_version=1)
        controller = CpuController(node)

        (tmp_path / "cpu.cfs_quota_us").write_text("50000\n")
        assert controller.cfs_quota_us == 50000

    def test_cfs_period_us_read(self, tmp_path):
        """Test reading cfs_period_us."""
        node = MockNode(tmp_path, cgroup_version=1)
        controller = CpuController(node)

        (tmp_path / "cpu.cfs_period_us").write_text("100000\n")
        assert controller.cfs_period_us == 100000


class TestMemoryControllerAdvanced:
    """Advanced tests for MemoryController."""

    def test_memory_limit_page_alignment(self, tmp_path):
        """Test memory limit page alignment."""
        node = MockNode(tmp_path, cgroup_version=1)
        controller = MemoryController(node)

        (tmp_path / "memory.limit_in_bytes").write_text("0\n")

        # Page-aligned values (4096 * n) should not warn
        controller.set_limit_validated(4096)
        controller.set_limit_validated(8192)
        controller.set_limit_validated(1048576)  # 1MB

    def test_memory_limit_mb_conversion(self, tmp_path):
        """Test memory limit in MB."""
        node = MockNode(tmp_path, cgroup_version=1)
        controller = MemoryController(node)

        (tmp_path / "memory.limit_in_bytes").write_text("0\n")

        # 1GB = 1024 * 1024 * 1024 bytes
        one_gb = 1024 * 1024 * 1024
        controller.set_limit_validated(one_gb)

        assert (tmp_path / "memory.limit_in_bytes").read_text() == str(one_gb)

    def test_effective_limit_none_handling(self, tmp_path):
        """Test effective_limit handles None."""
        node = MockNode(tmp_path, cgroup_version=1)
        controller = MemoryController(node)

        # -1 means unlimited (None)
        (tmp_path / "memory.limit_in_bytes").write_text("-1\n")
        assert controller.effective_limit is None

    def test_v2_memory_max_read(self, tmp_path):
        """Test reading memory.max in v2."""
        node = MockNode(tmp_path, cgroup_version=2)
        controller = MemoryController(node)

        (tmp_path / "memory.max").write_text("1073741824\n")
        assert controller.effective_limit == 1073741824

    def test_v2_memory_current_read(self, tmp_path):
        """Test reading memory.current in v2."""
        node = MockNode(tmp_path, cgroup_version=2)
        controller = MemoryController(node)

        (tmp_path / "memory.current").write_text("536870912\n")
        assert controller.effective_usage == 536870912


class TestCpuSetControllerAdvanced:
    """Advanced tests for CpuSetController."""

    def test_cpu_set_write(self, tmp_path):
        """Test writing CPU set."""
        node = MockNode(tmp_path, cgroup_version=1)
        controller = CpuSetController(node)

        (tmp_path / "cpuset.cpus").write_text("0-7\n")

        # Read current value
        assert controller.cpus == {0, 1, 2, 3, 4, 5, 6, 7}

        # Write new value
        controller.cpus = {0, 2, 4, 6}
        content = (tmp_path / "cpuset.cpus").read_text()
        assert "0" in content

    def test_memory_nodes_set(self, tmp_path):
        """Test memory node set."""
        node = MockNode(tmp_path, cgroup_version=1)
        controller = CpuSetController(node)

        (tmp_path / "cpuset.mems").write_text("0-1\n")
        assert controller.mems == {0, 1}

    def test_cpu_exclusive_flag(self, tmp_path):
        """Test cpu_exclusive flag."""
        node = MockNode(tmp_path, cgroup_version=1)
        controller = CpuSetController(node)

        (tmp_path / "cpuset.cpu_exclusive").write_text("0\n")
        assert controller.cpu_exclusive is False

        (tmp_path / "cpuset.cpu_exclusive").write_text("1\n")
        assert controller.cpu_exclusive is True


class TestControllerFileHandling:
    """Tests for controller file handling."""

    def test_get_property_strips_newlines(self, tmp_path):
        """Test get_property strips trailing newlines."""
        node = MockNode(tmp_path)
        controller = Controller(node)

        (tmp_path / "test.file").write_text("value\n\n\n")
        result = controller.get_property("test.file")
        assert result == "value"

    def test_get_property_nonexistent_file(self, tmp_path):
        """Test get_property with nonexistent file returns -1."""
        node = MockNode(tmp_path)
        controller = Controller(node)

        # get_property returns "-1" for nonexistent files
        # This is intentional so IntegerFile converts to None
        result = controller.get_property("nonexistent.file")
        assert result == "-1"

    def test_set_property_creates_file(self, tmp_path):
        """Test set_property creates file if needed."""
        node = MockNode(tmp_path)
        controller = Controller(node)

        controller.set_property("new.file", "value")
        assert (tmp_path / "new.file").exists()
        assert (tmp_path / "new.file").read_text() == "value"

    def test_filepath_with_subdirectory(self, tmp_path):
        """Test filepath allows subdirectory access."""
        node = MockNode(tmp_path)
        controller = Controller(node)

        # Create subdirectory
        subdir = tmp_path / "subdir"
        subdir.mkdir()

        # Should allow accessing files in subdirectories
        path = controller.filepath("subdir")
        assert path == tmp_path / "subdir"


class TestVersionSpecificBehavior:
    """Tests for version-specific controller behavior."""

    def test_cpu_v1_uses_shares(self, tmp_path):
        """Test CPU v1 uses shares file."""
        node = MockNode(tmp_path, cgroup_version=1)
        controller = CpuController(node)

        (tmp_path / "cpu.shares").write_text("1024\n")
        assert controller.effective_shares == 1024

    def test_cpu_v2_uses_weight(self, tmp_path):
        """Test CPU v2 uses weight file."""
        node = MockNode(tmp_path, cgroup_version=2)
        controller = CpuController(node)

        (tmp_path / "cpu.weight").write_text("100\n")
        assert controller.effective_shares == 1024

    def test_memory_v1_uses_limit_in_bytes(self, tmp_path):
        """Test Memory v1 uses limit_in_bytes file."""
        node = MockNode(tmp_path, cgroup_version=1)
        controller = MemoryController(node)

        (tmp_path / "memory.limit_in_bytes").write_text("1073741824\n")
        assert controller.effective_limit == 1073741824

    def test_memory_v2_uses_max(self, tmp_path):
        """Test Memory v2 uses max file."""
        node = MockNode(tmp_path, cgroup_version=2)
        controller = MemoryController(node)

        (tmp_path / "memory.max").write_text("2147483648\n")
        assert controller.effective_limit == 2147483648


class TestControllerEdgeCases:
    """Edge case tests for controllers."""

    def test_controller_version_caching(self, tmp_path):
        """Test controller version is cached."""
        node = MockNode(tmp_path, cgroup_version=1)
        controller = Controller(node)

        # First access
        v1 = controller.version
        # Change underlying value (shouldn't affect cached)
        node.cgroup_version = 2
        # Should still return cached value
        v2 = controller.version

        assert v1 == v2 == 1

    def test_filepath_cache_different_files(self, tmp_path):
        """Test filepath caches different files separately."""
        node = MockNode(tmp_path)
        controller = Controller(node)

        path1 = controller.filepath("file1.txt")
        path2 = controller.filepath("file2.txt")

        assert path1 != path2
        assert "file1.txt" in controller._file_handles
        assert "file2.txt" in controller._file_handles

    def test_cpu_shares_boundary_exact(self, tmp_path):
        """Test CPU shares at exact boundaries."""
        node = MockNode(tmp_path, cgroup_version=1)
        controller = CpuController(node)

        (tmp_path / "cpu.shares").write_text("1024\n")

        # Exact minimum
        controller.set_shares_validated(2)
        assert (tmp_path / "cpu.shares").read_text() == "2"

        # Exact maximum
        controller.set_shares_validated(262144)
        assert (tmp_path / "cpu.shares").read_text() == "262144"

    def test_memory_page_size_boundary(self, tmp_path):
        """Test memory at page size boundary."""
        node = MockNode(tmp_path, cgroup_version=1)
        controller = MemoryController(node)

        (tmp_path / "memory.limit_in_bytes").write_text("0\n")

        # Exact minimum (page size)
        controller.set_limit_validated(4096)
        assert (tmp_path / "memory.limit_in_bytes").read_text() == "4096"


class TestControllerInheritance:
    """Tests for controller inheritance chain."""

    def test_all_controllers_extend_base(self, tmp_path):
        """Test all controllers extend Controller."""
        from cgroupspy.controllers import (
            BlkIOController,
            CpuAcctController,
            NetClsController,
            NetPrioController,
        )

        node = MockNode(tmp_path)

        controllers = [
            Controller(node),
            CpuController(node),
            MemoryController(node),
            CpuSetController(node),
            BlkIOController(node),
            CpuAcctController(node),
            NetClsController(node),
            NetPrioController(node),
        ]

        for ctrl in controllers:
            assert hasattr(ctrl, "version")
            assert hasattr(ctrl, "filepath")
            assert hasattr(ctrl, "get_property")
            assert hasattr(ctrl, "set_property")

    def test_all_controllers_have_tasks_interface(self, tmp_path):
        """Test all controllers inherit tasks interface."""
        from cgroupspy.controllers import (
            BlkIOController,
            CpuAcctController,
            NetClsController,
            NetPrioController,
        )

        node = MockNode(tmp_path)

        controllers = [
            CpuController(node),
            MemoryController(node),
            CpuSetController(node),
            BlkIOController(node),
            CpuAcctController(node),
            NetClsController(node),
            NetPrioController(node),
        ]

        for ctrl in controllers:
            interfaces = ctrl.list_interfaces()
            assert "tasks" in interfaces
            assert "procs" in interfaces


class TestControllerListInterfaces:
    """Tests for list_interfaces method."""

    def test_cpu_controller_lists_all_interfaces(self, tmp_path):
        """Test CpuController lists all interfaces."""
        node = MockNode(tmp_path, cgroup_version=1)
        controller = CpuController(node)

        interfaces = controller.list_interfaces()

        assert "shares" in interfaces
        assert "cfs_period_us" in interfaces
        assert "cfs_quota_us" in interfaces
        assert "stat" in interfaces

    def test_memory_controller_lists_all_interfaces(self, tmp_path):
        """Test MemoryController lists all interfaces."""
        node = MockNode(tmp_path, cgroup_version=1)
        controller = MemoryController(node)

        interfaces = controller.list_interfaces()

        assert "limit_in_bytes" in interfaces
        assert "usage_in_bytes" in interfaces
        assert "stat" in interfaces

    def test_cpuset_controller_lists_all_interfaces(self, tmp_path):
        """Test CpuSetController lists all interfaces."""
        node = MockNode(tmp_path, cgroup_version=1)
        controller = CpuSetController(node)

        interfaces = controller.list_interfaces()

        assert "cpus" in interfaces
        assert "mems" in interfaces


class TestControllerErrorHandling:
    """Tests for controller get_content/get_property error handling."""

    def test_get_property_file_not_found(self, tmp_path):
        """Test get_property returns -1 for non-existent file."""
        node = MockNode(tmp_path, cgroup_version=1)
        controller = Controller(node)

        # File doesn't exist - should return "-1"
        result = controller.get_property("nonexistent_file")
        assert result == "-1"

    def test_get_property_permission_denied(self, tmp_path):
        """Test get_property returns -1 for permission denied."""
        from unittest.mock import patch

        node = MockNode(tmp_path, cgroup_version=1)
        controller = Controller(node)

        # Create file but mock read to raise PermissionError
        test_file = tmp_path / "test_file"
        test_file.write_text("content")

        with patch.object(
            Path, "read_text", side_effect=PermissionError("Access denied")
        ):
            result = controller.get_property("test_file")
            assert result == "-1"

    def test_get_property_success(self, tmp_path):
        """Test get_property returns content for existing file."""
        node = MockNode(tmp_path, cgroup_version=1)
        controller = Controller(node)

        # Create file with content
        test_file = tmp_path / "cpu.shares"
        test_file.write_text("1024\n")

        result = controller.get_property("cpu.shares")
        # get_property strips the content
        assert result.strip() == "1024"

    def test_get_content_for_nonexistent_interface(self, tmp_path):
        """Test get_content returns None for non-existent interface."""
        node = MockNode(tmp_path, cgroup_version=1)
        controller = Controller(node)

        result = controller.get_content("nonexistent_key")
        assert result is None

    def test_get_content_for_writeonly_interface(self, tmp_path):
        """Test get_content returns None for writeonly interface."""
        node = MockNode(tmp_path, cgroup_version=1)
        controller = DevicesController(node)

        # devices.allow is writeonly
        result = controller.get_content("allow")
        assert result is None

    def test_get_content_with_oserror_returns_none(self, tmp_path):
        """Test get_content returns None on OSError with specific errno."""
        import errno
        from unittest.mock import patch

        node = MockNode(tmp_path, cgroup_version=1)
        controller = CpuController(node)

        # Create file but mock get_property to raise OSError
        with patch.object(
            controller,
            "get_property",
            side_effect=OSError(errno.ENOENT, "File not found"),
        ):
            result = controller.get_content("shares")
            assert result is None

    def test_get_content_raises_on_unexpected_oserror(self, tmp_path):
        """Test get_content raises on unexpected OSError."""
        import errno
        from unittest.mock import patch

        node = MockNode(tmp_path, cgroup_version=1)
        controller = CpuController(node)

        # Mock get_property to raise unexpected OSError
        with (
            patch.object(
                controller,
                "get_property",
                side_effect=OSError(errno.EIO, "I/O error"),
            ),
            pytest.raises(OSError),
        ):
            controller.get_content("shares")

    def test_get_content_empty_file_returns_empty_string(self, tmp_path):
        """Test get_content returns empty string for empty file."""
        node = MockNode(tmp_path, cgroup_version=1)
        controller = CpuController(node)

        # Create empty file
        shares_file = tmp_path / "cpu.shares"
        shares_file.write_text("")

        result = controller.get_content("shares")
        assert result == ""

    def test_get_content_whitespace_only_returns_empty_string(self, tmp_path):
        """Test get_content returns empty string for whitespace-only file."""
        node = MockNode(tmp_path, cgroup_version=1)
        controller = CpuController(node)

        # Create whitespace-only file
        shares_file = tmp_path / "cpu.shares"
        shares_file.write_text("   \n  \t  \n")

        result = controller.get_content("shares")
        assert result == ""

    def test_set_property_writes_value(self, tmp_path):
        """Test set_property writes value to file."""
        node = MockNode(tmp_path, cgroup_version=1)
        controller = Controller(node)

        # Create file first (in real cgroup, kernel creates this)
        test_file = tmp_path / "cpu.shares"
        test_file.write_text("")

        result = controller.set_property("cpu.shares", "2048")

        assert result == 4  # Length of "2048"
        assert test_file.read_text() == "2048"

    def test_filepath_constructs_correct_path(self, tmp_path):
        """Test filepath constructs correct absolute path."""
        node = MockNode(tmp_path, cgroup_version=1)
        controller = Controller(node)

        path = controller.filepath("cpu.shares")

        assert path == tmp_path / "cpu.shares"

    def test_get_property_permission_error_errno(self, tmp_path):
        """Test get_property handles EACCES error."""
        import errno
        from unittest.mock import patch

        node = MockNode(tmp_path, cgroup_version=1)
        controller = Controller(node)

        test_file = tmp_path / "cpu.shares"
        test_file.write_text("1024")

        # Mock Path.read_text to raise OSError with EACCES
        error = OSError(errno.EACCES, "Permission denied")
        with patch.object(Path, "read_text", side_effect=error):
            result = controller.get_property("cpu.shares")
            assert result == "-1"


class TestControllerInterfaceLookup:
    """Tests for controller interface lookup."""

    def test_get_interface_returns_correct_interface(self, tmp_path):
        """Test get_interface returns correct interface for key."""
        node = MockNode(tmp_path, cgroup_version=1)
        controller = CpuController(node)

        interface = controller.get_interface("shares")

        assert interface is not None
        assert interface.filename == "cpu.shares"

    def test_get_interface_returns_none_for_unknown(self, tmp_path):
        """Test get_interface returns None for unknown key."""
        node = MockNode(tmp_path, cgroup_version=1)
        controller = CpuController(node)

        interface = controller.get_interface("nonexistent_key")

        assert interface is None

    def test_list_interfaces_returns_all_interfaces(self, tmp_path):
        """Test list_interfaces returns all defined interfaces."""
        node = MockNode(tmp_path, cgroup_version=1)
        controller = CpuController(node)

        interfaces = controller.list_interfaces()

        # CPU controller should have these interfaces
        assert "shares" in interfaces
        assert "cfs_period_us" in interfaces
        assert "cfs_quota_us" in interfaces
        assert "stat" in interfaces

    def test_interface_exists_for_known_key(self, tmp_path):
        """Test get_interface returns interface for existing key."""
        node = MockNode(tmp_path, cgroup_version=1)
        controller = MemoryController(node)

        # get_interface returns the interface if it exists
        assert controller.get_interface("limit_in_bytes") is not None
        assert controller.get_interface("usage_in_bytes") is not None

    def test_interface_not_exists_for_unknown_key(self, tmp_path):
        """Test get_interface returns None for non-existent interface."""
        node = MockNode(tmp_path, cgroup_version=1)
        controller = MemoryController(node)

        assert controller.get_interface("nonexistent") is None


class TestControllerBaseClassInterfaceLookup:
    """Tests for getting interfaces from base Controller class."""

    def test_get_interface_from_controller_base(self, tmp_path):
        """Test get_interface checks Controller.__dict__ for interfaces."""
        node = MockNode(tmp_path, cgroup_version=1)
        controller = CpuController(node)

        # 'tasks' interface is defined in base Controller class
        interface = controller.get_interface("tasks")

        assert interface is not None

    def test_get_interface_returns_none_for_non_interface_attribute(self, tmp_path):
        """Test get_interface returns None for non-interface attributes."""
        node = MockNode(tmp_path, cgroup_version=1)
        controller = MemoryController(node)

        # These are regular attributes, not interfaces
        assert controller.get_interface("MIN_MEMORY_BYTES") is None
        assert controller.get_interface("PAGE_SIZE") is None


class TestControllerSanitizeGet:
    """Tests for controller get_content calling sanitize_get."""

    def test_get_content_calls_sanitize_get(self, tmp_path):
        """Test get_content parses content via sanitize_get."""
        node = MockNode(tmp_path, cgroup_version=1)
        controller = CpuController(node)

        # Create cpu.shares file
        shares_file = tmp_path / "cpu.shares"
        shares_file.write_text("2048\n")

        result = controller.get_content("shares")

        # Should be an integer after sanitize_get
        assert result == 2048
        assert isinstance(result, int)

    def test_get_content_parses_stat_file(self, tmp_path):
        """Test get_content parses stat file correctly."""
        node = MockNode(tmp_path, cgroup_version=1)
        controller = CpuController(node)

        # Create cpu.stat file
        stat_file = tmp_path / "cpu.stat"
        stat_file.write_text("nr_periods 100\nnr_throttled 10\nthrottled_time 5000\n")

        result = controller.get_content("stat")

        # Should be a dict after sanitize_get
        assert isinstance(result, dict)
        assert "nr_periods" in result


class TestCpuSetValidation:
    """Tests for CpuSetController validation edge cases."""

    def test_validate_cpu_set_exception_handling(self, tmp_path):
        """Test validate_cpu_set handles exceptions gracefully."""
        from unittest.mock import patch

        node = MockNode(tmp_path, cgroup_version=1)
        controller = CpuSetController(node)

        # Mock os.cpu_count to raise an exception
        with patch("os.cpu_count", side_effect=OSError("Not supported")):
            # Should not raise - exception is caught
            controller.validate_cpu_set({0, 1, 2, 3})

    def test_validate_cpu_set_with_import_error(self, tmp_path):
        """Test validate_cpu_set handles import errors gracefully."""
        from unittest.mock import patch

        node = MockNode(tmp_path, cgroup_version=1)
        controller = CpuSetController(node)

        # Mock cpu_count to raise RuntimeError
        with patch("os.cpu_count", side_effect=RuntimeError("Unexpected error")):
            # Should not raise - exception is caught
            controller.validate_cpu_set({0, 1, 2, 3})


class TestMemoryControllerEffectiveLimit:
    """Tests for MemoryController effective_limit edge cases."""

    def test_effective_limit_v2_returns_none_for_non_int(self, tmp_path):
        """Test effective_limit returns None for unexpected v2 values."""
        from unittest.mock import PropertyMock, patch

        node = MockNode(tmp_path, cgroup_version=2)
        controller = MemoryController(node)

        # Mock max_v2 to return a non-int/None value
        with patch.object(
            MemoryController, "max_v2", new_callable=PropertyMock, return_value="max"
        ):
            result = controller.effective_limit

        # Should return None for string "max"
        assert result is None

    def test_effective_limit_v1_returns_none_for_non_int(self, tmp_path):
        """Test effective_limit returns None for unexpected v1 values."""
        from unittest.mock import PropertyMock, patch

        node = MockNode(tmp_path, cgroup_version=1)
        controller = MemoryController(node)

        # Mock limit_in_bytes to return a non-int/None value
        with patch.object(
            MemoryController,
            "limit_in_bytes",
            new_callable=PropertyMock,
            return_value="invalid",
        ):
            result = controller.effective_limit

        assert result is None


class TestMemoryControllerV2:
    """Tests for MemoryController v2-specific functionality."""

    def test_set_limit_validated_v2(self, tmp_path):
        """Test set_limit_validated uses max_v2 for v2."""
        node = MockNode(tmp_path, cgroup_version=2)
        controller = MemoryController(node)

        # Create the file
        max_file = tmp_path / "memory.max"
        max_file.write_text("0\n")

        # Set limit - should use max_v2 for v2
        controller.set_limit_validated(1073741824)  # 1GB

        # Check the file was written
        content = max_file.read_text()
        assert "1073741824" in content

    def test_effective_usage_v2(self, tmp_path):
        """Test effective_usage uses current_v2 for v2."""
        node = MockNode(tmp_path, cgroup_version=2)
        controller = MemoryController(node)

        # Create the file
        current_file = tmp_path / "memory.current"
        current_file.write_text("536870912\n")

        result = controller.effective_usage

        assert result == 536870912

    def test_effective_usage_v2_returns_zero_for_none(self, tmp_path):
        """Test effective_usage returns 0 when current is None."""
        from unittest.mock import PropertyMock, patch

        node = MockNode(tmp_path, cgroup_version=2)
        controller = MemoryController(node)

        with patch.object(
            MemoryController, "current_v2", new_callable=PropertyMock, return_value=None
        ):
            result = controller.effective_usage

        assert result == 0

    def test_effective_limit_v2(self, tmp_path):
        """Test effective_limit uses max_v2 for v2."""
        node = MockNode(tmp_path, cgroup_version=2)
        controller = MemoryController(node)

        # Create the file
        max_file = tmp_path / "memory.max"
        max_file.write_text("1073741824\n")

        result = controller.effective_limit

        assert result == 1073741824
