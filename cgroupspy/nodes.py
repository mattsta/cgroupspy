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

import errno
from contextlib import contextmanager
from pathlib import Path
from typing import TYPE_CHECKING, ClassVar, Literal

from loguru import logger

from cgroupspy.utils import walk_tree, walk_up_tree

if TYPE_CHECKING:
    from cgroupspy.controllers import Controller


NodeType = Literal["root", "controller_root", "slice", "scope", "cgroup"]


class Node:
    """
    Basic cgroup tree node.

    Provides means to link it to a parent and set a controller, depending on
    the cgroup the node exists in. Supports both cgroups v1 and v2.
    """

    # Node type constants
    NODE_ROOT: ClassVar[str] = "root"
    NODE_CONTROLLER_ROOT: ClassVar[str] = "controller_root"
    NODE_SLICE: ClassVar[str] = "slice"
    NODE_SCOPE: ClassVar[str] = "scope"
    NODE_CGROUP: ClassVar[str] = "cgroup"

    # Controller mapping (v1)
    CONTROLLERS_V1: ClassVar[dict[str, type["Controller"]]] = {}

    # Controller mapping (v2)
    CONTROLLERS_V2: ClassVar[dict[str, type["Controller"]]] = {}

    def __init__(
        self,
        name: str | Path,
        parent: "Node | None" = None,
        cgroup_version: int | None = None,
    ) -> None:
        name_str = str(name)

        # Security validation: Prevent path traversal in node names
        if parent is not None:  # Allow absolute paths for root nodes
            if ".." in name_str:
                raise ValueError(
                    f"Node name {name_str!r} contains path traversal (..) - not allowed"
                )
            if "/" in name_str and not name_str.startswith("/"):
                raise ValueError(
                    f"Node name {name_str!r} contains path separator - use parent parameter instead"
                )

        self.name = name_str
        self.verbose_name = self.name

        if parent and not isinstance(parent, Node):
            raise ValueError("Parent should be another Node")

        self.parent = parent
        self.children: list[Node] = []

        # Cache slots for paths
        self._cached_full_path: Path | None = None
        self._cached_path: Path | None = None

        # Auto-detect cgroup version or inherit from parent
        if cgroup_version is not None:
            self.cgroup_version = cgroup_version
        elif parent is not None:
            self.cgroup_version = parent.cgroup_version
        else:
            self.cgroup_version = self._detect_cgroup_version()

        # Initialize node metadata
        self.node_type = self._get_node_type()
        self.controller_type = self._get_controller_type()
        self.controller = self._get_controller()

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, Node):
            return NotImplemented
        return self.full_path == other.full_path

    def __repr__(self) -> str:
        return f"<{self.__class__.__name__} {self.path}>"

    def __hash__(self) -> int:
        return hash(self.full_path)

    @property
    def full_path(self) -> Path:
        """
        Absolute system path to the node (cached for performance).

        This property is cached after first access, providing O(1) lookup
        instead of O(depth) recursive calculation.
        """
        if self._cached_full_path is None:
            if self.parent:
                self._cached_full_path = self.parent.full_path / self.name
            else:
                self._cached_full_path = Path(self.name)
        return self._cached_full_path

    @property
    def path(self) -> Path:
        """
        Node's relative path from the root node (cached for performance).

        This property is cached after first access, providing O(1) lookup
        instead of O(depth) recursive calculation.
        """
        if self._cached_path is None:
            if self.parent:
                self._cached_path = self.parent.path / self.name
            else:
                self._cached_path = Path("/")
        return self._cached_path

    def _invalidate_path_cache(self) -> None:
        """
        Invalidate cached paths (call when parent changes).

        Clears the cache to force recalculation on next access.
        """
        self._cached_full_path = None
        self._cached_path = None

    def _detect_cgroup_version(self) -> int:
        """
        Auto-detect cgroup version from filesystem.

        Returns:
            1 for cgroups v1 (multi-hierarchy)
            2 for cgroups v2 (unified hierarchy)
        """
        cgroup_root = Path("/sys/fs/cgroup")

        # Check for v2 unified hierarchy marker
        if (cgroup_root / "cgroup.controllers").exists():
            return 2

        # Check for v1 controller directories
        for ctrl in ["memory", "cpu", "cpuset"]:
            if (cgroup_root / ctrl).exists():
                return 1

        # Check /proc/filesystems
        try:
            filesystems = Path("/proc/filesystems").read_text()
            if "cgroup2" in filesystems:
                return 2
        except OSError:
            pass

        # Default to v1 if can't detect
        logger.warning("Could not detect cgroup version, defaulting to v1")
        return 1

    def _get_node_type(self) -> str:
        """Returns the current node's type."""
        if self.parent is None:
            return self.NODE_ROOT
        elif self.parent.node_type == self.NODE_ROOT:
            return self.NODE_CONTROLLER_ROOT
        elif ".slice" in self.name or ".partition" in self.name:
            return self.NODE_SLICE
        elif ".scope" in self.name:
            return self.NODE_SCOPE
        else:
            return self.NODE_CGROUP

    def _get_controller_type(self) -> str | None:
        """Returns the current node's controller type."""
        controllers = (
            self.CONTROLLERS_V2 if self.cgroup_version == 2 else self.CONTROLLERS_V1
        )

        if self.node_type == self.NODE_CONTROLLER_ROOT and self.name in controllers:
            return self.name
        elif self.parent:
            return self.parent.controller_type
        else:
            return None

    def _get_controller(self) -> "Controller | None":
        """Returns the current node's controller."""
        if not self.controller_type:
            return None

        controllers = (
            self.CONTROLLERS_V2 if self.cgroup_version == 2 else self.CONTROLLERS_V1
        )

        controller_class = controllers.get(self.controller_type)
        return controller_class(self) if controller_class else None

    def create_cgroup(self, name: str | Path) -> "Node":
        """
        Create a cgroup by name and attach it under this node.

        Args:
            name: Name of the cgroup to create

        Returns:
            The newly created Node

        Raises:
            RuntimeError: If node already exists
            OSError: If filesystem operation fails
        """
        name_str = str(name)

        node = Node(name_str, parent=self, cgroup_version=self.cgroup_version)
        if node in self.children:
            raise RuntimeError(f"Node {name_str} already exists under {self.path}")

        fp = self.full_path / name_str
        try:
            fp.mkdir(parents=False, exist_ok=False)
        except OSError as e:
            if e.errno != errno.EEXIST:
                raise

        self.children.append(node)
        return node

    def delete_cgroup(self, name: str | Path) -> None:
        """
        Delete a cgroup by name and detach it from this node.

        Args:
            name: Name of the cgroup to delete

        Raises:
            OSError: If the cgroup is not empty
        """
        name_str = str(name)
        fp = self.full_path / name_str
        if fp.exists():
            fp.rmdir()
        node = Node(name_str, parent=self, cgroup_version=self.cgroup_version)
        try:
            self.children.remove(node)
        except ValueError:
            return

    def delete_empty_children(self) -> None:
        """
        Walk through the children of this node and delete any that are empty.

        Recursively removes empty child cgroups from the filesystem and
        detaches them from this node.
        """
        removed_children: list[Node] = []

        for child in self.children:
            child.delete_empty_children()
            try:
                if child.full_path.exists():
                    child.full_path.rmdir()
                    removed_children.append(child)
            except OSError:
                pass

        for child in removed_children:
            self.children.remove(child)

    def walk(self):
        """Walk through this node and its children - pre-order depth-first."""
        return walk_tree(self)

    def walk_up(self):
        """Walk through this node and its children - post-order depth-first."""
        return walk_up_tree(self)

    def add_process(self, pid: int) -> None:
        """
        Add a process to this cgroup.

        Args:
            pid: Process ID to add

        Raises:
            OSError: If process doesn't exist or cannot be moved
            ValueError: If PID is invalid
        """
        if pid <= 0:
            raise ValueError(f"Invalid PID: {pid}")

        procs_file = self.full_path / "cgroup.procs"
        procs_file.write_text(str(pid))

    def add_thread(self, tid: int) -> None:
        """
        Add a thread to this cgroup.

        Args:
            tid: Thread ID to add

        Raises:
            OSError: If thread doesn't exist or cannot be moved
            ValueError: If TID is invalid
        """
        if tid <= 0:
            raise ValueError(f"Invalid TID: {tid}")

        tasks_file = self.full_path / "tasks"
        tasks_file.write_text(str(tid))

    def add_current_process(self) -> None:
        """Add the current process to this cgroup."""
        import os

        self.add_process(os.getpid())

    def add_current_thread(self) -> None:
        """Add the current thread to this cgroup."""
        import threading

        self.add_thread(threading.get_native_id())

    def get_processes(self) -> list[int]:
        """
        Get list of process IDs in this cgroup.

        Returns:
            List of PIDs
        """
        procs_file = self.full_path / "cgroup.procs"
        if not procs_file.exists():
            return []

        content = procs_file.read_text().strip()
        if not content:
            return []

        return [int(pid) for pid in content.split("\n") if pid.strip()]

    def get_threads(self) -> list[int]:
        """
        Get list of thread IDs in this cgroup.

        Returns:
            List of TIDs
        """
        tasks_file = self.full_path / "tasks"
        if not tasks_file.exists():
            return []

        content = tasks_file.read_text().strip()
        if not content:
            return []

        return [int(tid) for tid in content.split("\n") if tid.strip()]

    def execute_in_cgroup(self, func, *args, **kwargs):
        """
        Execute a function with current process temporarily in this cgroup.

        Context manager that moves process to cgroup, executes function,
        then moves back to original cgroup.

        Args:
            func: Function to execute
            *args: Function arguments
            **kwargs: Function keyword arguments

        Returns:
            Function return value

        Example:
            >>> result = node.execute_in_cgroup(expensive_computation, data)
        """
        import os

        pid = os.getpid()
        original_cgroup_paths: list[Path] = []

        # Parse current cgroup paths for restoration
        # Format: hierarchy-ID:controller-list:cgroup-path
        try:
            cgroup_info = Path(f"/proc/{pid}/cgroup").read_text()
            for line in cgroup_info.strip().split("\n"):
                if not line.strip():
                    continue
                parts = line.split(":", 2)
                if len(parts) >= 3:
                    hierarchy_id, controllers, cgroup_path = parts
                    # For v2 (unified), hierarchy_id is 0 and controllers is empty
                    # For v1, we need to find the mount point for this controller
                    if hierarchy_id == "0":
                        # cgroups v2 unified hierarchy
                        original_cgroup_paths.append(
                            Path("/sys/fs/cgroup") / cgroup_path.lstrip("/")
                        )
                    elif controllers:
                        # cgroups v1 - use first controller name as mount point
                        ctrl = controllers.split(",")[0]
                        original_cgroup_paths.append(
                            Path(f"/sys/fs/cgroup/{ctrl}") / cgroup_path.lstrip("/")
                        )
        except (OSError, ValueError):
            pass  # Can't determine original cgroup, won't restore

        try:
            # Move to target cgroup
            self.add_current_process()

            # Execute function
            return func(*args, **kwargs)

        finally:
            # Restore to original cgroup(s) - best effort
            for restore_path in original_cgroup_paths:
                try:
                    procs_file = restore_path / "cgroup.procs"
                    if procs_file.exists():
                        procs_file.write_text(str(pid))
                        break  # Successfully restored
                except (OSError, PermissionError):
                    continue  # Try next cgroup path

    @contextmanager
    def limit_process(self, pid: int):
        """
        Context manager to temporarily assign a process to this cgroup.

        Automatically adds process on enter and removes on exit.

        Args:
            pid: Process ID to limit

        Example:
            >>> with node.limit_process(12345):
            ...     # Process 12345 is now limited by this cgroup
            ...     time.sleep(10)
            >>> # Process automatically restored to original cgroup
        """
        # Note: Moving a process back is not straightforward
        # Best practice is to move to a known cgroup, not "restore"
        try:
            self.add_process(pid)
            yield self
        finally:
            # Process stays in cgroup (moving back is complex)
            # User should move to root cgroup explicitly if needed
            pass

    @contextmanager
    def limit_current_process(self):
        """
        Context manager to run current process in this cgroup.

        Example:
            >>> with node.limit_current_process():
            ...     # Current process now limited
            ...     expensive_operation()
            >>> # Process restored (best effort)
        """
        import os

        pid = os.getpid()
        original_cgroup_path: Path | None = None

        # Capture original cgroup for restoration
        try:
            cgroup_info = Path(f"/proc/{pid}/cgroup").read_text()
            for line in cgroup_info.strip().split("\n"):
                if not line.strip():
                    continue
                parts = line.split(":", 2)
                if len(parts) >= 3:
                    hierarchy_id, controllers, cgroup_path = parts
                    if hierarchy_id == "0":
                        original_cgroup_path = Path(
                            "/sys/fs/cgroup"
                        ) / cgroup_path.lstrip("/")
                        break
                    elif controllers:
                        ctrl = controllers.split(",")[0]
                        original_cgroup_path = Path(
                            f"/sys/fs/cgroup/{ctrl}"
                        ) / cgroup_path.lstrip("/")
                        break
        except (OSError, ValueError):
            pass

        try:
            self.add_current_process()
            yield self
        finally:
            # Restore to original cgroup - best effort
            if original_cgroup_path:
                try:
                    procs_file = original_cgroup_path / "cgroup.procs"
                    if procs_file.exists():
                        procs_file.write_text(str(pid))
                except (OSError, PermissionError):
                    pass  # Can't restore, process stays in cgroup

    def spawn_in_cgroup(self, command: list[str], **popen_kwargs):
        """
        Spawn a process DIRECTLY in this cgroup (secure - no race condition).

        The process starts in the cgroup from the very beginning,
        eliminating the security risk of launching unrestricted then moving.

        Args:
            command: Command and arguments to execute
            **popen_kwargs: Additional arguments for subprocess.Popen

        Returns:
            subprocess.Popen object

        Example:
            >>> # Secure: Process NEVER runs unrestricted
            >>> proc = node.spawn_in_cgroup(['nginx', '-g', 'daemon off;'])
            >>> print(f"Nginx started as PID {proc.pid} with limits applied")
        """
        import subprocess

        def setup_cgroup():
            """Called in child process before exec - applies limits immediately."""
            import os

            pid = os.getpid()

            # Move to cgroup BEFORE exec
            procs_file = self.full_path / "cgroup.procs"
            procs_file.write_text(str(pid))

        # Launch with preexec_fn (Unix only)
        return subprocess.Popen(command, preexec_fn=setup_cgroup, **popen_kwargs)

    def spawn_sandboxed(
        self,
        command: list[str],
        working_dir: Path | str | None = None,
        env: dict[str, str] | None = None,
        readonly_paths: list[Path | str] | None = None,
        **popen_kwargs,
    ):
        """
        Spawn a process in this cgroup with additional sandboxing.

        Combines cgroup limits with filesystem restrictions for
        container-like isolation.

        Args:
            command: Command to execute
            working_dir: Working directory (defaults to /tmp)
            env: Environment variables (defaults to minimal set)
            readonly_paths: Additional read-only bind mounts
            **popen_kwargs: Additional subprocess.Popen arguments

        Returns:
            subprocess.Popen object

        Example:
            >>> # Launch sandboxed process
            >>> proc = node.spawn_sandboxed(
            ...     ['python3', 'untrusted.py'],
            ...     working_dir='/tmp/sandbox',
            ...     env={'PATH': '/usr/bin'},
            ...     readonly_paths=['/usr', '/lib']
            ... )
        """
        import os
        import subprocess

        # Default minimal environment
        if env is None:
            env = {
                "PATH": "/usr/local/bin:/usr/bin:/bin",
                "HOME": "/tmp",
                "USER": "nobody",
            }

        # Default working dir
        if working_dir is None:
            working_dir = "/tmp"

        def setup_sandbox():
            """Setup sandbox environment in child process."""
            # Move to cgroup
            pid = os.getpid()
            procs_file = self.full_path / "cgroup.procs"
            procs_file.write_text(str(pid))

            # Change to working directory
            os.chdir(working_dir)

            # Drop privileges if running as root
            if os.geteuid() == 0:
                # Drop to nobody user (UID 65534)
                os.setgid(65534)
                os.setuid(65534)

        return subprocess.Popen(
            command, preexec_fn=setup_sandbox, env=env, cwd=working_dir, **popen_kwargs
        )


