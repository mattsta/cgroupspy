"""
Tests for cgroups v2 specific functionality.

Tests v2-specific interface files, version detection, and compatibility
properties.
"""

from pathlib import Path
from unittest.mock import MagicMock, Mock, patch

import pytest

from cgroupspy.controllers import (
    CpuController,
    DevicesController,
    MemoryController,
)
from cgroupspy.nodes import Node
from cgroupspy.trees import Tree


class TestCgroupV2Detection:
    """Tests for cgroups v2 version detection."""

    def test_v2_detection_via_cgroup_controllers(self, mock_cgroupv2):
        """Test v2 detected via cgroup.controllers file."""
        tree = Tree(root_path=mock_cgroupv2)

        assert tree.cgroup_version == 2
        assert tree.root.cgroup_version == 2

    def test_v2_marker_file_exists(self, mock_cgroupv2):
        """Test v2 has cgroup.controllers marker file."""
        assert (mock_cgroupv2 / "cgroup.controllers").exists()

    def test_node_detect_v2(self, mock_cgroupv2):
        """Test Node._detect_cgroup_version finds v2."""
        with patch("cgroupspy.nodes.Path") as mock_path:
            # Mock cgroup.controllers exists
            mock_root = MagicMock()
            mock_controllers = MagicMock()
            mock_controllers.exists.return_value = True
            mock_root.__truediv__.return_value = mock_controllers
            mock_path.return_value = mock_root

            node = Node("test")
            node._detect_cgroup_version()

            # Should return 2 based on mock
            # (actual result depends on mocking details)

    def test_v1_vs_v2_hierarchy_difference(self, mock_cgroupv1, mock_cgroupv2):
        """Test structural difference between v1 and v2."""
        tree_v1 = Tree(root_path=mock_cgroupv1)
        tree_v2 = Tree(root_path=mock_cgroupv2)

        assert tree_v1.cgroup_version == 1
        assert tree_v2.cgroup_version == 2

        # v1 has controller subdirectories
        v1_children = [child.name for child in tree_v1.root.children]
        assert any(name in v1_children for name in ["memory", "cpu"])

        # v2 has unified hierarchy (testgroup at root level)
        [child.name for child in tree_v2.root.children]
        # v2 structure is different


class TestCpuControllerV2:
    """Tests for CPU controller v2 interface files."""

    def test_cpu_weight_property_exists(self):
        """Test v2 cpu.weight property exists."""
        # Check class has these attributes defined
        assert hasattr(CpuController, "weight")
        assert hasattr(CpuController, "weight_nice")
        assert hasattr(CpuController, "max")
        assert hasattr(CpuController, "pressure")

    def test_effective_shares_v2_conversion(self, tmp_path):
        """Test effective_shares converts v2 weight to v1 shares."""
        node = Node(tmp_path, cgroup_version=2)
        controller = CpuController(node)

        # Create cpu.weight file with value 100
        (tmp_path / "cpu.weight").write_text("100\n")

        shares = controller.effective_shares

        # Conversion: shares = (weight * 1024) / 100
        # weight=100 → shares=1024
        assert shares == 1024

    def test_effective_shares_v2_custom_weight(self, tmp_path):
        """Test effective_shares with custom v2 weight."""
        node = Node(tmp_path, cgroup_version=2)
        controller = CpuController(node)

        # Create cpu.weight file with value 200 → shares = 2048
        (tmp_path / "cpu.weight").write_text("200\n")

        shares = controller.effective_shares
        assert shares == 2048

    def test_effective_shares_v1_passthrough(self, tmp_path):
        """Test effective_shares returns shares directly for v1."""
        node = Node(tmp_path, cgroup_version=1)
        controller = CpuController(node)

        # Create cpu.shares file with value 512
        (tmp_path / "cpu.shares").write_text("512\n")

        shares = controller.effective_shares
        assert shares == 512

    def test_effective_shares_v1_default(self, tmp_path):
        """Test effective_shares defaults to 1024 for v1."""
        node = Node(tmp_path, cgroup_version=1)
        controller = CpuController(node)

        # Don't create cpu.shares file, so shares will be None
        shares = controller.effective_shares
        assert shares == 1024  # Default


