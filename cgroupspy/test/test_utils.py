"""
Tests for cgroupspy.utils module.

Tests tree walking, path manipulation, and system utilities.
"""

from pathlib import Path
from unittest.mock import Mock, patch

import pytest

from cgroupspy.utils import (
    get_available_controllers,
    get_current_process_cgroups,
    get_process_cgroups,
    split_path_components,
    walk_tree,
    walk_up_tree,
)


class TestSplitPathComponents:
    """Tests for split_path_components function."""

    @pytest.mark.parametrize(
        "path,expected",
        [
            ("", []),
            ("/", []),
            ("a/b/c", ["a", "b", "c"]),
            ("a/b/c/", ["a", "b", "c"]),
            ("/a/b/c", ["a", "b", "c"]),
            ("/a/b/c/", ["a", "b", "c"]),
            ("single", ["single"]),
            ("/single", ["single"]),
            ("/sys/fs/cgroup/memory", ["sys", "fs", "cgroup", "memory"]),
        ],
    )
    def test_split_path_components_strings(self, path, expected):
        """Test split_path_components with string paths."""
        result = split_path_components(path)
        assert result == expected

    def test_split_path_components_with_path_object(self):
        """Test split_path_components with Path object."""
        path = Path("/sys/fs/cgroup/memory")
        result = split_path_components(path)

        assert result == ["sys", "fs", "cgroup", "memory"]

    def test_split_path_components_trailing_slash(self):
        """Test trailing slash handling."""
        assert split_path_components("/a/b/c/") == ["a", "b", "c"]
        assert split_path_components("/a/b/c") == ["a", "b", "c"]

    def test_split_path_components_empty(self):
        """Test empty path handling."""
        assert split_path_components("") == []
        assert split_path_components("/") == []

    def test_split_path_components_root_excluded(self):
        """Test root slash is excluded from components."""
        result = split_path_components("/a/b")

        assert "/" not in result
        assert result == ["a", "b"]


class TestWalkTree:
    """Tests for walk_tree function."""

    def test_walk_tree_single_node(self):
        """Test walking tree with single node."""
        root = Mock()
        root.children = []

        nodes = list(walk_tree(root))

        assert len(nodes) == 1
        assert nodes[0] is root

    def test_walk_tree_with_children(self):
        """Test walking tree with children."""
        root = Mock()
        child1 = Mock()
        child2 = Mock()
        child1.children = []
        child2.children = []
        root.children = [child1, child2]

        nodes = list(walk_tree(root))

        assert len(nodes) == 3
        assert nodes[0] is root  # Pre-order: parent first
        assert child1 in nodes
        assert child2 in nodes

    def test_walk_tree_multi_level(self):
        """Test walking tree with multiple levels."""
        root = Mock()
        child = Mock()
        grandchild = Mock()

        grandchild.children = []
        child.children = [grandchild]
        root.children = [child]

        nodes = list(walk_tree(root))

        assert len(nodes) == 3
        assert nodes[0] is root
        assert nodes[1] is child
        assert nodes[2] is grandchild

    def test_walk_tree_order_verification(self):
        """Test pre-order traversal order."""
        root = Mock(name="root")
        left = Mock(name="left")
        right = Mock(name="right")
        left_child = Mock(name="left_child")

        left_child.children = []
        left.children = [left_child]
        right.children = []
        root.children = [left, right]

        nodes = list(walk_tree(root))

        # Pre-order: root, left, left_child, right
        assert nodes[0] is root
        assert nodes[1] is left
        assert nodes[2] is left_child
        assert nodes[3] is right

    def test_walk_tree_generator(self):
        """Test walk_tree returns a generator."""
        root = Mock()
        root.children = []

        result = walk_tree(root)

        assert hasattr(result, "__iter__")
        assert hasattr(result, "__next__")


class TestWalkUpTree:
    """Tests for walk_up_tree function."""

    def test_walk_up_tree_single_node(self):
        """Test walking up tree with single node."""
        root = Mock()
        root.children = []

        nodes = list(walk_up_tree(root))

        assert len(nodes) == 1
        assert nodes[0] is root

    def test_walk_up_tree_with_children(self):
        """Test walking up tree with children."""
        root = Mock()
        child1 = Mock()
        child2 = Mock()
        child1.children = []
        child2.children = []
        root.children = [child1, child2]

        nodes = list(walk_up_tree(root))

        assert len(nodes) == 3
        assert nodes[-1] is root  # Post-order: parent last
        assert child1 in nodes
        assert child2 in nodes

    def test_walk_up_tree_multi_level(self):
        """Test walking up tree with multiple levels."""
        root = Mock()
        child = Mock()
        grandchild = Mock()

        grandchild.children = []
        child.children = [grandchild]
        root.children = [child]

        nodes = list(walk_up_tree(root))

        assert len(nodes) == 3
        assert nodes[2] is root  # Last
        assert nodes[1] is child
        assert nodes[0] is grandchild  # First

    def test_walk_up_tree_order_verification(self):
        """Test post-order traversal order."""
        root = Mock(name="root")
        left = Mock(name="left")
        right = Mock(name="right")
        left_child = Mock(name="left_child")

        left_child.children = []
        left.children = [left_child]
        right.children = []
        root.children = [left, right]

        nodes = list(walk_up_tree(root))

        # Post-order: left_child, left, right, root
        assert nodes[0] is left_child
        assert nodes[1] is left
        assert nodes[2] is right
        assert nodes[3] is root

    def test_walk_up_tree_generator(self):
        """Test walk_up_tree returns a generator."""
        root = Mock()
        root.children = []

        result = walk_up_tree(root)

        assert hasattr(result, "__iter__")
        assert hasattr(result, "__next__")


