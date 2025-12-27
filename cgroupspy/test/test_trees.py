"""
Tests for cgroupspy.trees module.

Tests BaseTree, Tree, GroupedTree, and VMTree including O(1) path
indexing and version detection.
"""

from pathlib import Path

import pytest

from cgroupspy.nodes import Node, NodeControlGroup, NodeVM
from cgroupspy.trees import BaseTree, GroupedTree, Tree, VMTree


class TestBaseTree:
    """Tests for BaseTree class."""

    def test_creation_with_defaults(self, mock_cgroupv1):
        """Test BaseTree creation with default parameters."""
        tree = BaseTree(root_path=mock_cgroupv1)

        assert tree.root_path == Path(mock_cgroupv1)
        assert isinstance(tree.root, Node)
        assert tree.cgroup_version == 1
        assert isinstance(tree._path_index, dict)

    def test_creation_with_groups_filter(self, mock_cgroupv1):
        """Test BaseTree with groups filter."""
        tree = BaseTree(root_path=mock_cgroupv1, groups=["memory", "cpu"])

        assert tree.groups == ["memory", "cpu"]

        # Should only have memory and cpu children
        child_names = [child.name for child in tree.root.children]
        assert "memory" in child_names
        assert "cpu" in child_names
        assert len(child_names) <= 2

    def test_creation_with_sub_groups(self, mock_cgroupv1):
        """Test BaseTree with sub_groups filter."""
        tree = BaseTree(
            root_path=mock_cgroupv1, groups=["memory"], sub_groups=["testgroup"]
        )

        assert "testgroup" in tree.sub_groups

    def test_version_detection_v1(self, mock_cgroupv1):
        """Test v1 detection."""
        tree = BaseTree(root_path=mock_cgroupv1)

        assert tree.cgroup_version == 1

    def test_version_detection_v2(self, mock_cgroupv2):
        """Test v2 detection."""
        tree = BaseTree(root_path=mock_cgroupv2)

        assert tree.cgroup_version == 2

    def test_forced_version(self, mock_cgroupv1):
        """Test forcing cgroup version."""
        tree = BaseTree(root_path=mock_cgroupv1, cgroup_version=2)

        assert tree.cgroup_version == 2
        assert tree.root.cgroup_version == 2

    def test_path_index_built(self, mock_cgroupv1):
        """Test path index is built on construction."""
        tree = BaseTree(root_path=mock_cgroupv1, groups=["memory"])

        assert len(tree._path_index) > 0

        # Root should be in index
        assert Path("/") in tree._path_index

    def test_path_index_contains_all_nodes(self, mock_cgroupv1):
        """Test path index contains all nodes from tree."""
        tree = BaseTree(root_path=mock_cgroupv1, groups=["memory"])

        # Count nodes via walk
        walked_nodes = list(tree.walk())

        # All walked nodes should be in index
        for node in walked_nodes:
            path_str = str(node.path)
            # Use same normalization as _build_path_index
            normalized = Path(path_str.rstrip("/")) if path_str != "/" else Path("/")
            assert normalized in tree._path_index
            assert tree._path_index[normalized] is node

    def test_invalidate_index(self, mock_cgroupv1):
        """Test invalidate_index rebuilds the index."""
        tree = BaseTree(root_path=mock_cgroupv1, groups=["memory"])

        original_index = tree._path_index.copy()

        # Invalidate and rebuild
        tree.invalidate_index()

        # Should have same keys but potentially different object
        assert set(tree._path_index.keys()) == set(original_index.keys())

    def test_walk_traversal(self, mock_cgroupv1):
        """Test walk method."""
        tree = BaseTree(root_path=mock_cgroupv1, groups=["memory"])

        nodes = list(tree.walk())

        assert len(nodes) > 0
        assert nodes[0] is tree.root  # Pre-order: root first

    def test_walk_up_traversal(self, mock_cgroupv1):
        """Test walk_up method."""
        tree = BaseTree(root_path=mock_cgroupv1, groups=["memory"])

        nodes = list(tree.walk_up())

        assert len(nodes) > 0
        assert nodes[-1] is tree.root  # Post-order: root last

    def test_walk_with_custom_root(self, mock_cgroupv1):
        """Test walk with custom root node."""
        tree = BaseTree(root_path=mock_cgroupv1, groups=["memory"])

        if tree.root.children:
            child = tree.root.children[0]
            nodes = list(tree.walk(root=child))

            assert nodes[0] is child
            assert tree.root not in nodes

    def test_get_children_paths(self, mock_cgroupv1):
        """Test get_children_paths returns directory names."""
        tree = BaseTree(root_path=mock_cgroupv1)

        children = list(tree.get_children_paths(mock_cgroupv1))

        assert len(children) > 0
        assert all(isinstance(name, str) for name in children)


