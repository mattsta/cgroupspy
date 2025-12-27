"""
cgroupspy System Supervisor - systemd replacement with cgroup integration.

Complete process supervision with:
- TOML-based container specs
- Health checking
- Automatic restarts
- Supervision trees
- Event callback system
- Clean self-managing API
"""

import asyncio
import inspect
import subprocess
import threading
import time
from collections.abc import Callable
from contextlib import contextmanager
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any

try:
    import tomllib  # Python 3.11+
except ImportError:
    import tomli as tomllib  # type: ignore[import-not-found, no-redef]

from loguru import logger

from cgroupspy.contenttypes import DeviceAccess, DeviceThrottle
from cgroupspy.nodes import NodeControlGroup
from cgroupspy.trees import GroupedTree


class EventType(Enum):
    """System events that can trigger callbacks."""

    SERVICE_STARTING = "service_starting"
    SERVICE_STARTED = "service_started"
    SERVICE_STOPPING = "service_stopping"
    SERVICE_STOPPED = "service_stopped"
    SERVICE_FAILED = "service_failed"
    SERVICE_RESTARTING = "service_restarting"
    SERVICE_RESTARTED = "service_restarted"
    HEALTH_CHECK_FAILED = "health_check_failed"
    HEALTH_CHECK_PASSED = "health_check_passed"
    RESOURCE_THRESHOLD = "resource_threshold"
    DEPENDENCY_FAILED = "dependency_failed"
    SCALE_OUT = "scale_out"
    SCALE_IN = "scale_in"


@dataclass
class Event:
    """
    System event with complete context.

    Includes ALL relevant data about the event:
    - Process IDs (current and previous)
    - Timing information (start time, uptime, previous runtime)
    - Host details
    - Resource usage
    - Reason for event
    """

    event_type: EventType
    service_name: str
    timestamp: float

    # Process information
    pid: int | None = None
    previous_pid: int | None = None

    # Timing information
    start_time: float | None = None
    previous_start_time: float | None = None
    uptime_seconds: float | None = None
    previous_runtime_seconds: float | None = None

    # Host information
    hostname: str | None = None
    cgroup_path: str | None = None

    # Resource information
    cpu_shares: int | None = None
    memory_usage_mb: float | None = None
    memory_limit_mb: float | None = None

    # Event context
    reason: str | None = None
    exit_code: int | None = None
    error: str | None = None
    additional_context: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict:
        """Export event as dict with all context."""
        return {
            "event_type": self.event_type.value,
            "service_name": self.service_name,
            "timestamp": self.timestamp,
            "process": {
                "pid": self.pid,
                "previous_pid": self.previous_pid,
            },
            "timing": {
                "start_time": self.start_time,
                "previous_start_time": self.previous_start_time,
                "uptime_seconds": self.uptime_seconds,
                "previous_runtime_seconds": self.previous_runtime_seconds,
            },
            "host": {
                "hostname": self.hostname,
                "cgroup_path": self.cgroup_path,
            },
            "resources": {
                "cpu_shares": self.cpu_shares,
                "memory_usage_mb": self.memory_usage_mb,
                "memory_limit_mb": self.memory_limit_mb,
            },
            "context": {
                "reason": self.reason,
                "exit_code": self.exit_code,
                "error": self.error,
                **self.additional_context,
            },
        }


class EventBus:
    """
    Event callback system with auto-detection of async/sync handlers.

    Allows attaching callbacks to system events for monitoring,
    notifications, custom logic, etc.
    """

    def __init__(self):
        self.handlers: dict[EventType, list[Callable]] = {}
        self._async_loop: asyncio.AbstractEventLoop | None = None

    def on(self, event_type: EventType, handler: Callable) -> None:
        """
        Register event handler.

        Automatically detects if handler is async or sync.

        Args:
            event_type: Event type to listen for
            handler: Callback function (sync or async)

        Example:
            >>> def on_restart(event: Event):
            ...     print(f"Service {event.service_name} restarted!")
            >>> bus.on(EventType.SERVICE_RESTARTED, on_restart)

            >>> async def async_notify(event: Event):
            ...     await send_to_slack(event)
            >>> bus.on(EventType.SERVICE_FAILED, async_notify)
        """
        if event_type not in self.handlers:
            self.handlers[event_type] = []

        self.handlers[event_type].append(handler)

        handler_type = "async" if inspect.iscoroutinefunction(handler) else "sync"
        logger.debug(f"Registered {handler_type} handler for {event_type.value}")

    def emit(self, event: Event) -> None:
        """
        Emit event to all registered handlers.

        Automatically runs async handlers in event loop, sync handlers directly.

        Args:
            event: Event to emit
        """
        if event.event_type not in self.handlers:
            return

        for handler in self.handlers[event.event_type]:
            try:
                if inspect.iscoroutinefunction(handler):
                    # Async handler
                    self._run_async_handler(handler, event)
                else:
                    # Sync handler
                    handler(event)

            except Exception as e:
                logger.error(f"Event handler error: {e}")

    def _run_async_handler(self, handler: Callable, event: Event):
        """Run async handler in event loop."""
        try:
            # Try to get running loop
            loop = asyncio.get_running_loop()
            loop.create_task(handler(event))
        except RuntimeError:
            # No running loop - run in thread
            def run_async():
                asyncio.run(handler(event))

            thread = threading.Thread(target=run_async, daemon=True)
            thread.start()


