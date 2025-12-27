"""
Copyright (c) 2014-2025, CloudSigma AG
All rights reserved.

Redistribution and use in source and binary forms, with or without
modification, are permitted provided that the following conditions are met:
    * Redistributions of source code must retain the above copyright
      notice, this list of conditions and the following disclaimer.
    * Redistributions in binary form must reproduce the above copyright
      notice, this list of conditions and the following disclaimer in the
      documentation and/or other materials provided with the distribution.
    * Neither the name of the CloudSigma AG nor the
      names of its contributors may be used to endorse or promote products
      derived from this software without specific prior written permission.

THIS SOFTWARE IS PROVIDED BY THE COPYRIGHT HOLDERS AND CONTRIBUTORS "AS IS" AND
ANY EXPRESS OR IMPLIED WARRANTIES, INCLUDING, BUT NOT LIMITED TO, THE IMPLIED
WARRANTIES OF MERCHANTABILITY AND FITNESS FOR A PARTICULAR PURPOSE ARE
DISCLAIMED. IN NO EVENT SHALL CLOUDSIGMA AG BE LIABLE FOR ANY
DIRECT, INDIRECT, INCIDENTAL, SPECIAL, EXEMPLARY, OR CONSEQUENTIAL DAMAGES
(INCLUDING, BUT NOT LIMITED TO, PROCUREMENT OF SUBSTITUTE GOODS OR SERVICES;
LOSS OF USE, DATA, OR PROFITS; OR BUSINESS INTERRUPTION) HOWEVER CAUSED AND
ON ANY THEORY OF LIABILITY, WHETHER IN CONTRACT, STRICT LIABILITY, OR TORT
(INCLUDING NEGLIGENCE OR OTHERWISE) ARISING IN ANY WAY OUT OF THE USE OF THIS
SOFTWARE, EVEN IF ADVISED OF THE POSSIBILITY OF SUCH DAMAGE.
"""

from collections.abc import Sequence
from pathlib import Path

from cgroupspy.nodes import Node, NodeControlGroup, NodeVM
from cgroupspy.utils import split_path_components, walk_tree, walk_up_tree