class TestWalkTreeComparison:
    """Compare walk_tree and walk_up_tree behavior."""

    def test_same_nodes_different_order(self):
        """Test both functions visit same nodes in different order."""
        root = Mock()
        child1 = Mock()
        child2 = Mock()
        child1.children = []
        child2.children = []
        root.children = [child1, child2]

        preorder = list(walk_tree(root))
        postorder = list(walk_up_tree(root))

        # Same nodes
        assert set(preorder) == set(postorder)

        # Different order
        assert preorder != postorder

        # Root position differs
        assert preorder[0] is root
        assert postorder[-1] is root


class TestProcUtilities:
    """Tests for /proc parsing utilities."""

    def test_get_available_controllers(self, tmp_path):
        """Test parsing /proc/cgroups."""
        proc_cgroups_content = """#subsys_name    hierarchy    num_cgroups    enabled
cpu             8            42             1
memory          3            156            1
pids            2            89             1
freezer         0            1              0
"""

        with patch("cgroupspy.utils.Path") as mock_path:
            mock_file = Mock()
            mock_file.exists.return_value = True
            mock_file.read_text.return_value = proc_cgroups_content
            mock_path.return_value = mock_file

            result = get_available_controllers()

            assert "cpu" in result
            assert result["cpu"]["hierarchy"] == 8
            assert result["cpu"]["num_cgroups"] == 42
            assert result["cpu"]["enabled"] == 1

            assert "memory" in result
            assert result["memory"]["hierarchy"] == 3

            assert "freezer" in result
            assert result["freezer"]["enabled"] == 0

    def test_get_available_controllers_missing_file(self, tmp_path):
        """Test get_available_controllers when /proc/cgroups doesn't exist."""
        with patch("cgroupspy.utils.Path") as mock_path:
            mock_file = Mock()
            mock_file.exists.return_value = False
            mock_path.return_value = mock_file

            result = get_available_controllers()

            assert result == {}

    def test_get_process_cgroups_v1(self, tmp_path):
        """Test parsing /proc/PID/cgroup for v1."""
        proc_cgroup_content = """12:pids:/user.slice
11:cpuset:/
10:devices:/user.slice
9:memory:/user.slice/user-1000.slice
8:cpu,cpuacct:/user.slice/user-1000.slice
"""

        with patch("cgroupspy.utils.Path") as mock_path:
            mock_file = Mock()
            mock_file.exists.return_value = True
            mock_file.read_text.return_value = proc_cgroup_content
            mock_path.return_value = mock_file

            result = get_process_cgroups(1234)

            assert "memory" in result
            assert result["memory"] == "/user.slice/user-1000.slice"

            assert "cpu" in result
            assert result["cpu"] == "/user.slice/user-1000.slice"

            assert "cpuacct" in result  # Comounted with cpu
            assert result["cpuacct"] == "/user.slice/user-1000.slice"

    def test_get_process_cgroups_v2(self, tmp_path):
        """Test parsing /proc/PID/cgroup for v2."""
        proc_cgroup_content = """0::/user.slice/user-1000.slice/session-1.scope
"""

        with patch("cgroupspy.utils.Path") as mock_path:
            mock_file = Mock()
            mock_file.exists.return_value = True
            mock_file.read_text.return_value = proc_cgroup_content
            mock_path.return_value = mock_file

            result = get_process_cgroups(5678)

            assert "unified" in result
            assert result["unified"] == "/user.slice/user-1000.slice/session-1.scope"

    def test_get_process_cgroups_missing_file(self, tmp_path):
        """Test get_process_cgroups when /proc/PID/cgroup doesn't exist."""
        with patch("cgroupspy.utils.Path") as mock_path:
            mock_file = Mock()
            mock_file.exists.return_value = False
            mock_path.return_value = mock_file

            result = get_process_cgroups(99999)

            assert result == {}

    def test_get_current_process_cgroups(self, tmp_path):
        """Test get_current_process_cgroups calls get_process_cgroups."""
        with patch("cgroupspy.utils.get_process_cgroups") as mock_get:
            mock_get.return_value = {"memory": "/test"}

            result = get_current_process_cgroups()

            assert result == {"memory": "/test"}
            mock_get.assert_called_once()  # Called with os.getpid()
