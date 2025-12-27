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

from __future__ import annotations

import errno
from pathlib import Path
from typing import Any, Protocol

from cgroupspy.contenttypes import DeviceAccess, DeviceThrottle
from cgroupspy.interfaces import (
    BaseFileInterface,
    BitFieldFile,
    CommaDashSetFile,
    DictFile,
    DictOrFlagFile,
    FlagFile,
    IntegerFile,
    IntegerListFile,
    MultiLineIntegerFile,
    SplitValueFile,
    TypedFile,
)


class NodeProtocol(Protocol):
    """Protocol defining what controllers need from a node."""

    @property
    def full_path(self) -> Path: ...

    @property
    def cgroup_version(self) -> int: ...


class Controller:
    """
    Base controller for cgroups v1/v2.

    Provides access to general files existing in all cgroups and means to
    get/set properties with automatic version detection.
    """

    # Common v1 interface files
    tasks = MultiLineIntegerFile("tasks")
    procs = MultiLineIntegerFile("cgroup.procs")
    notify_on_release = FlagFile("notify_on_release")
    clone_children = FlagFile("cgroup.clone_children")

    def __init__(self, node: NodeProtocol) -> None:
        self.node = node
        self._file_handles: dict[str, Path] = {}  # Cache file paths
        self._cached_version: int | None = None

    @property
    def version(self) -> int:
        """Cgroup version (1 or 2) for this controller (cached)."""
        if self._cached_version is None:
            self._cached_version = self.node.cgroup_version
        return self._cached_version

    def filepath(self, filename: str | Path) -> Path:
        """
        Get full path to a controller file (cached with security validation).

        Args:
            filename: Relative filename within the cgroup

        Returns:
            Absolute Path to the file

        Raises:
            ValueError: If filename contains path traversal attempts
        """
        key = str(filename)

        # Security check: Prevent path traversal attacks
        if ".." in key or key.startswith("/"):
            raise ValueError(
                f"Invalid filename {filename!r}: path traversal not allowed"
            )

        if key not in self._file_handles:
            full_path = self.node.full_path / filename

            # Additional security: Ensure result is under node.full_path
            try:
                full_path.resolve().relative_to(self.node.full_path.resolve())
            except ValueError:
                raise ValueError(
                    f"Filename {filename!r} would escape cgroup directory"
                ) from None

            self._file_handles[key] = full_path

        return self._file_handles[key]

    def list_interfaces(self) -> dict[str, BaseFileInterface]:
        """Get all available interface descriptors."""
        result: dict[str, BaseFileInterface] = {}

        for data in [self.__class__.__dict__, Controller.__dict__]:
            for k, interface in data.items():
                if isinstance(interface.__class__, type) and issubclass(
                    interface.__class__, BaseFileInterface
                ):
                    result[k] = interface

        return result

    def get_interface(self, key: str) -> BaseFileInterface | None:
        """Get a specific interface descriptor by name."""
        if key in self.__class__.__dict__:
            interface = self.__class__.__dict__[key]
        elif key in Controller.__dict__:
            interface = Controller.__dict__[key]
        else:
            return None

        if isinstance(interface.__class__, type) and issubclass(
            interface.__class__, BaseFileInterface
        ):
            return interface

        return None

    def get_property(self, filename: str | Path) -> str:
        """Read a cgroup property file."""
        try:
            return self.filepath(filename).read_text().strip()
        except FileNotFoundError:
            # File doesn't exist - return "-1" which IntegerFile converts to None
            return "-1"
        except PermissionError:
            # Permission denied - return "-1" which IntegerFile converts to None
            return "-1"

    def set_property(self, filename: str | Path, value: str) -> int:
        """Write a cgroup property file."""
        path = self.filepath(filename)
        path.write_text(str(value))
        return len(str(value))

    def get_content(self, key: str) -> Any:
        """Get parsed content for an interface property."""
        interface = self.get_interface(key)

        if interface is None or interface.writeonly:
            return None

        try:
            content = self.get_property(interface.filename)
        except OSError as e:
            if e.errno in (errno.ENOENT, errno.EACCES, errno.EINVAL):
                return None
            raise

        if not content.strip():
            return ""

        return interface.sanitize_get(content)