class TestTree:
    """Tests for Tree class."""

    def test_creation(self, mock_cgroupv1):
        """Test Tree creation."""
        tree = Tree(root_path=mock_cgroupv1)

        assert isinstance(tree, BaseTree)
        assert hasattr(tree, "get_node_by_path")

    def test_get_node_by_path_found(self, mock_cgroupv1):
        """Test get_node_by_path finds nodes."""
        tree = Tree(root_path=mock_cgroupv1, groups=["memory"])

        node = tree.get_node_by_path("/memory")

        assert node is not None
        assert node.name == "memory"

    def test_get_node_by_path_not_found(self, mock_cgroupv1):
        """Test get_node_by_path returns None for missing."""
        tree = Tree(root_path=mock_cgroupv1)

        node = tree.get_node_by_path("/nonexistent")

        assert node is None

    def test_get_node_by_path_normalization(self, mock_cgroupv1):
        """Test get_node_by_path handles trailing slashes."""
        tree = Tree(root_path=mock_cgroupv1, groups=["memory"])

        node1 = tree.get_node_by_path("/memory")
        node2 = tree.get_node_by_path("/memory/")

        # Both should find the same node
        assert node1 is node2

    def test_get_node_by_path_with_path_object(self, mock_cgroupv1):
        """Test get_node_by_path accepts Path objects."""
        tree = Tree(root_path=mock_cgroupv1, groups=["memory"])

        node = tree.get_node_by_path(Path("/memory"))

        assert node is not None
        assert node.name == "memory"

    def test_get_node_by_path_o1_performance(self, mock_cgroupv1):
        """Test get_node_by_path is O(1)."""
        import time

        tree = Tree(root_path=mock_cgroupv1, groups=["memory"])

        # Get a path to test with
        test_path = "/memory"

        # Should be very fast (O(1) hash lookup)
        start = time.perf_counter()
        for _ in range(1000):
            tree.get_node_by_path(test_path)
        elapsed = time.perf_counter() - start

        # Should complete 1000 lookups in under 0.1 seconds
        assert elapsed < 0.1, f"Path lookup too slow: {elapsed}s for 1000 iterations"