class RestartPolicy(Enum):
    """Process restart policies."""

    NO = "no"  # Never restart
    ALWAYS = "always"  # Always restart
    ON_FAILURE = "on-failure"  # Restart only on non-zero exit
    UNLESS_STOPPED = "unless-stopped"  # Restart unless explicitly stopped


class ProcessState(Enum):
    """Process states."""

    STOPPED = "stopped"
    STARTING = "starting"
    RUNNING = "running"
    STOPPING = "stopping"
    FAILED = "failed"
    RESTARTING = "restarting"


@dataclass
class ContainerSpec:
    """
    Container specification parsed from TOML.

    Defines all aspects of a containerized process including
    resources, security, and runtime configuration.
    """

    # Identity
    name: str
    description: str = ""

    # Execution
    command: list[str] = field(default_factory=list)
    args: list[str] = field(default_factory=list)
    working_dir: str = "/"
    user: int = 65534  # nobody
    group: int = 65534  # nogroup

    # Resources
    cpu_shares: int = 1024
    cpu_quota_percent: int | None = None  # None = unlimited
    memory_limit_mb: int = 512
    memory_swap_mb: int = 0
    disk_read_mb_s: int = 100
    disk_write_mb_s: int = 50
    io_weight: int = 500
    pids_max: int = 100

    # Isolation
    chroot_dir: str | None = None
    hostname: str | None = None
    mount_proc: bool = True
    mount_sys: bool = False

    # Devices
    devices_deny_all: bool = True
    devices_allow: list[str] = field(
        default_factory=lambda: [
            "c:1:3:rwm",  # /dev/null
            "c:1:5:rwm",  # /dev/zero
            "c:1:8:rm",  # /dev/random
            "c:1:9:rm",  # /dev/urandom
        ]
    )

    # Environment
    environment: dict[str, str] = field(default_factory=dict)

    # Supervision
    restart_policy: str = "on-failure"
    restart_delay_seconds: int = 5
    max_restarts: int = 5
    restart_window_seconds: int = 60

    # Health checks
    health_check_command: list[str] | None = None
    health_check_interval_seconds: int = 30
    health_check_timeout_seconds: int = 5
    health_check_retries: int = 3

    # Dependencies
    depends_on: list[str] = field(default_factory=list)
    required_by: list[str] = field(default_factory=list)

    @classmethod
    def from_toml(cls, path: Path) -> "ContainerSpec":
        """
        Load container spec from TOML file.

        Args:
            path: Path to .toml spec file

        Returns:
            ContainerSpec instance

        Example TOML:
            [container]
            name = "web-server"
            command = ["nginx", "-g", "daemon off;"]

            [resources]
            cpu_shares = 2048
            memory_limit_mb = 1024

            [isolation]
            chroot_dir = "/containers/nginx/rootfs"
        """
        with Path(path).open("rb") as f:
            data = tomllib.load(f)

        # Parse container section
        container = data.get("container", {})
        resources = data.get("resources", {})
        isolation = data.get("isolation", {})
        devices = data.get("devices", {})
        environment = data.get("environment", {})
        supervision = data.get("supervision", {})
        health = data.get("health", {})
        depends = data.get("depends", {})

        return cls(
            # Identity
            name=container.get("name", "unnamed"),
            description=container.get("description", ""),
            # Execution
            command=container.get("command", []),
            args=container.get("args", []),
            working_dir=container.get("working_dir", "/"),
            user=container.get("user", 65534),
            group=container.get("group", 65534),
            # Resources
            cpu_shares=resources.get("cpu_shares", 1024),
            cpu_quota_percent=resources.get("cpu_quota_percent"),
            memory_limit_mb=resources.get("memory_limit_mb", 512),
            memory_swap_mb=resources.get("memory_swap_mb", 0),
            disk_read_mb_s=resources.get("disk_read_mb_s", 100),
            disk_write_mb_s=resources.get("disk_write_mb_s", 50),
            io_weight=resources.get("io_weight", 500),
            pids_max=resources.get("pids_max", 100),
            # Isolation
            chroot_dir=isolation.get("chroot_dir"),
            hostname=isolation.get("hostname"),
            mount_proc=isolation.get("mount_proc", True),
            mount_sys=isolation.get("mount_sys", False),
            # Devices
            devices_deny_all=devices.get("deny_all", True),
            devices_allow=devices.get("allow", []),
            # Environment
            environment=environment,
            # Supervision
            restart_policy=supervision.get("restart_policy", "on-failure"),
            restart_delay_seconds=supervision.get("restart_delay_seconds", 5),
            max_restarts=supervision.get("max_restarts", 5),
            restart_window_seconds=supervision.get("restart_window_seconds", 60),
            # Health
            health_check_command=health.get("command"),
            health_check_interval_seconds=health.get("interval_seconds", 30),
            health_check_timeout_seconds=health.get("timeout_seconds", 5),
            health_check_retries=health.get("retries", 3),
            # Dependencies
            depends_on=depends.get("on", []),
            required_by=depends.get("required_by", []),
        )

    def to_dict(self) -> dict:
        """Export spec as dict."""
        return {
            "name": self.name,
            "description": self.description,
            "command": self.command,
            "resources": {
                "cpu_shares": self.cpu_shares,
                "memory_limit_mb": self.memory_limit_mb,
                "disk_read_mb_s": self.disk_read_mb_s,
                "disk_write_mb_s": self.disk_write_mb_s,
            },
            "restart_policy": self.restart_policy,
        }