class CpuController(Controller):
    """
    CPU controller supporting both cgroups v1 and v2.

    v1 uses cpu.shares and cpu.cfs_quota_us/cpu.cfs_period_us
    v2 uses cpu.weight and cpu.max

    Value Constraints (for validation):
    - v1 shares: 2 to 262144 (default 1024)
    - v2 weight: 1 to 10000 (default 100)
    - quota_us: -1 (unlimited) or >= 1000
    - period_us: >= 1000 (typically 100000)
    """

    # Validation bounds
    MIN_SHARES_V1: int = 2
    MAX_SHARES_V1: int = 262144
    DEFAULT_SHARES_V1: int = 1024

    MIN_WEIGHT_V2: int = 1
    MAX_WEIGHT_V2: int = 10000
    DEFAULT_WEIGHT_V2: int = 100

    # v1 interface files
    cfs_period_us = IntegerFile("cpu.cfs_period_us")
    cfs_quota_us = IntegerFile("cpu.cfs_quota_us")
    rt_period_us = IntegerFile("cpu.rt_period_us")
    rt_runtime_us = IntegerFile("cpu.rt_runtime_us")
    shares = IntegerFile("cpu.shares")  # v1 only
    stat = DictFile("cpu.stat", readonly=True)

    # v2 interface files
    weight = IntegerFile("cpu.weight")  # v2 only (replaces shares)
    weight_nice = IntegerFile("cpu.weight.nice")  # v2 only
    max: BaseFileInterface[str] = BaseFileInterface(
        "cpu.max"
    )  # v2 only (replaces quota/period)
    pressure = DictFile("cpu.pressure", readonly=True)  # v2 only

    @property
    def effective_shares(self) -> int:
        """
        Get CPU shares (v1) or weight (v2), normalized to v1 scale.

        In v2, weight ranges from 1-10000 (default 100).
        In v1, shares range from 2-262144 (default 1024).
        Conversion: shares = (weight * 1024) / 100

        Returns:
            CPU shares value (v1 scale)
        """
        if self.version == 2:
            weight_val = self.weight
            if weight_val is None:
                return int((self.DEFAULT_WEIGHT_V2 * 1024) / 100)
            # Type narrow: weight_val is now definitely int
            assert isinstance(weight_val, int)
            # Clamp weight to valid range
            weight_clamped = max(
                self.MIN_WEIGHT_V2, min(weight_val, self.MAX_WEIGHT_V2)
            )
            return int((weight_clamped * 1024) / 100)
        shares_val = self.shares
        if shares_val is None:
            return self.DEFAULT_SHARES_V1
        # Type narrow: shares_val is now definitely int
        assert isinstance(shares_val, int)
        # Clamp shares to valid range
        shares_clamped = max(self.MIN_SHARES_V1, min(shares_val, self.MAX_SHARES_V1))
        return shares_clamped

    def set_shares_validated(self, shares: int) -> None:
        """
        Set CPU shares with bounds validation.

        Args:
            shares: CPU shares value (2-262144 for v1, auto-converts for v2)

        Raises:
            ValueError: If shares is out of valid range
        """
        if shares < self.MIN_SHARES_V1 or shares > self.MAX_SHARES_V1:
            raise ValueError(
                f"CPU shares must be between {self.MIN_SHARES_V1} and "
                f"{self.MAX_SHARES_V1}, got {shares}"
            )

        if self.version == 1:
            self.shares = shares
        else:
            # Convert shares to weight for v2
            weight = int((shares * 100) / 1024)
            weight = max(self.MIN_WEIGHT_V2, min(weight, self.MAX_WEIGHT_V2))
            self.weight = weight


class CpuAcctController(Controller):
    """
    CPU accounting controller (v1 only, integrated into CPU in v2).

    In v2, accounting stats are in cpu.stat.
    """

    acct_stat = DictFile("cpuacct.stat", readonly=True)
    usage = IntegerFile("cpuacct.usage")
    usage_percpu = IntegerListFile("cpuacct.usage_percpu", readonly=True)


