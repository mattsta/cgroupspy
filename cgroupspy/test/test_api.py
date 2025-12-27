"""
Tests for cgroupspy public API.

Verifies all expected classes and functions are exported correctly.
"""

import cgroupspy


class TestPublicAPI:
    """Tests for public API exports."""

    def test_version_exported(self):
        """Test __version__ is exported."""
        assert hasattr(cgroupspy, "__version__")
        assert isinstance(cgroupspy.__version__, str)
        assert cgroupspy.__version__ == "0.3.0"

    def test_all_exported(self):
        """Test __all__ is defined."""
        assert hasattr(cgroupspy, "__all__")
        assert isinstance(cgroupspy.__all__, list)
        assert len(cgroupspy.__all__) > 0

    def test_tree_classes_exported(self):
        """Test Tree classes are exported."""
        assert hasattr(cgroupspy, "Tree")
        assert hasattr(cgroupspy, "BaseTree")
        assert hasattr(cgroupspy, "GroupedTree")
        assert hasattr(cgroupspy, "VMTree")

    def test_node_classes_exported(self):
        """Test Node classes are exported."""
        assert hasattr(cgroupspy, "Node")
        assert hasattr(cgroupspy, "NodeControlGroup")
        assert hasattr(cgroupspy, "NodeVM")

    def test_controller_classes_exported(self):
        """Test Controller classes are exported."""
        assert hasattr(cgroupspy, "Controller")
        assert hasattr(cgroupspy, "CpuController")
        assert hasattr(cgroupspy, "CpuAcctController")
        assert hasattr(cgroupspy, "CpuSetController")
        assert hasattr(cgroupspy, "MemoryController")
        assert hasattr(cgroupspy, "DevicesController")
        assert hasattr(cgroupspy, "BlkIOController")
        assert hasattr(cgroupspy, "NetClsController")
        assert hasattr(cgroupspy, "NetPrioController")

    def test_contenttype_classes_exported(self):
        """Test ContentType classes are exported."""
        assert hasattr(cgroupspy, "DeviceAccess")
        assert hasattr(cgroupspy, "DeviceThrottle")

    def test_all_completeness(self):
        """Test __all__ includes all expected exports."""
        expected = [
            "Tree",
            "GroupedTree",
            "VMTree",
            "BaseTree",
            "Node",
            "NodeControlGroup",
            "NodeVM",
            "Controller",
            "CpuController",
            "CpuAcctController",
            "CpuSetController",
            "MemoryController",
            "DevicesController",
            "BlkIOController",
            "NetClsController",
            "NetPrioController",
            "DeviceAccess",
            "DeviceThrottle",
            "__version__",
        ]

        for name in expected:
            assert name in cgroupspy.__all__, f"{name} missing from __all__"

    def test_no_private_exports(self):
        """Test private modules are not in __all__."""
        private = ["interfaces", "utils", "contenttypes"]

        for name in private:
            assert name not in cgroupspy.__all__