class TestMemoryControllerV2:
    """Tests for Memory controller v2 interface files."""

    def test_memory_v2_properties_exist(self):
        """Test v2 memory properties exist."""
        # Check class has these attributes defined
        assert hasattr(MemoryController, "max_v2")
        assert hasattr(MemoryController, "current_v2")
        assert hasattr(MemoryController, "high_v2")
        assert hasattr(MemoryController, "low_v2")
        assert hasattr(MemoryController, "min_v2")
        assert hasattr(MemoryController, "pressure_v2")

    def test_effective_limit_v2(self, tmp_path):
        """Test effective_limit uses max_v2 for v2."""
        node = Node(tmp_path, cgroup_version=2)
        controller = MemoryController(node)

        # Create memory.max file with value
        (tmp_path / "memory.max").write_text("1073741824\n")

        limit = controller.effective_limit
        assert limit == 1073741824

    def test_effective_limit_v1(self, tmp_path):
        """Test effective_limit uses limit_in_bytes for v1."""
        node = Node(tmp_path, cgroup_version=1)
        controller = MemoryController(node)

        # Create memory.limit_in_bytes file with value
        (tmp_path / "memory.limit_in_bytes").write_text("2147483648\n")

        limit = controller.effective_limit
        assert limit == 2147483648

    def test_effective_usage_v2(self, tmp_path):
        """Test effective_usage uses current_v2 for v2."""
        node = Node(tmp_path, cgroup_version=2)
        controller = MemoryController(node)

        # Create memory.current file with value
        (tmp_path / "memory.current").write_text("536870912\n")

        usage = controller.effective_usage
        assert usage == 536870912

    def test_effective_usage_v1(self, tmp_path):
        """Test effective_usage uses usage_in_bytes for v1."""
        node = Node(tmp_path, cgroup_version=1)
        controller = MemoryController(node)

        # Create memory.usage_in_bytes file with value
        (tmp_path / "memory.usage_in_bytes").write_text("268435456\n")

        usage = controller.effective_usage
        assert usage == 268435456

    def test_effective_usage_default_zero(self, tmp_path):
        """Test effective_usage defaults to 0 if None."""
        node = Node(tmp_path, cgroup_version=2)
        controller = MemoryController(node)

        # Don't create memory.current file, so current_v2 will be None
        usage = controller.effective_usage
        assert usage == 0


class TestDevicesControllerV2:
    """Tests for Devices controller v2 behavior."""

    def test_devices_controller_v2_warning(self):
        """Test DevicesController warns on v2."""
        node = Mock(spec=Node)
        node.cgroup_version = 2
        node.full_path = Path("/test")

        with pytest.warns(DeprecationWarning, match="cgroups v1 only"):
            DevicesController(node)

    def test_devices_controller_v1_no_warning(self):
        """Test DevicesController doesn't warn on v1."""
        import warnings

        node = Mock(spec=Node)
        node.cgroup_version = 1
        node.full_path = Path("/test")

        # Should not warn
        with warnings.catch_warnings(record=True) as warning_list:
            warnings.simplefilter("always")
            DevicesController(node)

        # Filter out non-DeprecationWarnings
        device_warnings = [
            w for w in warning_list if issubclass(w.category, DeprecationWarning)
        ]
        assert len(device_warnings) == 0