class CpuSetController(Controller):
    """
    CPUSet controller for CPU and memory node assignment.

    In v2, cpuset is part of the core controllers.

    Value Constraints (for validation):
    - CPU IDs: Must be non-negative integers
    - Memory node IDs: Must be non-negative integers
    - Values should correspond to actual system CPUs/nodes
    """

    cpus = CommaDashSetFile("cpuset.cpus")
    mems = CommaDashSetFile("cpuset.mems")

    cpu_exclusive = FlagFile("cpuset.cpu_exclusive")
    mem_exclusive = FlagFile("cpuset.mem_exclusive")
    mem_hardwall = FlagFile("cpuset.mem_hardwall")
    memory_migrate = FlagFile("cpuset.memory_migrate")
    memory_pressure = FlagFile("cpuset.memory_pressure")
    memory_pressure_enabled = FlagFile("cpuset.memory_pressure_enabled")
    memory_spread_page = FlagFile("cpuset.memory_spread_page")
    memory_spread_slab = FlagFile("cpuset.memory_spread_slab")
    sched_load_balance = FlagFile("cpuset.sched_load_balance")

    sched_relax_domain_level = IntegerFile("cpuset.sched_relax_domain_level")

    def validate_cpu_set(self, cpu_set: set[int]) -> None:
        """
        Validate CPU set contains valid CPU IDs.

        Args:
            cpu_set: Set of CPU IDs

        Raises:
            ValueError: If CPU IDs are negative
        """
        if any(cpu < 0 for cpu in cpu_set):
            raise ValueError(f"CPU IDs must be non-negative, got {cpu_set}")

        # Check against system CPU count (informational warning only)
        try:
            import os

            cpu_count = os.cpu_count()
            if cpu_count and any(cpu >= cpu_count for cpu in cpu_set):
                import warnings

                warnings.warn(
                    f"CPU set {cpu_set} contains IDs >= system CPU count ({cpu_count}). "
                    "This may be valid for hotplug scenarios.",
                    UserWarning,
                    stacklevel=3,
                )
        except Exception:
            pass  # Can't validate, proceed anyway

    def validate_mem_set(self, mem_set: set[int]) -> None:
        """
        Validate memory node set.

        Args:
            mem_set: Set of NUMA memory node IDs

        Raises:
            ValueError: If memory node IDs are negative
        """
        if any(node < 0 for node in mem_set):
            raise ValueError(f"Memory node IDs must be non-negative, got {mem_set}")