class SupervisedProcess:
    """
    A supervised process with health checking and automatic restart.

    Manages process lifecycle with cgroup limits applied and event emission.
    """

    def __init__(
        self,
        spec: ContainerSpec,
        cgroup: NodeControlGroup,
        event_bus: EventBus | None = None,
        on_state_change: Callable[[ProcessState, ProcessState], None] | None = None,
    ):
        self.spec = spec
        self.cgroup = cgroup
        self.event_bus = event_bus or EventBus()
        self.on_state_change = on_state_change

        self.process: subprocess.Popen | None = None
        self.state = ProcessState.STOPPED
        self.restart_count = 0
        self.restart_timestamps: list[float] = []
        self.last_health_check = 0.0
        self.health_failures = 0

        # Process tracking for comprehensive events
        self.current_start_time: float | None = None
        self.previous_start_time: float | None = None
        self.previous_pid: int | None = None
        self.previous_runtime: float | None = None

        self._stop_requested = False
        self._health_thread: threading.Thread | None = None

    def _emit(self, event_type: EventType, **kwargs):
        """
        Emit event with COMPLETE context.

        Includes ALL relevant data: PIDs, timing, host, resources, etc.
        """
        import socket

        # Get comprehensive resource stats (we control these, they exist!)
        assert self.cgroup.cpu is not None and self.cgroup.memory is not None
        cpu_shares = self.cgroup.cpu.effective_shares
        memory_usage = self.cgroup.memory.effective_usage / 1024**2
        memory_limit = (
            self.cgroup.memory.effective_limit / 1024**2
            if self.cgroup.memory.effective_limit
            else None
        )

        # Calculate uptime
        uptime = None
        if self.current_start_time:
            uptime = time.time() - self.current_start_time

        # Separate Event-specific fields from additional context
        reason = kwargs.pop("reason", None)
        exit_code = kwargs.pop("exit_code", None)
        error = kwargs.pop("error", None)

        # Everything else goes into additional_context
        additional_context = kwargs

        event = Event(
            event_type=event_type,
            service_name=self.spec.name,
            timestamp=time.time(),
            # Process info
            pid=self.process.pid if self.process else None,
            previous_pid=self.previous_pid,
            # Timing
            start_time=self.current_start_time,
            previous_start_time=self.previous_start_time,
            uptime_seconds=uptime,
            previous_runtime_seconds=self.previous_runtime,
            # Host
            hostname=socket.gethostname(),
            cgroup_path=str(self.cgroup.path),
            # Resources
            cpu_shares=cpu_shares,
            memory_usage_mb=memory_usage,
            memory_limit_mb=memory_limit,
            # Context from caller
            reason=reason,
            exit_code=exit_code,
            error=error,
            additional_context=additional_context,
        )

        self.event_bus.emit(event)

    def start(self) -> bool:
        """
        Start the supervised process.

        Returns:
            True if started successfully, False otherwise
        """
        if self.state != ProcessState.STOPPED:
            logger.warning(f"{self.spec.name}: Cannot start (state={self.state})")
            return False

        self._change_state(ProcessState.STARTING)

        try:
            # Build full command
            full_command = self.spec.command + self.spec.args

            # Spawn process IN cgroup (secure - no race!)
            if self.spec.chroot_dir:
                # Full isolation
                self.process = self.cgroup.spawn_isolated(
                    command=full_command,
                    chroot_dir=Path(self.spec.chroot_dir),
                    working_dir=self.spec.working_dir,
                    uid=self.spec.user,
                    gid=self.spec.group,
                    hostname=self.spec.hostname or f"{self.spec.name}-container",
                    env=self.spec.environment,
                )
            else:
                # Cgroup limits only
                self.process = self.cgroup.spawn_in_cgroup(
                    full_command,
                    cwd=self.spec.working_dir,
                    env=self.spec.environment,
                )

            logger.info(f"{self.spec.name}: Started as PID {self.process.pid}")
            self._change_state(ProcessState.RUNNING)

            # Start health checking
            if self.spec.health_check_command:
                self._start_health_monitoring()

            return True

        except Exception as e:
            logger.error(f"{self.spec.name}: Failed to start: {e}")
            self._change_state(ProcessState.FAILED)
            return False

    def stop(self, timeout: int = 10) -> bool:
        """
        Stop the supervised process gracefully.

        Args:
            timeout: Seconds to wait before force kill

        Returns:
            True if stopped successfully
        """
        if self.state not in (
            ProcessState.RUNNING,
            ProcessState.STARTING,
            ProcessState.RESTARTING,
        ):
            return True

        self._stop_requested = True
        self._change_state(ProcessState.STOPPING)

        if self.process:
            try:
                # SIGTERM first
                self.process.terminate()
                self.process.wait(timeout=timeout)
                logger.info(f"{self.spec.name}: Stopped gracefully")

            except subprocess.TimeoutExpired:
                # SIGKILL if didn't respond to SIGTERM
                logger.warning(f"{self.spec.name}: Force killing")
                self.process.kill()
                self.process.wait()

            self.process = None

        # Stop health checking
        if self._health_thread:
            self._health_thread = None

        self._change_state(ProcessState.STOPPED)
        return True

    def restart(self) -> bool:
        """Restart the process."""
        logger.info(f"{self.spec.name}: Restarting")

        # Capture previous runtime before stopping
        if self.current_start_time:
            self.previous_runtime = time.time() - self.current_start_time

        # Capture previous PID
        if self.process:
            self.previous_pid = self.process.pid

        self._emit(
            EventType.SERVICE_RESTARTING,
            reason="manual_restart"
            if not self.health_failures
            else "health_check_failure",
            health_failures=self.health_failures,
        )

        self._change_state(ProcessState.RESTARTING)

        self.stop()
        time.sleep(self.spec.restart_delay_seconds)

        # Track restart for rate limiting
        now = time.time()
        self.restart_timestamps.append(now)
        self.restart_count += 1

        # Clean old timestamps outside window
        cutoff = now - self.spec.restart_window_seconds
        self.restart_timestamps = [ts for ts in self.restart_timestamps if ts > cutoff]

        # Check restart limit
        if len(self.restart_timestamps) > self.spec.max_restarts:
            logger.error(
                f"{self.spec.name}: Too many restarts "
                f"({len(self.restart_timestamps)} in {self.spec.restart_window_seconds}s)"
            )
            self._change_state(ProcessState.FAILED)
            return False

        return self.start()

    def check_and_restart_if_needed(self) -> bool:
        """
        Check if process needs restart based on policy.

        Returns:
            True if restarted, False otherwise
        """
        if self._stop_requested:
            return False

        if self.state != ProcessState.RUNNING:
            return False

        # Check if process died
        if self.process and self.process.poll() is not None:
            exit_code = self.process.returncode
            logger.warning(f"{self.spec.name}: Exited with code {exit_code}")

            policy = RestartPolicy(self.spec.restart_policy)

            should_restart = False

            if (
                policy == RestartPolicy.ALWAYS
                or policy == RestartPolicy.ON_FAILURE
                and exit_code != 0
            ):
                should_restart = True
            elif policy == RestartPolicy.UNLESS_STOPPED:
                should_restart = not self._stop_requested

            if should_restart:
                return self.restart()
            else:
                self._change_state(ProcessState.STOPPED)

        return False

    def health_check(self) -> bool:
        """
        Run health check on process.

        Returns:
            True if healthy, False if unhealthy
        """
        if not self.spec.health_check_command:
            return True  # No health check = always healthy

        if self.state != ProcessState.RUNNING:
            return False

        try:
            # Run health check in container
            if self.spec.chroot_dir:
                proc = self.cgroup.spawn_isolated(
                    command=self.spec.health_check_command,
                    chroot_dir=Path(self.spec.chroot_dir),
                    uid=self.spec.user,
                    gid=self.spec.group,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
            else:
                proc = self.cgroup.spawn_in_cgroup(
                    self.spec.health_check_command,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )

            # Wait for health check
            returncode = proc.wait(timeout=self.spec.health_check_timeout_seconds)

            healthy = returncode == 0

            if healthy:
                self.health_failures = 0
                logger.debug(f"{self.spec.name}: Health check passed")
            else:
                self.health_failures += 1
                logger.warning(
                    f"{self.spec.name}: Health check failed "
                    f"({self.health_failures}/{self.spec.health_check_retries})"
                )

                # Restart if too many failures
                if self.health_failures >= self.spec.health_check_retries:
                    logger.error(f"{self.spec.name}: Too many health check failures")
                    self.restart()

            return healthy

        except Exception as e:
            logger.error(f"{self.spec.name}: Health check error: {e}")
            self.health_failures += 1
            return False

    def _start_health_monitoring(self):
        """Start background health check thread."""

        def health_loop():
            while self.state == ProcessState.RUNNING and not self._stop_requested:
                time.sleep(self.spec.health_check_interval_seconds)
                self.health_check()

        self._health_thread = threading.Thread(target=health_loop, daemon=True)
        self._health_thread.start()

    def _change_state(self, new_state: ProcessState):
        """Change process state and trigger callback."""
        old_state = self.state
        self.state = new_state

        if self.on_state_change and old_state != new_state:
            try:
                self.on_state_change(old_state, new_state)
            except Exception as e:
                logger.error(f"State change callback error: {e}")

    def get_stats(self) -> dict:
        """Get process statistics."""
        stats = {
            "name": self.spec.name,
            "state": self.state.value,
            "pid": self.process.pid if self.process else None,
            "restart_count": self.restart_count,
            "health_failures": self.health_failures,
        }

        # Add resource usage (we control the cgroup, these exist!)
        if self.process:
            assert self.cgroup.cpu is not None and self.cgroup.memory is not None
            stats["cpu_shares"] = self.cgroup.cpu.effective_shares
            usage_mb: float = self.cgroup.memory.effective_usage / 1024**2
            stats["memory_usage_mb"] = int(usage_mb)
            limit = self.cgroup.memory.effective_limit
            limit_mb: float | None = limit / 1024**2 if limit else None
            stats["memory_limit_mb"] = int(limit_mb) if limit_mb is not None else None

        return stats


class SupervisionTree:
    """
    Hierarchical supervision tree for managing process dependencies.

    Features:
    - Topological sort for correct startup order
    - Dependency resolution (both depends_on and required_by)
    - Cascade stop for dependent services
    - Comprehensive monitoring and stats
    """

    def __init__(self, tree: GroupedTree):
        self.tree = tree
        self.services: dict[str, SupervisedProcess] = {}
        self.dependencies: dict[str, set[str]] = {}  # service -> depends_on
        self.reverse_deps: dict[str, set[str]] = {}  # service -> required_by
        self._start_order_cache: list[str] | None = None

    def register(self, spec: ContainerSpec) -> SupervisedProcess:
        """
        Register a service in the supervision tree.

        Args:
            spec: Container specification

        Returns:
            SupervisedProcess instance
        """
        # Create cgroup for service
        for node in self.tree.node_tree.root.children:
            if node.name == "cpu":
                node.create_cgroup(spec.name)
                break

        cgroup = self.tree.get_node_by_path(f"/{spec.name}")

        if not cgroup:
            raise RuntimeError(f"Failed to create cgroup for {spec.name}")

        # Configure resource limits
        self._configure_cgroup(cgroup, spec)

        # Create supervised process
        def on_state_change(old: ProcessState, new: ProcessState):
            logger.info(f"{spec.name}: {old.value} → {new.value}")

        supervised = SupervisedProcess(
            spec, cgroup, event_bus=None, on_state_change=on_state_change
        )

        self.services[spec.name] = supervised
        self.dependencies[spec.name] = set(spec.depends_on)
        self.reverse_deps[spec.name] = set(spec.required_by)

        # Build reverse dependencies
        for dep in spec.depends_on:
            if dep not in self.reverse_deps:
                self.reverse_deps[dep] = set()
            self.reverse_deps[dep].add(spec.name)

        # Invalidate cache
        self._start_order_cache = None

        logger.info(f"Registered service: {spec.name}")

        return supervised

    def get_start_order(self) -> list[str]:
        """
        Get topologically sorted start order for all services.

        Uses Kahn's algorithm for topological sort.

        Returns:
            List of service names in dependency order

        Raises:
            ValueError: If circular dependency detected
        """
        if self._start_order_cache is not None:
            return self._start_order_cache

        # Build in-degree map
        in_degree = {name: len(deps) for name, deps in self.dependencies.items()}

        # Queue of services with no dependencies
        queue = [name for name, degree in in_degree.items() if degree == 0]

        result = []

        while queue:
            # Sort for deterministic order
            queue.sort()

            # Process service with no remaining dependencies
            service = queue.pop(0)
            result.append(service)

            # Reduce in-degree for dependent services
            for dependent in self.reverse_deps.get(service, set()):
                in_degree[dependent] -= 1
                if in_degree[dependent] == 0:
                    queue.append(dependent)

        # Check for circular dependencies
        if len(result) != len(self.services):
            unresolved = set(self.services.keys()) - set(result)
            raise ValueError(f"Circular dependency detected: {unresolved}")

        self._start_order_cache = result
        return result

    def get_stop_order(self) -> list[str]:
        """
        Get reverse topologically sorted stop order.

        Stops dependents before dependencies.

        Returns:
            List of service names in reverse dependency order
        """
        return list(reversed(self.get_start_order()))

    def get_dependency_tree(self) -> dict[str, dict]:
        """
        Get complete dependency tree structure.

        Returns:
            Nested dict showing dependency hierarchy
        """
        tree_structure = {}

        for service in self.services:
            tree_structure[service] = {
                "depends_on": list(self.dependencies.get(service, set())),
                "required_by": list(self.reverse_deps.get(service, set())),
                "state": self.services[service].state.value,
            }

        return tree_structure

    def get_system_stats(self) -> dict:
        """
        Get comprehensive system statistics.

        Returns:
            Complete system state including all services
        """
        total_memory_usage = 0
        total_memory_limit = 0
        running_services = 0
        failed_services = 0

        service_stats = {}

        for name, service in self.services.items():
            stats = service.get_stats()
            service_stats[name] = stats

            # Aggregate stats
            if stats.get("memory_usage_mb"):
                total_memory_usage += stats["memory_usage_mb"]
            if stats.get("memory_limit_mb"):
                total_memory_limit += stats["memory_limit_mb"]

            if service.state == ProcessState.RUNNING:
                running_services += 1
            elif service.state == ProcessState.FAILED:
                failed_services += 1

        return {
            "total_services": len(self.services),
            "running": running_services,
            "failed": failed_services,
            "stopped": len(self.services) - running_services - failed_services,
            "total_memory_usage_mb": total_memory_usage,
            "total_memory_limit_mb": total_memory_limit,
            "services": service_stats,
        }

    def get_service_dependencies(self, service_name: str) -> dict:
        """
        Get dependency information for a service.

        Args:
            service_name: Service to query

        Returns:
            Dict with dependencies and dependents
        """
        if service_name not in self.services:
            return {}

        return {
            "name": service_name,
            "depends_on": list(self.dependencies.get(service_name, set())),
            "required_by": list(self.reverse_deps.get(service_name, set())),
            "can_start": all(
                self.services[dep].state == ProcessState.RUNNING
                for dep in self.dependencies.get(service_name, set())
                if dep in self.services
            ),
        }

    def _configure_cgroup(self, cgroup: NodeControlGroup, spec: ContainerSpec):
        """
        Configure cgroup with resource limits from spec.

        We control the entire system - all controllers exist in GroupedTree!
        """
        # CPU limits (always exists in GroupedTree)
        assert cgroup.cpu is not None, "CPU controller should exist in GroupedTree"
        cgroup.cpu.set_shares_validated(spec.cpu_shares)

        if spec.cpu_quota_percent:
            quota_us = (spec.cpu_quota_percent * 100000) // 100
            cgroup.cpu.cfs_period_us = 100000
            cgroup.cpu.cfs_quota_us = quota_us

        # Memory limits (always exists)
        assert cgroup.memory is not None, (
            "Memory controller should exist in GroupedTree"
        )
        cgroup.memory.set_limit_validated(spec.memory_limit_mb * 1024**2)

        if spec.memory_swap_mb > 0:
            swap_total = (spec.memory_limit_mb + spec.memory_swap_mb) * 1024**2
            cgroup.memory.memsw_limit_in_bytes = swap_total

        # Disk I/O limits (always exists)
        assert cgroup.blkio is not None, "BlkIO controller should exist in GroupedTree"
        cgroup.blkio.weight = spec.io_weight

        read_throttle = DeviceThrottle(spec.disk_read_mb_s * 1024**2, 8, 0)
        write_throttle = DeviceThrottle(spec.disk_write_mb_s * 1024**2, 8, 0)

        cgroup.blkio.throttle_read_bps_device = [read_throttle]
        cgroup.blkio.throttle_write_bps_device = [write_throttle]

        # Device access control (v1 only)
        if spec.devices_deny_all and cgroup.cgroup_version == 1:
            assert cgroup.devices is not None, "Devices controller should exist in v1"
            # Deny all devices
            cgroup.devices.deny = DeviceAccess("all", "*", "*", "rwm")

            # Allow specified devices
            for device_spec in spec.devices_allow:
                # Parse "c:1:3:rwm" format
                parts = device_spec.split(":")
                if len(parts) >= 4:
                    dev_type, major, minor, access = (
                        parts[0],
                        parts[1],
                        parts[2],
                        parts[3],
                    )
                    major_val: int | str = int(major) if major != "*" else "*"
                    minor_val: int | str = int(minor) if minor != "*" else "*"
                    device = DeviceAccess(dev_type, major_val, minor_val, access)  # type: ignore[arg-type]
                    cgroup.devices.allow = device

    def start(
        self, service_name: str, recursive: bool = True, wait_for_health: bool = True
    ) -> bool:
        """
        Start a service and its dependencies in correct order.

        Uses topological sort to determine dependency order.

        Args:
            service_name: Service to start
            recursive: Also start dependencies
            wait_for_health: Wait for dependencies to be healthy

        Returns:
            True if started successfully
        """
        if service_name not in self.services:
            logger.error(f"Service {service_name} not found")
            return False

        service = self.services[service_name]

        # Start dependencies first (in topological order)
        if recursive:
            deps = self.dependencies.get(service_name, set())

            # Get ordered list of dependencies
            all_order = self.get_start_order()
            deps_ordered = [s for s in all_order if s in deps]

            for dep in deps_ordered:
                if dep in self.services:
                    dep_service = self.services[dep]

                    if dep_service.state != ProcessState.RUNNING:
                        logger.info(f"{service_name}: Starting dependency {dep}")

                        if not self.start(
                            dep, recursive=True, wait_for_health=wait_for_health
                        ):
                            logger.error(f"Failed to start dependency {dep}")
                            return False

                    # Wait for dependency to be healthy
                    if wait_for_health and dep_service.spec.health_check_command:
                        logger.info(f"{service_name}: Waiting for {dep} to be healthy")
                        max_wait = 30
                        waited = 0

                        while waited < max_wait:
                            if dep_service.health_check():
                                break
                            time.sleep(1)
                            waited += 1

                        if waited >= max_wait:
                            logger.warning(
                                f"{dep} not healthy after {max_wait}s, continuing anyway"
                            )

        # Start service
        return service.start()

    def start_all(self, wait_for_health: bool = True) -> dict[str, bool]:
        """
        Start all services in topological dependency order.

        Args:
            wait_for_health: Wait for each service to be healthy before starting next

        Returns:
            Dict of {service_name: success}
        """
        start_order = self.get_start_order()

        results = {}

        logger.info(f"Starting services in order: {' → '.join(start_order)}")

        for service_name in start_order:
            logger.info(f"Starting {service_name}...")
            success = self.start(
                service_name, recursive=False, wait_for_health=wait_for_health
            )
            results[service_name] = success

            if not success:
                logger.error(f"Failed to start {service_name}")
            else:
                logger.info(f"✓ {service_name} started")

        return results

    def stop(self, service_name: str, recursive: bool = False) -> bool:
        """
        Stop a service.

        Args:
            service_name: Service to stop
            recursive: Also stop dependent services

        Returns:
            True if stopped successfully
        """
        if service_name not in self.services:
            return False

        # Stop dependent services first
        if recursive:
            for name, deps in self.dependencies.items():
                if service_name in deps:
                    logger.info(f"Stopping dependent service: {name}")
                    self.stop(name, recursive=True)

        return self.services[service_name].stop()

    def restart(self, service_name: str) -> bool:
        """Restart a service."""
        if service_name not in self.services:
            return False

        return self.services[service_name].restart()

    def get_stats(self, service_name: str | None = None) -> dict:
        """Get stats for service(s)."""
        if service_name:
            if service_name not in self.services:
                return {}
            return self.services[service_name].get_stats()

        # Return all services
        return {name: service.get_stats() for name, service in self.services.items()}

    def supervise_all(self):
        """
        Main supervision loop.

        Monitors all services, handles restarts, health checks.
        Run this in a background thread or main loop.
        """
        logger.info("Starting supervision loop")

        while True:
            for service in self.services.values():
                # Check for process death and restart if needed
                service.check_and_restart_if_needed()

            time.sleep(1)  # Check every second


class SystemManager:
    """
    Complete system manager - systemd replacement.

    Manages multiple services with supervision, health checks,
    dependencies, and cgroup-based resource control.
    """

    def __init__(self, specs_dir: Path = Path("/etc/cgroupspy/services")):
        """
        Initialize system manager.

        Args:
            specs_dir: Directory containing .toml service specs
        """
        self.specs_dir = Path(specs_dir)
        self.tree = GroupedTree()
        self.supervision = SupervisionTree(self.tree)
        self.running = False

    def load_service(self, spec_path: Path) -> str:
        """
        Load service from TOML spec file.

        Args:
            spec_path: Path to .toml file

        Returns:
            Service name
        """
        spec = ContainerSpec.from_toml(spec_path)
        self.supervision.register(spec)

        logger.info(f"Loaded service: {spec.name} from {spec_path}")

        return spec.name

    def load_all_services(self):
        """Load all .toml specs from specs_dir."""
        if not self.specs_dir.exists():
            logger.warning(f"Specs directory {self.specs_dir} does not exist")
            return

        for spec_file in self.specs_dir.glob("*.toml"):
            try:
                self.load_service(spec_file)
            except Exception as e:
                logger.error(f"Failed to load {spec_file}: {e}")

    def start_service(self, name: str) -> bool:
        """Start a service and its dependencies."""
        return self.supervision.start(name, recursive=True)

    def stop_service(self, name: str) -> bool:
        """Stop a service."""
        return self.supervision.stop(name, recursive=False)

    def restart_service(self, name: str) -> bool:
        """Restart a service."""
        return self.supervision.restart(name)

    def status(self, name: str | None = None) -> dict:
        """Get service status."""
        return self.supervision.get_stats(name)

    def start_all(self):
        """Start all registered services."""
        logger.info("Starting all services")

        for name in self.supervision.services:
            self.start_service(name)

    def stop_all(self):
        """Stop all services."""
        logger.info("Stopping all services")

        for name in self.supervision.services:
            self.stop_service(name)

    def run(self):
        """
        Main system manager loop.

        Starts supervision and blocks until interrupted.
        """
        self.running = True

        # Start supervision in background
        supervisor_thread = threading.Thread(
            target=self.supervision.supervise_all, daemon=True
        )
        supervisor_thread.start()

        logger.info("System manager running - press Ctrl+C to stop")

        try:
            while self.running:
                time.sleep(1)
        except KeyboardInterrupt:
            logger.info("Shutting down system manager")
            self.stop_all()
            self.running = False

    @contextmanager
    def service_context(self, service_name: str):
        """
        Context manager for service lifecycle.

        Example:
            >>> with manager.service_context('web'):
            ...     # Service running
            ...     do_something()
            >>> # Service stopped automatically
        """
        try:
            self.start_service(service_name)
            yield self.supervision.services[service_name]
        finally:
            self.stop_service(service_name)