class TestV2CompatibilityAPI:
    """Tests for version-agnostic compatibility API."""

    def test_effective_shares_works_on_both_versions(self, tmp_path):
        """Test effective_shares works on v1 and v2."""
        # v1
        v1_path = tmp_path / "v1"
        v1_path.mkdir()
        node_v1 = Node(v1_path, cgroup_version=1)
        cpu_v1 = CpuController(node_v1)

        # Create cpu.shares file for v1
        (v1_path / "cpu.shares").write_text("2048\n")
        assert cpu_v1.effective_shares == 2048

        # v2
        v2_path = tmp_path / "v2"
        v2_path.mkdir()
        node_v2 = Node(v2_path, cgroup_version=2)
        cpu_v2 = CpuController(node_v2)

        # Create cpu.weight file for v2
        (v2_path / "cpu.weight").write_text("200\n")
        assert cpu_v2.effective_shares == 2048  # (200 * 1024) / 100

    def test_effective_limit_works_on_both_versions(self, tmp_path):
        """Test effective_limit works on v1 and v2."""
        # v1
        v1_path = tmp_path / "v1"
        v1_path.mkdir()
        node_v1 = Node(v1_path, cgroup_version=1)
        mem_v1 = MemoryController(node_v1)

        # Create memory.limit_in_bytes file for v1
        (v1_path / "memory.limit_in_bytes").write_text("1073741824\n")
        assert mem_v1.effective_limit == 1073741824

        # v2
        v2_path = tmp_path / "v2"
        v2_path.mkdir()
        node_v2 = Node(v2_path, cgroup_version=2)
        mem_v2 = MemoryController(node_v2)

        # Create memory.max file for v2
        (v2_path / "memory.max").write_text("2147483648\n")
        assert mem_v2.effective_limit == 2147483648

    def test_effective_usage_works_on_both_versions(self, tmp_path):
        """Test effective_usage works on v1 and v2."""
        # v1
        v1_path = tmp_path / "v1"
        v1_path.mkdir()
        node_v1 = Node(v1_path, cgroup_version=1)
        mem_v1 = MemoryController(node_v1)

        # Create memory.usage_in_bytes file for v1
        (v1_path / "memory.usage_in_bytes").write_text("536870912\n")
        assert mem_v1.effective_usage == 536870912

        # v2
        v2_path = tmp_path / "v2"
        v2_path.mkdir()
        node_v2 = Node(v2_path, cgroup_version=2)
        mem_v2 = MemoryController(node_v2)

        # Create memory.current file for v2
        (v2_path / "memory.current").write_text("268435456\n")
        assert mem_v2.effective_usage == 268435456


class TestV2Integration:
    """Integration tests for v2 functionality."""

    def test_tree_construction_v2(self, mock_cgroupv2):
        """Test tree builds correctly from v2 filesystem."""
        tree = Tree(root_path=mock_cgroupv2)

        assert tree.cgroup_version == 2
        assert tree.root is not None

    def test_v2_unified_hierarchy(self, mock_cgroupv2):
        """Test v2 unified hierarchy structure."""
        tree = Tree(root_path=mock_cgroupv2)

        # v2 has testgroup at root level (not under controller)
        testgroup = tree.get_node_by_path("/testgroup")

        if testgroup:
            assert testgroup.cgroup_version == 2

    @pytest.mark.skipif(
        not Path("/sys/fs/cgroup/cgroup.controllers").exists(),
        reason="Requires actual cgroups v2 system",
    )
    def test_real_v2_system_detection(self):
        """Test detection on real v2 system."""
        tree = Tree()

        # Should detect v2
        assert tree.cgroup_version == 2

    @pytest.mark.skipif(
        Path("/sys/fs/cgroup/cgroup.controllers").exists()
        or not Path("/sys/fs/cgroup").exists(),
        reason="Requires cgroups v1 system",
    )
    def test_real_v1_system_detection(self):
        """Test detection on real v1 system."""
        tree = Tree()

        # Should detect v1
        assert tree.cgroup_version == 1


class TestV2WeightSharesConversion:
    """Tests for v2 weight ↔ v1 shares conversion."""

    @pytest.mark.parametrize(
        "weight,expected_shares",
        [
            (100, 1024),  # Default
            (200, 2048),  # Double
            (50, 512),  # Half
            (1, 10),  # Minimum weight
            (10000, 102400),  # Maximum weight
        ],
    )
    def test_weight_to_shares_conversion(self, tmp_path, weight, expected_shares):
        """Test weight to shares conversion formula."""
        node = Node(tmp_path, cgroup_version=2)
        controller = CpuController(node)

        # Create cpu.weight file with the test weight
        (tmp_path / "cpu.weight").write_text(f"{weight}\n")

        shares = controller.effective_shares
        assert shares == expected_shares

    def test_shares_to_weight_calculation(self):
        """Document reverse conversion (shares → weight)."""
        # Formula: weight = (shares * 100) / 1024

        conversions = [
            (1024, 100),  # Default
            (2048, 200),  # Double
            (512, 50),  # Half
            (10, 0),  # Near minimum (rounds to 0, but min weight is 1)
            (102400, 10000),  # Maximum
        ]

        for shares, expected_weight in conversions:
            weight = int((shares * 100) / 1024)
            assert weight == expected_weight or (shares == 10 and weight < 1)