class MemoryController(Controller):
    """
    Memory controller supporting both cgroups v1 and v2.

    v1 uses memory.limit_in_bytes, memory.usage_in_bytes, etc.
    v2 uses memory.max, memory.current, memory.high, memory.low, memory.min

    Value Constraints (for validation):
    - Memory limits: >= 4096 bytes (4KB minimum page size)
    - Swappiness: 0-100 (percentage)
    - Memory values should be page-aligned (4096 byte multiples)
    """

    # Validation constants
    MIN_MEMORY_BYTES: int = 4096  # 4KB minimum (typical page size)
    PAGE_SIZE: int = 4096
    MIN_SWAPPINESS: int = 0
    MAX_SWAPPINESS: int = 100

    # v1 interface files
    failcnt = IntegerFile("memory.failcnt")
    memsw_failcnt = IntegerFile("memory.memsw.failcnt")

    limit_in_bytes = IntegerFile("memory.limit_in_bytes")
    soft_limit_in_bytes = IntegerFile("memory.soft_limit_in_bytes")
    usage_in_bytes = IntegerFile("memory.usage_in_bytes")
    max_usage_in_bytes = IntegerFile("memory.max_usage_in_bytes")

    memsw_limit_in_bytes = IntegerFile("memory.memsw.limit_in_bytes")
    memsw_usage_in_bytes = IntegerFile("memory.memsw.usage_in_bytes")
    memsw_max_usage_in_bytes = IntegerFile("memory.memsw.max_usage_in_bytes")
    swappiness = IntegerFile("memory.swappiness")

    stat = DictFile("memory.stat", readonly=True)

    use_hierarchy = FlagFile("memory.use_hierarchy")
    force_empty = FlagFile("memory.force_empty")
    oom_control = DictOrFlagFile("memory.oom_control")

    move_charge_at_immigrate = BitFieldFile("memory.move_charge_at_immigrate")

    # v2 interface files
    max_v2 = IntegerFile("memory.max")  # v2 only
    current_v2 = IntegerFile("memory.current")  # v2 only (readonly)
    high_v2 = IntegerFile("memory.high")  # v2 only
    low_v2 = IntegerFile("memory.low")  # v2 only
    min_v2 = IntegerFile("memory.min")  # v2 only
    pressure_v2 = DictFile("memory.pressure", readonly=True)  # v2 only

    @property
    def effective_limit(self) -> int | None:
        """
        Get memory limit, works for both v1 and v2.

        Returns None if unlimited (v2 returns "max" as unlimited).
        """
        if self.version == 2:
            val = self.max_v2
            if val is None or isinstance(val, int):
                return val
            return None  # Should not happen with proper IntegerFile
        val = self.limit_in_bytes
        if val is None or isinstance(val, int):
            return val
        return None  # Should not happen with proper IntegerFile

    @property
    def effective_usage(self) -> int:
        """
        Get current memory usage, works for both v1 and v2.

        Returns:
            Current memory usage in bytes
        """
        if self.version == 2:
            val = self.current_v2
            if val is None:
                return 0
            return int(val) if isinstance(val, int) else 0
        val = self.usage_in_bytes
        if val is None:
            return 0
        return int(val) if isinstance(val, int) else 0

    def set_limit_validated(self, limit_bytes: int) -> None:
        """
        Set memory limit with validation and page alignment.

        Args:
            limit_bytes: Memory limit in bytes

        Raises:
            ValueError: If limit is below minimum or not page-aligned
        """
        if limit_bytes < self.MIN_MEMORY_BYTES:
            raise ValueError(
                f"Memory limit must be at least {self.MIN_MEMORY_BYTES} bytes, got {limit_bytes}"
            )

        # Warn if not page-aligned (but allow it)
        if limit_bytes % self.PAGE_SIZE != 0:
            import warnings

            warnings.warn(
                f"Memory limit {limit_bytes} is not page-aligned. "
                f"Consider using multiples of {self.PAGE_SIZE} bytes.",
                UserWarning,
                stacklevel=2,
            )

        if self.version == 1:
            self.limit_in_bytes = limit_bytes
        else:
            self.max_v2 = limit_bytes

    def validate_swappiness(self, value: int) -> None:
        """
        Validate swappiness value.

        Args:
            value: Swappiness (0-100)

        Raises:
            ValueError: If swappiness is out of range
        """
        if not (self.MIN_SWAPPINESS <= value <= self.MAX_SWAPPINESS):
            raise ValueError(
                f"Swappiness must be between {self.MIN_SWAPPINESS} and "
                f"{self.MAX_SWAPPINESS}, got {value}"
            )


class DevicesController(Controller):
    """
    Devices controller (v1 only - v2 uses eBPF programs).

    Note: In cgroups v2, device access control is managed through eBPF
    programs instead of simple allow/deny rules.
    """

    allow: TypedFile[DeviceAccess] = TypedFile(
        "devices.allow", DeviceAccess, writeonly=True
    )
    deny: TypedFile[DeviceAccess] = TypedFile(
        "devices.deny", DeviceAccess, writeonly=True
    )
    list: TypedFile[list[DeviceAccess]] = TypedFile(
        "devices.list", DeviceAccess, readonly=True, many=True
    )

    def __init__(self, node: NodeProtocol) -> None:
        super().__init__(node)
        if self.version == 2:
            import warnings

            warnings.warn(
                "DevicesController is cgroups v1 only. "
                "cgroups v2 uses eBPF programs for device access control.",
                DeprecationWarning,
                stacklevel=2,
            )


class PidsController(Controller):
    """
    PIDs controller for limiting process/thread count.

    Prevents fork bombs and enforces process quotas.
    Supported in both cgroups v1 (since Linux 4.3) and v2 (since Linux 4.5).

    Value Constraints:
    - max: >= 1 or "max" for unlimited
    - Default kernel limit depends on system configuration
    """

    # Both v1 and v2 use same interface
    max_pids = IntegerFile("pids.max")
    current = IntegerFile("pids.current", readonly=True)

    # v2 also has events file for limit hits
    events = DictFile("pids.events", readonly=True)  # v2 only

    def set_max_validated(self, max_pids: int) -> None:
        """
        Set maximum PIDs with validation.

        Args:
            max_pids: Maximum processes/threads (>= 1)

        Raises:
            ValueError: If max_pids < 1
        """
        if max_pids < 1:
            raise ValueError(f"max_pids must be >= 1, got {max_pids}")

        self.max_pids = max_pids