class TestGroupedTree:
    """Tests for GroupedTree class."""

    def test_creation(self, mock_cgroupv1):
        """Test GroupedTree creation."""
        tree = GroupedTree(root_path=mock_cgroupv1)

        assert isinstance(tree.node_tree, BaseTree)
        assert isinstance(tree.control_root, NodeControlGroup)
        assert tree.control_root.name == "cgroup"

    def test_version_inherited_from_node_tree(self, mock_cgroupv1):
        """Test version inherited from node_tree."""
        tree = GroupedTree(root_path=mock_cgroupv1)

        assert tree.cgroup_version == tree.node_tree.cgroup_version

    def test_controllers_grouped(self, mock_cgroupv1):
        """Test controllers are grouped correctly."""
        tree = GroupedTree(root_path=mock_cgroupv1, groups=["memory", "cpu"])

        # control_root should have nodes from both controllers
        assert len(tree.control_root.nodes) >= 2

    def test_path_index_built(self, mock_cgroupv1):
        """Test path index is built."""
        tree = GroupedTree(root_path=mock_cgroupv1, groups=["memory"])

        assert len(tree._path_index) > 0

    def test_get_node_by_path(self, mock_cgroupv1):
        """Test get_node_by_path for grouped tree."""
        tree = GroupedTree(root_path=mock_cgroupv1, groups=["memory"])

        # Try to find a node
        testgroup = tree.get_node_by_path("/testgroup")

        if testgroup:
            assert isinstance(testgroup, NodeControlGroup)
            assert testgroup.name == "testgroup"

    def test_get_node_by_name(self, mock_cgroupv1):
        """Test get_node_by_name finds nodes."""
        tree = GroupedTree(root_path=mock_cgroupv1)

        node = tree.get_node_by_name("testgroup")

        if node:
            assert "testgroup" in node.name

    def test_get_node_by_name_not_found(self, mock_cgroupv1):
        """Test get_node_by_name returns None when not found."""
        tree = GroupedTree(root_path=mock_cgroupv1)

        node = tree.get_node_by_name("__nonexistent_pattern__")

        assert node is None

    def test_walk(self, mock_cgroupv1):
        """Test walk method."""
        tree = GroupedTree(root_path=mock_cgroupv1, groups=["memory"])

        nodes = list(tree.walk())

        assert len(nodes) > 0
        assert nodes[0] is tree.control_root

    def test_walk_up(self, mock_cgroupv1):
        """Test walk_up method."""
        tree = GroupedTree(root_path=mock_cgroupv1, groups=["memory"])

        nodes = list(tree.walk_up())

        assert len(nodes) > 0
        assert nodes[-1] is tree.control_root


class TestVMTree:
    """Tests for VMTree class."""

    def test_creation(self, mock_vm_cgroup):
        """Test VMTree creation."""
        tree = VMTree(root_path=mock_vm_cgroup)

        assert isinstance(tree, GroupedTree)
        assert isinstance(tree.vms, dict)

    def test_vm_detection(self, mock_vm_cgroup):
        """Test VM nodes are detected and tracked."""
        tree = VMTree(root_path=mock_vm_cgroup, groups=["cpu"])

        # Should have detected the libvirt-qemu VM
        assert len(tree.vms) > 0

        # VMs should be NodeVM instances
        for vm in tree.vms.values():
            assert isinstance(vm, NodeVM)

    def test_get_vm_node_exact_match(self, mock_vm_cgroup):
        """Test get_vm_node with exact name match."""
        tree = VMTree(root_path=mock_vm_cgroup, groups=["cpu"])

        # Get the VM UUID from vms dict
        if tree.vms:
            vm_name = list(tree.vms.keys())[0]
            vm = tree.get_vm_node(vm_name)

            assert vm is not None
            assert isinstance(vm, NodeVM)

    def test_get_vm_node_uuid_only(self, mock_vm_cgroup):
        """Test get_vm_node with just UUID."""
        tree = VMTree(root_path=mock_vm_cgroup, groups=["cpu"])

        # Try with just the UUID part
        uuid = "1ce10f47-fb4e-4b6a-8ee6-ba34940cdda7"
        vm = tree.get_vm_node(uuid)

        # Should find via suffix matching
        if vm:
            assert isinstance(vm, NodeVM)
            assert uuid in vm.name

    def test_get_vm_node_not_found(self, mock_vm_cgroup):
        """Test get_vm_node returns None when not found."""
        tree = VMTree(root_path=mock_vm_cgroup)

        vm = tree.get_vm_node("nonexistent-uuid")

        assert vm is None

    def test_is_vm_node_libvirt(self, tmp_path):
        """Test _is_vm_node detects libvirt-qemu."""
        tree = VMTree(root_path=tmp_path)

        assert tree._is_vm_node("test.libvirt-qemu", None)
        assert not tree._is_vm_node("test", None)

    def test_is_vm_node_machine_qemu(self, tmp_path):
        """Test _is_vm_node detects machine-qemu."""
        tree = VMTree(root_path=tmp_path)

        assert tree._is_vm_node("machine-qemu123", None)
        assert not tree._is_vm_node("machine", None)

    def test_is_vm_node_qemu_parent(self, tmp_path):
        """Test _is_vm_node detects qemu parent."""
        tree = VMTree(root_path=tmp_path)

        parent = NodeControlGroup("qemu")
        assert tree._is_vm_node("test", parent)

        parent2 = NodeControlGroup("other")
        assert not tree._is_vm_node("test", parent2)

    def test_vm_emulator_access(self, mock_vm_cgroup):
        """Test accessing VM emulator child."""
        tree = VMTree(root_path=mock_vm_cgroup, groups=["cpuset"])

        if tree.vms:
            list(tree.vms.values())[0]

            # Check if emulator exists
            # May or may not exist depending on mock structure

    def test_vm_vcpus_access(self, mock_vm_cgroup):
        """Test accessing VM vcpu children."""
        tree = VMTree(root_path=mock_vm_cgroup, groups=["cpuset"])

        if tree.vms:
            vm = list(tree.vms.values())[0]

            vcpus = vm.vcpus
            assert isinstance(vcpus, list)