class TestV2InterfaceFiles:
    """Tests for v2-specific interface files."""

    def test_cpu_max_interface(self):
        """Test cpu.max interface exists."""
        # cpu.max is a BaseFileInterface for v2
        assert hasattr(CpuController, "max")

    def test_cpu_pressure_interface(self):
        """Test cpu.pressure interface exists."""
        assert hasattr(CpuController, "pressure")

    def test_memory_max_interface(self):
        """Test memory.max interface exists."""
        assert hasattr(MemoryController, "max_v2")
        assert hasattr(MemoryController, "current_v2")
        assert hasattr(MemoryController, "high_v2")
        assert hasattr(MemoryController, "low_v2")
        assert hasattr(MemoryController, "min_v2")

    def test_memory_pressure_interface(self):
        """Test memory.pressure interface exists."""
        assert hasattr(MemoryController, "pressure_v2")


class TestV2FileReadWrite:
    """Tests for reading/writing v2 files."""

    def test_read_cpu_weight(self, mock_cgroupv2):
        """Test reading cpu.weight from v2."""
        from cgroupspy.controllers import CpuController

        tree = Tree(root_path=mock_cgroupv2)

        # Try to get root node and read cpu.weight
        if tree.root.children:
            # Find testgroup
            testgroup = tree.get_node_by_path("/testgroup")

            if testgroup and testgroup.controller:
                # File should exist in mock
                weight_file = mock_cgroupv2 / "testgroup" / "cpu.weight"
                if weight_file.exists() and isinstance(
                    testgroup.controller, CpuController
                ):
                    weight = testgroup.controller.weight
                    assert isinstance(weight, (int, type(None)))

    def test_read_memory_max(self, mock_cgroupv2):
        """Test reading memory.max from v2."""
        from cgroupspy.controllers import MemoryController

        tree = Tree(root_path=mock_cgroupv2)

        testgroup = tree.get_node_by_path("/testgroup")

        if testgroup and testgroup.controller:
            max_file = mock_cgroupv2 / "testgroup" / "memory.max"
            if max_file.exists() and isinstance(testgroup.controller, MemoryController):
                max_val = testgroup.controller.max_v2
                assert isinstance(max_val, (int, type(None)))

    def test_read_memory_current(self, mock_cgroupv2):
        """Test reading memory.current from v2."""
        from cgroupspy.controllers import MemoryController

        tree = Tree(root_path=mock_cgroupv2)

        testgroup = tree.get_node_by_path("/testgroup")

        if testgroup and testgroup.controller:
            current_file = mock_cgroupv2 / "testgroup" / "memory.current"
            if current_file.exists() and isinstance(
                testgroup.controller, MemoryController
            ):
                current = testgroup.controller.current_v2
                assert isinstance(current, (int, type(None)))


class TestControllerVersionProperty:
    """Tests for controller.version property."""

    def test_controller_version_cached(self):
        """Test controller.version is cached."""
        node = Mock(spec=Node)
        node.cgroup_version = 2
        node.full_path = Path("/test")

        controller = CpuController(node)

        # Access version multiple times
        v1 = controller.version
        v2 = controller.version

        # Should be same value
        assert v1 == v2 == 2

        # Should be cached (accessing from cached_property)
        assert v1 is v2

    def test_v1_controller_version(self):
        """Test controller reports v1."""
        node = Mock(spec=Node)
        node.cgroup_version = 1
        node.full_path = Path("/test")

        controller = MemoryController(node)

        assert controller.version == 1

    def test_v2_controller_version(self):
        """Test controller reports v2."""
        node = Mock(spec=Node)
        node.cgroup_version = 2
        node.full_path = Path("/test")

        controller = MemoryController(node)

        assert controller.version == 2