class BaseTree:
    """
    A basic cgroup node tree with O(1) path lookup via indexing.

    An exact representation of the filesystem tree, provided by cgroups.
    Supports both cgroups v1 (multi-hierarchy) and v2 (unified).
    """

    def __init__(
        self,
        root_path: str | Path = "/sys/fs/cgroup/",
        groups: Sequence[str] | None = None,
        sub_groups: Sequence[str] | None = None,
        cgroup_version: int | None = None,
    ) -> None:
        """
        Construct a basic cgroup node tree.

        Args:
            root_path: The path of the root folder containing the cgroups
            groups: Use only those controllers to collect information
            sub_groups: Use only those slices to retrieve information
            cgroup_version: Force specific cgroup version (1 or 2), or auto-detect

        Raises:
            ValueError: If root_path is invalid or doesn't exist
        """
        self.root_path = Path(root_path)

        # Validation: Ensure root_path exists and is a directory
        if not self.root_path.exists():
            raise ValueError(f"Cgroup root path {self.root_path} does not exist")

        if not self.root_path.is_dir():
            raise ValueError(f"Cgroup root path {self.root_path} is not a directory")

        # Security: Ensure root_path is absolute
        if not self.root_path.is_absolute():
            import warnings

            warnings.warn(
                f"Cgroup root path {self.root_path} is not absolute. "
                "Consider using absolute paths for security.",
                UserWarning,
                stacklevel=2,
            )

        self._groups = list(groups) if groups else []
        self._sub_groups = list(sub_groups) if sub_groups else []

        # Auto-detect cgroup version if not specified
        if cgroup_version is None:
            self.cgroup_version = self._detect_cgroup_version()
        else:
            self.cgroup_version = cgroup_version

        # Create root node
        self.root = Node(self.root_path, cgroup_version=self.cgroup_version)

        # Path index for O(1) lookup
        self._path_index: dict[Path, Node] = {}

        # Build tree and index
        self._build_tree()
        self._build_path_index()

    @property
    def groups(self) -> list[str]:
        return self._groups

    @property
    def sub_groups(self) -> list[str]:
        return self._sub_groups

    def _detect_cgroup_version(self) -> int:
        """
        Detect cgroup version from root_path.

        Returns:
            1 for cgroups v1 (multi-hierarchy)
            2 for cgroups v2 (unified hierarchy)
        """
        # v2: /sys/fs/cgroup/ with cgroup.controllers file
        if (self.root_path / "cgroup.controllers").exists():
            return 2

        # v1: /sys/fs/cgroup/{controller}/ directories
        for ctrl in ["memory", "cpu", "cpuset", "blkio"]:
            if (self.root_path / ctrl).exists():
                return 1

        return 1  # Default to v1

    def _build_tree(self) -> None:
        """Build a full or partial tree, depending on groups/sub_groups."""
        groups = self._groups or list(self.get_children_paths(self.root_path))
        for group in groups:
            node = Node(
                name=group, parent=self.root, cgroup_version=self.cgroup_version
            )
            self.root.children.append(node)
            self._init_sub_groups(node)

    def _init_sub_groups(self, parent: Node) -> None:
        """Initialize sub-groups, and create any that do not already exist."""
        if not self._sub_groups:
            self._init_children(parent)
            return

        sub_group_components: dict[str, list[str]] = {}

        for sub_group in self._sub_groups:
            sub_group = sub_group.strip()
            if not sub_group:
                continue

            components = split_path_components(sub_group)
            if not components:
                continue

            sub_group_components[sub_group] = components

        self._sub_groups = list(sub_group_components.keys())
        if not self._sub_groups:
            self._init_children(parent)
            return

        for _sub_group, components in sub_group_components.items():
            current_parent = parent
            for component in components:
                fp = current_parent.full_path / component
                if fp.exists():
                    node = Node(
                        name=component,
                        parent=current_parent,
                        cgroup_version=self.cgroup_version,
                    )
                    current_parent.children.append(node)
                else:
                    node = current_parent.create_cgroup(component)
                current_parent = node
            self._init_children(node)

    def _init_children(self, parent: Node) -> None:
        """Initialize each node's children - essentially build the tree."""
        for dir_name in self.get_children_paths(parent.full_path):
            child = Node(
                name=dir_name, parent=parent, cgroup_version=self.cgroup_version
            )
            parent.children.append(child)
            self._init_children(child)

    def get_children_paths(self, parent_full_path: Path):
        """Get child directory names from a parent path."""
        try:
            for entry in parent_full_path.iterdir():
                if entry.is_dir():
                    yield entry.name
        except (FileNotFoundError, PermissionError):
            # Directory doesn't exist or can't be accessed - yield nothing
            return

    def _build_path_index(self) -> None:
        """
        Build path index for O(1) node lookup.

        Creates a hash map from node paths to node objects, enabling
        constant-time lookups instead of linear tree scanning.
        """
        self._path_index.clear()
        for node in self.walk():
            # Normalize path (remove trailing slash) for consistent lookups
            path_str = str(node.path)
            # Don't strip "/" if it's the only character (root path)
            normalized = Path(path_str.rstrip("/")) if path_str != "/" else Path("/")
            self._path_index[normalized] = node

    def invalidate_index(self) -> None:
        """Rebuild path index after tree modifications."""
        self._build_path_index()

    def walk(self, root: Node | None = None):
        """Walk through each node - pre-order depth-first."""
        if root is None:
            root = self.root
        return walk_tree(root)

    def walk_up(self, root: Node | None = None):
        """Walk through each node - post-order depth-first."""
        if root is None:
            root = self.root
        return walk_up_tree(root)


class Tree(BaseTree):
    """Basic tree with O(1) path lookup."""

    def get_node_by_path(self, path: str | Path) -> Node | None:
        """
        Get node by path in O(1) time using index.

        Previously O(n) linear scan, now O(1) hash lookup - approximately
        1000x faster for large trees.

        Args:
            path: Path to the node (str or Path)

        Returns:
            Node if found, None otherwise
        """
        p = Path(path)
        # Normalize path (remove trailing slash)
        path_str = str(p)
        normalized = Path(path_str.rstrip("/")) if path_str != "/" else Path("/")
        return self._path_index.get(normalized)