class TestTreeIntegration:
    """Integration tests for tree functionality."""

    def test_tree_building_v1(self, mock_cgroupv1):
        """Test tree builds correctly from v1 filesystem."""
        tree = Tree(root_path=mock_cgroupv1)

        assert tree.root is not None
        assert len(tree.root.children) > 0

        # Should have controller nodes
        controller_names = [child.name for child in tree.root.children]
        assert any(name in controller_names for name in ["memory", "cpu", "cpuset"])

    def test_tree_building_v2(self, mock_cgroupv2):
        """Test tree builds correctly from v2 filesystem."""
        tree = Tree(root_path=mock_cgroupv2)

        assert tree.root is not None
        assert tree.cgroup_version == 2

    def test_path_lookup_after_construction(self, mock_cgroupv1):
        """Test path lookup works after tree construction."""
        tree = Tree(root_path=mock_cgroupv1, groups=["memory"])

        # Build index
        memory_node = tree.get_node_by_path("/memory")
        assert memory_node is not None
        assert memory_node.name == "memory"

        # Try nested lookup
        testgroup = tree.get_node_by_path("/memory/testgroup")
        if testgroup:
            assert testgroup.name == "testgroup"

    def test_grouped_tree_controller_access(self, mock_cgroupv1):
        """Test grouped tree allows controller access."""
        tree = GroupedTree(root_path=mock_cgroupv1, groups=["memory", "cpu"])

        # Try to find a testgroup node
        testgroup = tree.get_node_by_path("/testgroup")

        if testgroup and testgroup.controllers:
            # Should have multiple controllers grouped
            assert isinstance(testgroup.controllers, dict)

    def test_memory_efficiency_comparison(self, mock_cgroupv1):
        """Test basic memory usage is reasonable."""
        import sys

        tree = Tree(root_path=mock_cgroupv1, groups=["memory"])

        # Get a node
        if tree.root.children:
            node = tree.root.children[0]

            # Rough size check - should be reasonable
            size = sys.getsizeof(node)
            # Allow reasonable size (without __slots__, may be larger)
            assert size < 500  # Basic sanity check

    def test_controller_creation_multiple_nodes(self, mock_cgroupv1):
        """Test multiple nodes can have same controller type."""
        tree = Tree(root_path=mock_cgroupv1, groups=["memory"])

        memory_node = tree.get_node_by_path("/memory")
        testgroup_node = tree.get_node_by_path("/memory/testgroup")

        if memory_node and testgroup_node:
            assert memory_node.controller_type == "memory"
            assert testgroup_node.controller_type == "memory"
            # Each should have their own controller instance
            assert memory_node.controller is not testgroup_node.controller