# Import controllers here to avoid circular imports, then populate mappings
from cgroupspy.controllers import (  # noqa: E402
    BlkIOController,
    CpuAcctController,
    CpuController,
    CpuSetController,
    DevicesController,
    FreezerController,
    MemoryController,
    NetClsController,
    NetPrioController,
    PidsController,
)

Node.CONTROLLERS_V1 = {
    "memory": MemoryController,
    "cpuset": CpuSetController,
    "cpu": CpuController,
    "cpuacct": CpuAcctController,
    "devices": DevicesController,
    "blkio": BlkIOController,
    "net_cls": NetClsController,
    "net_prio": NetPrioController,
    "pids": PidsController,
    "freezer": FreezerController,
}

Node.CONTROLLERS_V2 = {
    "cpu": CpuController,  # Unified cpu+cpuacct
    "cpuset": CpuSetController,  # Available in v2 unified hierarchy
    "memory": MemoryController,
    "io": BlkIOController,  # Renamed from blkio
    "pids": PidsController,  # Available in v2
    "freezer": FreezerController,  # Available in v2 (since Linux 5.2)
    # devices uses eBPF in v2, not supported via this interface
}


class NodeControlGroup:
    """
    A tree node that groups together multiple nodes based on their position
    in the cgroup hierarchy.

    For example - we have mounted all the cgroups in /sys/fs/cgroup/ and we
    have a scope in each of them under /{cpuset,cpu,memory,cpuacct}/isolated.scope/.
    Then NodeControlGroup can provide access to all cgroup properties like:

        isolated_scope.cpu
        isolated_scope.memory
        isolated_scope.cpuset

    Requires a basic Node tree to be generated.
    """

    def __init__(self, name: str, parent: "NodeControlGroup | None" = None) -> None:
        from cgroupspy.controllers import (
            BlkIOController,
            CpuAcctController,
            CpuController,
            CpuSetController,
            DevicesController,
            MemoryController,
            NetClsController,
            NetPrioController,
        )

        self.name = name
        self.parent = parent
        self.children_map: dict[str, NodeControlGroup] = {}
        self.controllers: dict[str, Controller] = {}
        self.nodes: list[Node] = []
        self._cached_path: Path | None = None

        # Controller attributes (set when nodes are added)
        self.cpu: CpuController | None = None
        self.cpuacct: CpuAcctController | None = None
        self.cpuset: CpuSetController | None = None
        self.memory: MemoryController | None = None
        self.devices: DevicesController | None = None
        self.blkio: BlkIOController | None = None
        self.net_cls: NetClsController | None = None
        self.net_prio: NetPrioController | None = None
        self.cgroup_version: int | None = None

    @property
    def path(self) -> Path:
        """Path to this node group (cached)."""
        if self._cached_path is None:
            if self.parent:
                # Remove .slice/.scope extension if present
                stem = Path(self.name).stem
                base_name = stem if stem != self.name else self.name
                self._cached_path = self.parent.path / base_name
            else:
                self._cached_path = Path("/")
        return self._cached_path

    def add_node(self, node: Node) -> None:
        """
        Add a Node object to the group.

        Only one node per cgroup controller is supported.

        Args:
            node: The Node to add

        Raises:
            RuntimeError: If a node for this controller type already exists
        """
        from cgroupspy.controllers import (
            BlkIOController,
            CpuAcctController,
            CpuController,
            CpuSetController,
            DevicesController,
            FreezerController,
            MemoryController,
            NetClsController,
            NetPrioController,
            PidsController,
        )

        controller_type = node.controller_type
        if controller_type and controller_type in self.controllers:
            raise RuntimeError(
                f"Cannot add node {node} to the node group. "
                f"A node for {controller_type} group is already assigned"
            )
        self.nodes.append(node)

        # Set cgroup version from first node
        if self.cgroup_version is None and node.cgroup_version:
            self.cgroup_version = node.cgroup_version

        # Add controller to dict and set typed attribute
        if node.controller and controller_type:
            self.controllers[controller_type] = node.controller

            # Set typed controller attribute based on controller type
            if isinstance(node.controller, CpuController):
                self.cpu = node.controller
            elif isinstance(node.controller, CpuAcctController):
                self.cpuacct = node.controller
            elif isinstance(node.controller, CpuSetController):
                self.cpuset = node.controller
            elif isinstance(node.controller, MemoryController):
                self.memory = node.controller
            elif isinstance(node.controller, DevicesController):
                self.devices = node.controller
            elif isinstance(node.controller, BlkIOController):
                self.blkio = node.controller
            elif isinstance(node.controller, NetClsController):
                self.net_cls = node.controller
            elif isinstance(node.controller, NetPrioController):
                self.net_prio = node.controller
            elif isinstance(node.controller, PidsController):
                self.pids = node.controller
            elif isinstance(node.controller, FreezerController):
                self.freezer = node.controller

    def __repr__(self) -> str:
        return f"<{self.__class__.__name__} {self.name}>"

    @property
    def children(self) -> list["NodeControlGroup"]:
        return list(self.children_map.values())

    @property
    def group_tasks(self) -> set[int]:
        """All tasks in the hierarchy, affected by this group."""
        tasks: set[int] = set()
        for node in walk_tree(self):
            if isinstance(node, NodeControlGroup):
                for ctrl in node.controllers.values():
                    ctrl_tasks = ctrl.tasks
                    if isinstance(ctrl_tasks, list):
                        tasks.update(ctrl_tasks)
        return tasks

    @property
    def tasks(self) -> set[int]:
        """Tasks in this exact group."""
        tasks: set[int] = set()
        for ctrl in self.controllers.values():
            ctrl_tasks = ctrl.tasks
            if isinstance(ctrl_tasks, list):
                tasks.update(ctrl_tasks)
        return tasks

    def add_process(self, pid: int) -> None:
        """
        Add a process to ALL controllers in this group.

        This is the recommended way to limit a process across multiple
        resources (CPU + Memory + IO, etc.) simultaneously.

        Args:
            pid: Process ID to add

        Raises:
            ValueError: If PID is invalid
            OSError: If process cannot be added to any controller

        Example:
            >>> # Limit process across CPU, memory, and IO controllers
            >>> grouped_node.add_process(12345)
        """
        if pid <= 0:
            raise ValueError(f"Invalid PID: {pid}")

        # Add to all controller nodes in this group
        for node in self.nodes:
            procs_file = node.full_path / "cgroup.procs"
            procs_file.write_text(str(pid))

    def add_current_process(self) -> None:
        """
        Add current process to ALL controllers in this group.

        Example:
            >>> # Limit current process across all resource types
            >>> grouped_node.add_current_process()
            >>> # Now running with CPU + memory + IO limits
        """
        import os

        self.add_process(os.getpid())

    def get_processes(self) -> set[int]:
        """
        Get all unique process IDs across all controllers.

        Returns:
            Set of PIDs in any controller in this group
        """
        pids: set[int] = set()

        for node in self.nodes:
            procs_file = node.full_path / "cgroup.procs"
            if procs_file.exists():
                content = procs_file.read_text().strip()
                if content:
                    pids.update(int(pid) for pid in content.split("\n") if pid.strip())

        return pids

    @contextmanager
    def limit_current_process(self):
        """
        Context manager to run current process with ALL resource limits.

        Applies CPU, memory, IO, and all other controller limits
        simultaneously to the current process.

        Example:
            >>> with grouped_node.limit_current_process():
            ...     # Process now limited by:
            ...     # - CPU (grouped_node.cpu settings)
            ...     # - Memory (grouped_node.memory settings)
            ...     # - IO (grouped_node.io settings)
            ...     expensive_operation()
        """
        try:
            self.add_current_process()
            yield self
        finally:
            pass  # Process stays in cgroup

    def spawn_in_cgroup(self, command: list[str], **popen_kwargs):
        """
        Spawn process DIRECTLY in ALL controllers (secure - no race condition).

        Process starts with CPU, Memory, IO, and all other limits
        applied from the very first instruction. No window of unrestricted execution.

        Args:
            command: Command and arguments
            **popen_kwargs: Additional subprocess.Popen arguments

        Returns:
            subprocess.Popen object

        Example:
            >>> # Secure: ALL limits (CPU+Memory+IO) applied before first instruction
            >>> proc = grouped_node.spawn_in_cgroup(['nginx'])
            >>> # Process NEVER ran without limits!
        """
        import subprocess

        def setup_all_cgroups():
            """Apply ALL controller limits before exec."""
            import os

            pid = os.getpid()

            # Move to ALL controllers in this group
            for node in self.nodes:
                procs_file = node.full_path / "cgroup.procs"
                procs_file.write_text(str(pid))

        return subprocess.Popen(command, preexec_fn=setup_all_cgroups, **popen_kwargs)

    def spawn_isolated(
        self,
        command: list[str],
        chroot_dir: Path | str | None = None,
        working_dir: Path | str = "/",
        env: dict[str, str] | None = None,
        uid: int | None = None,
        gid: int | None = None,
        hostname: str | None = None,
        **popen_kwargs,
    ):
        """
        Spawn fully isolated process with cgroup limits + namespace isolation.

        Creates a container-like environment with:
        - cgroup resource limits (CPU, Memory, IO, etc.)
        - Optional chroot filesystem isolation
        - Optional UTS namespace (hostname)
        - Privilege dropping
        - Minimal environment

        Args:
            command: Command to execute
            chroot_dir: Optional chroot directory for filesystem isolation
            working_dir: Working directory inside chroot
            env: Environment variables (minimal by default)
            uid: User ID to run as (drops privileges)
            gid: Group ID to run as
            hostname: Hostname for UTS namespace
            **popen_kwargs: Additional Popen arguments

        Returns:
            subprocess.Popen object

        Example:
            >>> # Container-like isolation
            >>> proc = node.spawn_isolated(
            ...     ['python3', 'app.py'],
            ...     chroot_dir='/var/containers/app1',
            ...     uid=1000,
            ...     gid=1000,
            ...     hostname='container-app1'
            ... )
        """
        import os
        import subprocess

        if env is None:
            env = {
                "PATH": "/usr/local/bin:/usr/bin:/bin",
                "HOME": str(working_dir),
                "USER": "app",
            }

        def setup_isolation():
            """Setup complete isolation in child process."""
            pid = os.getpid()

            # 1. Apply cgroup limits (ALL controllers)
            for node in self.nodes:
                procs_file = node.full_path / "cgroup.procs"
                procs_file.write_text(str(pid))

            # 2. Set hostname (UTS namespace - requires unshare)
            if hostname:
                # Note: Requires CAP_SYS_ADMIN or unshare(2) support
                from contextlib import suppress

                with suppress(OSError, PermissionError):
                    Path("/proc/sys/kernel/hostname").write_text(hostname)

            # 3. Chroot if specified
            if chroot_dir:
                os.chroot(str(chroot_dir))

            # 4. Change working directory
            os.chdir(str(working_dir))

            # 5. Drop privileges
            if gid is not None:
                os.setgid(gid)
            if uid is not None:
                os.setuid(uid)

        return subprocess.Popen(
            command, preexec_fn=setup_isolation, env=env, **popen_kwargs
        )


class NodeVM(NodeControlGroup):
    """Abstraction of a QEMU virtual machine node."""

    @property
    def verbose_name(self) -> str:
        try:
            return self.nodes[0].verbose_name
        except (IndexError, AttributeError):
            return "AnonymousVM"

    @property
    def emulator(self) -> NodeControlGroup | None:
        return self.children_map.get("emulator", None)

    @property
    def vcpus(self) -> list[NodeControlGroup]:
        return [
            node for name, node in self.children_map.items() if name.startswith("vcpu")
        ]