class FreezerController(Controller):
    """
    Freezer controller for suspending/resuming processes.

    Allows suspending all processes in a cgroup (SIGSTOP-like)
    and resuming them (SIGCONT-like).

    Useful for:
    - Checkpointing and live migration
    - Batch job scheduling
    - Debugging (pause execution)

    States:
    - v1: THAWED, FREEZING, FROZEN
    - v2: 0 (thawed) or 1 (frozen)
    """

    # v1 interface
    state = BaseFileInterface("freezer.state")  # THAWED, FREEZING, FROZEN
    self_freezing = IntegerFile("freezer.self_freezing", readonly=True)  # v1
    parent_freezing = IntegerFile("freezer.parent_freezing", readonly=True)  # v1

    # v2 interface
    freeze = IntegerFile("cgroup.freeze")  # 0 = thawed, 1 = frozen

    def freeze_processes(self) -> None:
        """Freeze (suspend) all processes in cgroup."""
        if self.version == 1:
            self.state = "FROZEN"
        else:
            self.freeze = 1

    def thaw_processes(self) -> None:
        """Thaw (resume) all processes in cgroup."""
        if self.version == 1:
            self.state = "THAWED"
        else:
            self.freeze = 0

    def is_frozen(self) -> bool:
        """Check if cgroup is currently frozen."""
        if self.version == 1:
            state = self.state
            return state == "FROZEN" if isinstance(state, str) else False
        else:
            return self.freeze == 1


class BlkIOController(Controller):
    """
    Block I/O controller.

    In v2, renamed to "io" controller with different interface files.
    """

    io_merged = SplitValueFile("blkio.io_merged", 1, int)
    io_merged_recursive = SplitValueFile("blkio.io_merged_recursive", 1, int)
    io_queued = SplitValueFile("blkio.io_queued", 1, int)
    io_queued_recursive = SplitValueFile("blkio.io_queued_recursive", 1, int)
    io_service_bytes = SplitValueFile("blkio.io_service_bytes", 1, int)
    io_service_bytes_recursive = SplitValueFile(
        "blkio.io_service_bytes_recursive", 1, int
    )
    io_serviced = SplitValueFile("blkio.io_serviced", 1, int)
    io_serviced_recursive = SplitValueFile("blkio.io_serviced_recursive", 1, int)
    io_service_time = SplitValueFile("blkio.io_service_time", 1, int)
    io_service_time_recursive = SplitValueFile(
        "blkio.io_service_time_recursive", 1, int
    )
    io_wait_time = SplitValueFile("blkio.io_wait_time", 1, int)
    io_wait_time_recursive = SplitValueFile("blkio.io_wait_time_recursive", 1, int)
    leaf_weight = IntegerFile("blkio.leaf_weight")
    reset_stats = IntegerFile("blkio.reset_stats")
    throttle_read_bps_device: TypedFile[list[DeviceThrottle]] = TypedFile(
        "blkio.throttle.read_bps_device", contenttype=DeviceThrottle, many=True
    )
    throttle_read_iops_device: TypedFile[list[DeviceThrottle]] = TypedFile(
        "blkio.throttle.read_iops_device", contenttype=DeviceThrottle, many=True
    )
    throttle_write_bps_device: TypedFile[list[DeviceThrottle]] = TypedFile(
        "blkio.throttle.write_bps_device", contenttype=DeviceThrottle, many=True
    )
    throttle_write_iops_device: TypedFile[list[DeviceThrottle]] = TypedFile(
        "blkio.throttle.write_iops_device", contenttype=DeviceThrottle, many=True
    )
    weight = IntegerFile("blkio.weight")


class NetClsController(Controller):
    """Network classifier controller."""

    class_id = IntegerFile("net_cls.classid")


class NetPrioController(Controller):
    """Network priority controller."""

    prioidx = IntegerFile("net_prio.prioidx", readonly=True)
    ifpriomap = DictFile("net_prio.ifpriomap")