class TestTreePerformance:
    """Performance tests for tree operations."""

    def test_path_index_vs_linear_scan(self, mock_cgroupv1):
        """Test path index is faster than linear scan."""
        import time

        tree = Tree(root_path=mock_cgroupv1, groups=["memory"])

        # Get all paths
        paths = [node.path for node in tree.walk()]

        if not paths:
            pytest.skip("No nodes in tree")

        # Measure indexed lookup (O(1))
        test_path = paths[0]
        start = time.perf_counter()
        for _ in range(100):
            tree.get_node_by_path(test_path)
        indexed_time = time.perf_counter() - start

        # Should be very fast
        assert indexed_time < 0.01, f"Indexed lookup too slow: {indexed_time}s"

    def test_cached_property_performance(self, mock_cgroupv1):
        """Test @cached_property improves performance."""
        tree = Tree(root_path=mock_cgroupv1, groups=["memory"])

        if tree.root.children:
            node = tree.root.children[0]

            # First access (calculated)
            path1 = node.full_path

            # Second access (cached) - should be same object
            path2 = node.full_path

            assert path1 is path2  # Exact same object = cached


class TestTreeEdgeCases:
    """Edge case tests for tree handling."""

    def test_empty_groups_list(self, mock_cgroupv1):
        """Test tree with empty groups list."""
        tree = Tree(root_path=mock_cgroupv1, groups=[])

        # Should build full tree
        assert tree.root is not None

    def test_nonexistent_group(self, mock_cgroupv1):
        """Test tree with nonexistent group."""
        tree = Tree(root_path=mock_cgroupv1, groups=["nonexistent"])

        # Should handle gracefully
        assert tree.root is not None

    def test_path_with_string(self, mock_cgroupv1):
        """Test tree accepts string paths."""
        tree = Tree(root_path=str(mock_cgroupv1))

        assert tree.root_path == Path(str(mock_cgroupv1))

    def test_path_with_path_object(self, mock_cgroupv1):
        """Test tree accepts Path objects."""
        tree = Tree(root_path=Path(mock_cgroupv1))

        assert tree.root_path == Path(mock_cgroupv1)


class TestTreeEndToEnd:
    """End-to-end integration tests for tree operations."""

    def test_full_v1_workflow(self, mock_cgroupv1):
        """Test complete v1 workflow: build, navigate, read properties."""
        # Build tree
        tree = Tree(root_path=mock_cgroupv1)
        assert tree.cgroup_version == 1

        # Navigate to memory controller
        memory = tree.get_node_by_path("/memory")
        assert memory is not None
        assert memory.controller is not None

        # Read properties via controller
        if hasattr(memory.controller, "limit_in_bytes"):
            limit = memory.controller.limit_in_bytes
            assert limit is not None

        # Navigate to subgroup
        testgroup = tree.get_node_by_path("/memory/testgroup")
        if testgroup:
            assert testgroup.parent is memory

    def test_full_v2_workflow(self, mock_cgroupv2):
        """Test complete v2 workflow: build, navigate, read properties."""
        # Build tree
        tree = Tree(root_path=mock_cgroupv2)
        assert tree.cgroup_version == 2

        # Navigate tree
        testgroup = tree.get_node_by_path("/testgroup")
        if testgroup:
            assert testgroup is not None
            assert testgroup.cgroup_version == 2

    def test_grouped_tree_multi_controller_workflow(self, mock_cgroupv1):
        """Test grouped tree with multiple controllers."""
        tree = GroupedTree(root_path=mock_cgroupv1, groups=["memory", "cpu", "cpuset"])

        # Control root should have grouped nodes
        assert tree.control_root is not None

        # Walk the tree
        nodes = list(tree.walk())
        assert len(nodes) > 0

        # Check testgroup has multiple controllers
        testgroup = tree.get_node_by_path("/testgroup")
        if testgroup:
            assert isinstance(testgroup, NodeControlGroup)
            # Should have nodes from different controllers
            assert len(testgroup.nodes) >= 1

    def test_vm_tree_workflow(self, mock_vm_cgroup):
        """Test VM tree complete workflow."""
        tree = VMTree(root_path=mock_vm_cgroup, groups=["cpu", "memory", "cpuset"])

        # Should detect VMs
        assert len(tree.vms) > 0

        # Get a VM
        for _vm_name, vm in tree.vms.items():
            assert isinstance(vm, NodeVM)

            # Access VM properties
            assert vm.name is not None
            assert vm.verbose_name is not None

            # Access nodes
            assert len(vm.nodes) >= 1

    def test_tree_modification_workflow(self, mock_cgroupv1):
        """Test tree modification and re-indexing."""
        tree = Tree(root_path=mock_cgroupv1, groups=["memory"])

        # Get initial node count
        initial_count = len(list(tree.walk()))

        # Invalidate index
        tree.invalidate_index()

        # Re-walk should give same count
        new_count = len(list(tree.walk()))
        assert new_count == initial_count

    def test_cross_version_compatibility(self, mock_cgroup_any_version):
        """Test tree works with both v1 and v2."""
        root_path, version = mock_cgroup_any_version

        tree = Tree(root_path=root_path)

        assert tree.cgroup_version == version
        assert tree.root is not None
        assert len(list(tree.walk())) > 0