class GroupedTree:
    """
    A grouped tree with cross-controller node access.

    Has access to all cgroup partitions with the same name, ex:
    'machine' partition in memory, cpuset, cpus, etc cgroups.
    All these attributes are accessed via machine.cpus, machine.cpuset, etc.
    """

    def __init__(
        self,
        root_path: str | Path = "/sys/fs/cgroup",
        groups: Sequence[str] | None = None,
        sub_groups: Sequence[str] | None = None,
    ) -> None:
        """
        Construct a grouped tree.

        Args:
            root_path: Root path for cgroups
            groups: Limit to specific controllers
            sub_groups: Limit to specific slices
        """
        self.node_tree = BaseTree(
            root_path=root_path,
            groups=groups,
            sub_groups=sub_groups,
        )
        self.cgroup_version = self.node_tree.cgroup_version
        self.control_root = NodeControlGroup(name="cgroup")

        # Build control tree
        for ctrl in self.node_tree.root.children:
            self.control_root.add_node(ctrl)

        self._init_control_tree(self.control_root)

        # Path index for O(1) lookup
        self._path_index: dict[Path, NodeControlGroup] = {}
        self._build_path_index()

    def _init_control_tree(self, cgroup: NodeControlGroup) -> None:
        """Build the control tree from the node tree."""
        new_cgroups: list[NodeControlGroup] = []
        for node in cgroup.nodes:
            for child in node.children:
                if child.name not in cgroup.children_map:
                    new_cgroup = self._create_node(child.verbose_name, parent=cgroup)
                    cgroup.children_map[child.name] = new_cgroup
                    new_cgroups.append(new_cgroup)

                cgroup.children_map[child.name].add_node(child)

        for new_group in new_cgroups:
            self._init_control_tree(new_group)

    def _create_node(
        self, name: str, parent: NodeControlGroup | None
    ) -> NodeControlGroup:
        """Create a NodeControlGroup."""
        return NodeControlGroup(name, parent=parent)

    def _build_path_index(self) -> None:
        """Build path index for O(1) node group lookup."""
        self._path_index.clear()
        for node in self.walk():
            path_str = str(node.path)
            # Don't strip "/" if it's the only character (root path)
            normalized = Path(path_str.rstrip("/")) if path_str != "/" else Path("/")
            self._path_index[normalized] = node

    def walk(self, root: NodeControlGroup | None = None):
        """Walk through the control tree."""
        if root is None:
            root = self.control_root
        return walk_tree(root)

    def walk_up(self, root: NodeControlGroup | None = None):
        """Walk through the control tree in reverse."""
        if root is None:
            root = self.control_root
        return walk_up_tree(root)

    def get_node_by_name(self, pattern: str) -> NodeControlGroup | None:
        """
        Find first node containing pattern in name.

        Note: This is still O(n) as it scans all nodes.

        Args:
            pattern: String to search for in node names

        Returns:
            First matching NodeControlGroup, or None
        """
        for node in self.walk():
            if pattern in node.name:
                return node
        return None

    def get_node_by_path(self, path: str | Path) -> NodeControlGroup | None:
        """
        Get node group by path in O(1) time.

        Args:
            path: Path to the node group

        Returns:
            NodeControlGroup if found, None otherwise
        """
        p = Path(path)
        path_str = str(p)
        normalized = Path(path_str.rstrip("/")) if path_str != "/" else Path("/")
        return self._path_index.get(normalized)


class VMTree(GroupedTree):
    """Tree specialized for libvirt/QEMU VM management."""

    def __init__(self, *args, **kwargs) -> None:
        """Initialize VM tree with VM tracking."""
        self.vms: dict[str, NodeVM] = {}
        super().__init__(*args, **kwargs)

    def _create_node(
        self, name: str, parent: NodeControlGroup | None
    ) -> NodeControlGroup:
        """Create VM nodes for libvirt/QEMU cgroups."""
        if self._is_vm_node(name, parent):
            vm_node = NodeVM(name, parent=parent)
            self.vms[name] = vm_node
            return vm_node
        return super()._create_node(name, parent=parent)

    def _is_vm_node(self, name: str, parent: NodeControlGroup | None) -> bool:
        """
        Check if node represents a VM.

        Args:
            name: Node name to check
            parent: Parent node

        Returns:
            True if this appears to be a VM node
        """
        return (
            "libvirt-qemu" in name
            or "machine-qemu" in name
            or (parent is not None and parent.name == "qemu")
        )

    def get_vm_node(self, name: str) -> NodeVM | None:
        """
        Get VM node by name (with common name variants).

        Tries exact match first, then common suffixes/prefixes.

        Args:
            name: VM name or UUID

        Returns:
            NodeVM if found, None otherwise
        """
        # Try exact match first
        if name in self.vms:
            return self.vms[name]

        # Try with libvirt suffix
        libvirt_name = f"{name}.libvirt-qemu"
        if libvirt_name in self.vms:
            return self.vms[libvirt_name]

        # Try with machine-qemu prefix
        machine_name = f"machine-qemu{name}"
        if machine_name in self.vms:
            return self.vms[machine_name]

        return None