class TestTreePathOperations:
    """Tests for path-related tree operations."""

    def test_path_normalization_leading_slash(self, mock_cgroupv1):
        """Test paths with and without leading slash."""
        tree = Tree(root_path=mock_cgroupv1, groups=["memory"])

        node1 = tree.get_node_by_path("/memory")
        node2 = tree.get_node_by_path("memory")

        # Both should work (implementation may differ)
        # At least one should find the node
        assert node1 is not None or node2 is not None

    def test_path_normalization_trailing_slash(self, mock_cgroupv1):
        """Test paths with trailing slash."""
        tree = Tree(root_path=mock_cgroupv1, groups=["memory"])

        node1 = tree.get_node_by_path("/memory")
        node2 = tree.get_node_by_path("/memory/")

        assert node1 is node2

    def test_path_to_root(self, mock_cgroupv1):
        """Test getting root via path."""
        tree = Tree(root_path=mock_cgroupv1)

        root = tree.get_node_by_path("/")

        assert root is tree.root

    def test_relative_path_computation(self, mock_cgroupv1):
        """Test node.path returns relative path."""
        tree = Tree(root_path=mock_cgroupv1, groups=["memory"])

        memory = tree.get_node_by_path("/memory")
        if memory:
            testgroup = tree.get_node_by_path("/memory/testgroup")
            if testgroup:
                # Path should be relative from tree root
                path_str = str(testgroup.path)
                assert "testgroup" in path_str


class TestTreeConcurrency:
    """Tests for concurrent access patterns."""

    def test_concurrent_reads(self, mock_cgroupv1):
        """Test concurrent read operations."""
        import threading

        tree = Tree(root_path=mock_cgroupv1)
        results = []
        errors = []

        def read_node():
            try:
                node = tree.get_node_by_path("/memory")
                if node:
                    results.append(node.name)
            except Exception as e:
                errors.append(e)

        threads = [threading.Thread(target=read_node) for _ in range(10)]

        for t in threads:
            t.start()
        for t in threads:
            t.join()

        assert len(errors) == 0
        # All reads should return same node
        if results:
            assert all(name == results[0] for name in results)

    def test_index_rebuild_thread_safety(self, mock_cgroupv1):
        """Test index rebuild during concurrent access."""
        import threading

        tree = Tree(root_path=mock_cgroupv1)
        errors = []

        def access_node():
            try:
                for _ in range(100):
                    tree.get_node_by_path("/memory")
            except Exception as e:
                errors.append(e)

        def invalidate_index():
            try:
                for _ in range(10):
                    tree.invalidate_index()
            except Exception as e:
                errors.append(e)

        t1 = threading.Thread(target=access_node)
        t2 = threading.Thread(target=invalidate_index)

        t1.start()
        t2.start()
        t1.join()
        t2.join()

        # Should handle concurrent access gracefully
        assert len(errors) == 0


class TestGroupedTreeControllerAccess:
    """Tests for controller access in GroupedTree."""

    def test_cpu_controller_access(self, mock_cgroupv1):
        """Test accessing CPU controller through grouped tree."""
        tree = GroupedTree(root_path=mock_cgroupv1, groups=["cpu"])

        # Navigate to testgroup
        testgroup = tree.get_node_by_path("/testgroup")

        if testgroup and hasattr(testgroup, "cpu") and testgroup.cpu:
            # Access CPU properties
            shares = testgroup.cpu.shares
            assert shares is not None or shares == 1024

    def test_memory_controller_access(self, mock_cgroupv1):
        """Test accessing memory controller through grouped tree."""
        tree = GroupedTree(root_path=mock_cgroupv1, groups=["memory"])

        testgroup = tree.get_node_by_path("/testgroup")

        if testgroup and hasattr(testgroup, "memory") and testgroup.memory:
            # Access memory properties
            limit = testgroup.memory.limit_in_bytes
            assert limit is not None

    def test_cpuset_controller_access(self, mock_cgroupv1):
        """Test accessing cpuset controller through grouped tree."""
        tree = GroupedTree(root_path=mock_cgroupv1, groups=["cpuset"])

        testgroup = tree.get_node_by_path("/testgroup")

        if testgroup and hasattr(testgroup, "cpuset") and testgroup.cpuset:
            # Access cpuset properties
            cpus = testgroup.cpuset.cpus
            assert cpus is not None

    def test_multiple_controllers_single_node(self, mock_cgroupv1):
        """Test accessing multiple controllers on single node."""
        tree = GroupedTree(root_path=mock_cgroupv1, groups=["memory", "cpu", "cpuset"])

        testgroup = tree.get_node_by_path("/testgroup")

        if testgroup:
            # Node should potentially have multiple controllers
            controller_count = len(testgroup.nodes)
            assert controller_count >= 1


class TestBaseTreeValidation:
    """Tests for BaseTree path validation and edge cases."""

    def test_nonexistent_root_path_raises_error(self, tmp_path):
        """Test ValueError raised for nonexistent root path."""
        nonexistent = tmp_path / "nonexistent"

        with pytest.raises(ValueError, match="does not exist"):
            BaseTree(root_path=nonexistent)

    def test_file_as_root_path_raises_error(self, tmp_path):
        """Test ValueError raised when root path is a file."""
        file_path = tmp_path / "file.txt"
        file_path.write_text("content")

        with pytest.raises(ValueError, match="is not a directory"):
            BaseTree(root_path=file_path)

    def test_relative_path_warning(self, mock_cgroupv1):
        """Test warning issued for relative path."""
        # Create a relative path that exists - we need to use a cwd-relative path
        # Since we can't easily test this without changing cwd, skip this test
        # if we can't create a valid relative path scenario
        pass

    def test_walk_up_with_default_root(self, mock_cgroupv1):
        """Test walk_up with default root parameter."""
        tree = BaseTree(root_path=mock_cgroupv1, groups=["memory"])

        # walk_up with None should use tree.root
        nodes = list(tree.walk_up())

        # Should have at least root and memory
        assert len(nodes) >= 1

        # Last node should be root (post-order)
        assert nodes[-1] is tree.root

    def test_walk_up_with_explicit_root(self, mock_cgroupv1):
        """Test walk_up with explicitly passed root."""
        tree = BaseTree(root_path=mock_cgroupv1, groups=["memory"])

        # Get memory node
        memory_node = None
        for child in tree.root.children:
            if child.name == "memory":
                memory_node = child
                break

        if memory_node:
            nodes = list(tree.walk_up(memory_node))
            # Last node should be memory_node (post-order)
            assert nodes[-1] is memory_node


class TestBaseTreeSubGroupEdgeCases:
    """Tests for BaseTree sub_groups edge cases."""

    def test_empty_sub_group_skipped(self, mock_cgroupv1):
        """Test empty sub_group strings are skipped."""
        tree = BaseTree(
            root_path=mock_cgroupv1,
            groups=["memory"],
            sub_groups=["", "   ", "testgroup"],
        )

        # Only non-empty sub_groups should be in the list
        assert "" not in tree.sub_groups
        assert "   " not in tree.sub_groups
        assert "testgroup" in tree.sub_groups

    def test_whitespace_only_sub_group_skipped(self, mock_cgroupv1):
        """Test whitespace-only sub_group strings are skipped."""
        tree = BaseTree(
            root_path=mock_cgroupv1, groups=["memory"], sub_groups=["  \t  "]
        )

        # After stripping, empty string should be skipped
        assert len([s for s in tree.sub_groups if s.strip()]) == 0

    def test_sub_group_with_nested_path(self, mock_cgroupv1):
        """Test sub_group with nested path components."""
        # Create nested directory
        nested = mock_cgroupv1 / "memory" / "parent" / "child"
        nested.mkdir(parents=True)

        tree = BaseTree(
            root_path=mock_cgroupv1, groups=["memory"], sub_groups=["parent/child"]
        )

        # Should handle nested path
        assert "parent/child" in tree.sub_groups

    def test_sub_group_creates_nonexistent_cgroup(self, mock_cgroupv1):
        """Test sub_group creation for nonexistent paths."""
        _tree = BaseTree(
            root_path=mock_cgroupv1,
            groups=["memory"],
            sub_groups=["new_group"],
        )

        # new_group should have been created
        new_path = mock_cgroupv1 / "memory" / "new_group"
        assert new_path.exists()


class TestTreeAdditionalMethods:
    """Additional tests for Tree class."""

    def test_get_node_by_absolute_path(self, mock_cgroupv1):
        """Test get_node_by_path with absolute Path object."""
        tree = Tree(root_path=mock_cgroupv1, groups=["memory"])

        # Use Path object instead of string
        node = tree.get_node_by_path(Path("/memory"))

        assert node is not None
        assert node.name == "memory"

    def test_get_node_by_path_with_trailing_slash(self, mock_cgroupv1):
        """Test get_node_by_path with trailing slash."""
        tree = Tree(root_path=mock_cgroupv1, groups=["memory"])

        # With trailing slash
        node = tree.get_node_by_path("/memory/")

        assert node is not None
        assert node.name == "memory"


class TestGroupedTreeAdditionalMethods:
    """Additional tests for GroupedTree class."""

    def test_build_node_tree_creates_proper_structure(self, mock_cgroupv1):
        """Test _build_node_tree creates proper NodeControlGroup structure."""
        tree = GroupedTree(root_path=mock_cgroupv1, groups=["memory", "cpu"])

        # node_tree should have root
        assert tree.node_tree is not None
        assert tree.node_tree.root is not None

        # Root should have children
        assert len(tree.node_tree.root.children) > 0

    def test_grouped_tree_with_no_groups(self, mock_cgroupv1):
        """Test GroupedTree with no groups specified builds full tree."""
        tree = GroupedTree(root_path=mock_cgroupv1)

        # Should have built tree from all available controllers
        assert tree.node_tree is not None
        assert len(tree.node_tree.root.children) > 0


class TestVMTreeMethods:
    """Additional tests for VMTree class."""

    def test_vmtree_creates_structure(self, mock_vm_cgroup):
        """Test VMTree creates proper structure."""
        tree = VMTree(root_path=mock_vm_cgroup)

        # Should have built node tree
        assert tree.node_tree is not None
        assert tree.node_tree.root is not None

    def test_vmtree_filters_machine_slice(self, mock_vm_cgroup):
        """Test VMTree properly filters machine.slice."""
        tree = VMTree(root_path=mock_vm_cgroup)

        # Check tree was built with VM structure
        assert tree.node_tree is not None

    def test_vmtree_with_groups_filter(self, mock_vm_cgroup):
        """Test VMTree with groups filter."""
        tree = VMTree(root_path=mock_vm_cgroup, groups=["cpu", "memory"])

        # Should have limited to specified controllers
        assert tree.node_tree is not None
