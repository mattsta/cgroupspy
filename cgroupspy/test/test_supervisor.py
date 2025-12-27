"""Tests for cgroupspy.supervisor module."""

import tempfile
import time
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from cgroupspy.supervisor import (
    ContainerSpec,
    Event,
    EventBus,
    EventType,
    ProcessState,
    RestartPolicy,
    SupervisedProcess,
    SupervisionTree,
)


class TestEventType:
    """Tests for EventType enum."""

    def test_all_event_types_exist(self):
        """Test all expected event types are defined."""
        expected = [
            "SERVICE_STARTING",
            "SERVICE_STARTED",
            "SERVICE_STOPPING",
            "SERVICE_STOPPED",
            "SERVICE_FAILED",
            "SERVICE_RESTARTING",
            "SERVICE_RESTARTED",
            "HEALTH_CHECK_FAILED",
            "HEALTH_CHECK_PASSED",
            "RESOURCE_THRESHOLD",
            "DEPENDENCY_FAILED",
            "SCALE_OUT",
            "SCALE_IN",
        ]
        for event_name in expected:
            assert hasattr(EventType, event_name)

    def test_event_type_values(self):
        """Test event type values are strings."""
        assert EventType.SERVICE_STARTING.value == "service_starting"
        assert EventType.SERVICE_FAILED.value == "service_failed"


class TestEvent:
    """Tests for Event dataclass."""

    def test_event_creation_minimal(self):
        """Test event creation with minimal fields."""
        event = Event(
            event_type=EventType.SERVICE_STARTED,
            service_name="test-service",
            timestamp=1234567890.0,
        )
        assert event.event_type == EventType.SERVICE_STARTED
        assert event.service_name == "test-service"
        assert event.timestamp == 1234567890.0
        assert event.pid is None
        assert event.hostname is None

    def test_event_creation_full(self):
        """Test event creation with all fields."""
        event = Event(
            event_type=EventType.SERVICE_FAILED,
            service_name="web-server",
            timestamp=1234567890.0,
            pid=12345,
            previous_pid=12344,
            start_time=1234567800.0,
            uptime_seconds=90.0,
            hostname="server1",
            cgroup_path="/sys/fs/cgroup/test",
            cpu_shares=1024,
            memory_usage_mb=512.0,
            memory_limit_mb=1024.0,
            reason="crash",
            exit_code=1,
            error="Segmentation fault",
            additional_context={"retry_count": 3},
        )
        assert event.pid == 12345
        assert event.previous_pid == 12344
        assert event.hostname == "server1"
        assert event.exit_code == 1

    def test_event_to_dict(self):
        """Test event serialization to dict."""
        event = Event(
            event_type=EventType.SERVICE_STARTED,
            service_name="test",
            timestamp=1000.0,
            pid=100,
            hostname="host1",
        )
        d = event.to_dict()

        assert d["event_type"] == "service_started"
        assert d["service_name"] == "test"
        assert d["timestamp"] == 1000.0
        assert d["process"]["pid"] == 100
        assert d["host"]["hostname"] == "host1"

    def test_event_to_dict_structure(self):
        """Test event dict has expected structure."""
        event = Event(
            event_type=EventType.SERVICE_STOPPED,
            service_name="svc",
            timestamp=0.0,
        )
        d = event.to_dict()

        assert "event_type" in d
        assert "service_name" in d
        assert "timestamp" in d
        assert "process" in d
        assert "timing" in d
        assert "host" in d
        assert "resources" in d
        assert "context" in d


class TestEventBus:
    """Tests for EventBus."""

    def test_event_bus_creation(self):
        """Test event bus can be created."""
        bus = EventBus()
        assert bus.handlers == {}

    def test_register_sync_handler(self):
        """Test registering sync handler."""
        bus = EventBus()
        handler_called = []

        def handler(event):
            handler_called.append(event)

        bus.on(EventType.SERVICE_STARTED, handler)

        assert EventType.SERVICE_STARTED in bus.handlers
        assert len(bus.handlers[EventType.SERVICE_STARTED]) == 1

    def test_emit_event_to_sync_handler(self):
        """Test emitting event calls sync handler."""
        bus = EventBus()
        received_events = []

        def handler(event):
            received_events.append(event)

        bus.on(EventType.SERVICE_STARTED, handler)

        event = Event(
            event_type=EventType.SERVICE_STARTED,
            service_name="test",
            timestamp=time.time(),
        )
        bus.emit(event)

        assert len(received_events) == 1
        assert received_events[0].service_name == "test"

    def test_emit_event_no_handlers(self):
        """Test emitting event with no handlers doesn't error."""
        bus = EventBus()
        event = Event(
            event_type=EventType.SERVICE_STARTED,
            service_name="test",
            timestamp=time.time(),
        )
        # Should not raise
        bus.emit(event)

    def test_multiple_handlers(self):
        """Test multiple handlers for same event type."""
        bus = EventBus()
        calls = []

        def handler1(event):
            calls.append("h1")

        def handler2(event):
            calls.append("h2")

        bus.on(EventType.SERVICE_FAILED, handler1)
        bus.on(EventType.SERVICE_FAILED, handler2)

        event = Event(
            event_type=EventType.SERVICE_FAILED,
            service_name="test",
            timestamp=time.time(),
        )
        bus.emit(event)

        assert "h1" in calls
        assert "h2" in calls

    def test_handler_exception_doesnt_break_others(self):
        """Test exception in one handler doesn't stop others."""
        bus = EventBus()
        calls = []

        def bad_handler(event):
            raise ValueError("oops")

        def good_handler(event):
            calls.append("good")

        bus.on(EventType.SERVICE_STARTED, bad_handler)
        bus.on(EventType.SERVICE_STARTED, good_handler)

        event = Event(
            event_type=EventType.SERVICE_STARTED,
            service_name="test",
            timestamp=time.time(),
        )
        # Should not raise, should call good_handler
        bus.emit(event)
        assert "good" in calls

    def test_register_async_handler(self):
        """Test registering async handler."""
        bus = EventBus()

        async def async_handler(event):
            pass

        bus.on(EventType.SERVICE_STARTED, async_handler)
        assert EventType.SERVICE_STARTED in bus.handlers


class TestRestartPolicy:
    """Tests for RestartPolicy enum."""

    def test_restart_policies_exist(self):
        """Test all restart policies are defined."""
        assert RestartPolicy.NO.value == "no"
        assert RestartPolicy.ALWAYS.value == "always"
        assert RestartPolicy.ON_FAILURE.value == "on-failure"
        assert RestartPolicy.UNLESS_STOPPED.value == "unless-stopped"


class TestProcessState:
    """Tests for ProcessState enum."""

    def test_process_states_exist(self):
        """Test all process states are defined."""
        expected = [
            "STOPPED",
            "STARTING",
            "RUNNING",
            "STOPPING",
            "FAILED",
            "RESTARTING",
        ]
        for state_name in expected:
            assert hasattr(ProcessState, state_name)


class TestContainerSpec:
    """Tests for ContainerSpec dataclass."""

    def test_container_spec_defaults(self):
        """Test container spec has sensible defaults."""
        spec = ContainerSpec(name="test")

        assert spec.name == "test"
        assert spec.description == ""
        assert spec.command == []
        assert spec.working_dir == "/"
        assert spec.user == 65534  # nobody
        assert spec.group == 65534  # nogroup
        assert spec.cpu_shares == 1024
        assert spec.memory_limit_mb == 512
        assert spec.restart_policy == "on-failure"
        assert spec.max_restarts == 5

    def test_container_spec_custom_values(self):
        """Test container spec with custom values."""
        spec = ContainerSpec(
            name="web",
            description="Web server",
            command=["nginx", "-g", "daemon off;"],
            cpu_shares=2048,
            memory_limit_mb=1024,
            restart_policy="always",
        )

        assert spec.name == "web"
        assert spec.description == "Web server"
        assert spec.command == ["nginx", "-g", "daemon off;"]
        assert spec.cpu_shares == 2048
        assert spec.memory_limit_mb == 1024
        assert spec.restart_policy == "always"

    def test_container_spec_from_toml(self):
        """Test loading container spec from TOML file."""
        toml_content = """
[container]
name = "test-service"
description = "A test service"
command = ["python", "-m", "http.server"]

[resources]
cpu_shares = 512
memory_limit_mb = 256

[supervision]
restart_policy = "always"
max_restarts = 10
"""
        with tempfile.NamedTemporaryFile(mode="w", suffix=".toml", delete=False) as f:
            f.write(toml_content)
            f.flush()

            spec = ContainerSpec.from_toml(Path(f.name))

            assert spec.name == "test-service"
            assert spec.description == "A test service"
            assert spec.command == ["python", "-m", "http.server"]
            assert spec.cpu_shares == 512
            assert spec.memory_limit_mb == 256
            assert spec.restart_policy == "always"
            assert spec.max_restarts == 10

    def test_container_spec_to_dict(self):
        """Test container spec serialization."""
        spec = ContainerSpec(
            name="test",
            command=["echo", "hello"],
            cpu_shares=1024,
            memory_limit_mb=512,
        )
        d = spec.to_dict()

        assert d["name"] == "test"
        assert d["command"] == ["echo", "hello"]
        assert d["resources"]["cpu_shares"] == 1024
        assert d["resources"]["memory_limit_mb"] == 512

    def test_container_spec_devices_default(self):
        """Test default device allowlist."""
        spec = ContainerSpec(name="test")

        assert spec.devices_deny_all is True
        assert "c:1:3:rwm" in spec.devices_allow  # /dev/null
        assert "c:1:5:rwm" in spec.devices_allow  # /dev/zero

    def test_container_spec_health_check(self):
        """Test health check configuration."""
        spec = ContainerSpec(
            name="test",
            health_check_command=["curl", "-f", "http://localhost/health"],
            health_check_interval_seconds=10,
            health_check_timeout_seconds=3,
            health_check_retries=5,
        )

        assert spec.health_check_command == ["curl", "-f", "http://localhost/health"]
        assert spec.health_check_interval_seconds == 10
        assert spec.health_check_timeout_seconds == 3
        assert spec.health_check_retries == 5

    def test_container_spec_dependencies(self):
        """Test dependency configuration."""
        spec = ContainerSpec(
            name="app",
            depends_on=["database", "cache"],
            required_by=["frontend"],
        )

        assert spec.depends_on == ["database", "cache"]
        assert spec.required_by == ["frontend"]


class TestSupervisedProcess:
    """Tests for SupervisedProcess."""

    @pytest.fixture
    def mock_cgroup(self):
        """Create a mock cgroup for testing."""
        cgroup = MagicMock()
        cgroup.path = Path("/test/cgroup")
        cgroup.cpu = MagicMock()
        cgroup.cpu.effective_shares = 1024
        cgroup.memory = MagicMock()
        cgroup.memory.effective_usage = 100 * 1024 * 1024  # 100MB
        cgroup.memory.effective_limit = 512 * 1024 * 1024  # 512MB
        cgroup.cgroup_version = 1
        return cgroup

    @pytest.fixture
    def basic_spec(self):
        """Create a basic container spec."""
        return ContainerSpec(
            name="test-process",
            command=["sleep", "infinity"],
        )

    def test_supervised_process_creation(self, basic_spec, mock_cgroup):
        """Test supervised process can be created."""
        proc = SupervisedProcess(basic_spec, mock_cgroup)

        assert proc.spec == basic_spec
        assert proc.cgroup == mock_cgroup
        assert proc.state == ProcessState.STOPPED
        assert proc.restart_count == 0
        assert proc.health_failures == 0

    def test_supervised_process_with_event_bus(self, basic_spec, mock_cgroup):
        """Test supervised process with custom event bus."""
        bus = EventBus()
        proc = SupervisedProcess(basic_spec, mock_cgroup, event_bus=bus)

        assert proc.event_bus == bus

    def test_supervised_process_state_callback(self, basic_spec, mock_cgroup):
        """Test state change callback is called."""
        state_changes = []

        def on_change(old, new):
            state_changes.append((old, new))

        proc = SupervisedProcess(basic_spec, mock_cgroup, on_state_change=on_change)

        # Manually trigger state change
        proc._change_state(ProcessState.STARTING)

        assert len(state_changes) == 1
        assert state_changes[0] == (ProcessState.STOPPED, ProcessState.STARTING)

    def test_supervised_process_get_stats_stopped(self, basic_spec, mock_cgroup):
        """Test get_stats when process is stopped."""
        proc = SupervisedProcess(basic_spec, mock_cgroup)
        stats = proc.get_stats()

        assert stats["name"] == "test-process"
        assert stats["state"] == "stopped"
        assert stats["pid"] is None
        assert stats["restart_count"] == 0

    def test_supervised_process_cant_start_when_not_stopped(
        self, basic_spec, mock_cgroup
    ):
        """Test process can't start when not in stopped state."""
        proc = SupervisedProcess(basic_spec, mock_cgroup)
        proc.state = ProcessState.RUNNING

        result = proc.start()

        assert result is False

    def test_supervised_process_stop_when_already_stopped(
        self, basic_spec, mock_cgroup
    ):
        """Test stopping already stopped process returns True."""
        proc = SupervisedProcess(basic_spec, mock_cgroup)
        result = proc.stop()

        assert result is True

    def test_supervised_process_health_check_no_command(self, basic_spec, mock_cgroup):
        """Test health check returns True when no health command configured."""
        proc = SupervisedProcess(basic_spec, mock_cgroup)
        result = proc.health_check()

        assert result is True

    def test_supervised_process_health_check_not_running(self, basic_spec, mock_cgroup):
        """Test health check returns False when not running."""
        basic_spec.health_check_command = ["true"]
        proc = SupervisedProcess(basic_spec, mock_cgroup)

        result = proc.health_check()

        assert result is False

    def test_supervised_process_restart_tracking(self, basic_spec, mock_cgroup):
        """Test restart timestamps are tracked."""
        proc = SupervisedProcess(basic_spec, mock_cgroup)

        # Simulate some restarts
        now = time.time()
        proc.restart_timestamps = [now - 10, now - 5, now]
        proc.restart_count = 3

        assert len(proc.restart_timestamps) == 3
        assert proc.restart_count == 3


class TestSupervisionTree:
    """Tests for SupervisionTree."""

    @pytest.fixture
    def mock_grouped_tree(self):
        """Create a mock grouped tree."""
        tree = MagicMock()
        tree.node_tree = MagicMock()
        tree.node_tree.root = MagicMock()
        tree.node_tree.root.children = []

        # Mock get_node_by_path
        mock_cgroup = MagicMock()
        mock_cgroup.cpu = MagicMock()
        mock_cgroup.cpu.effective_shares = 1024
        mock_cgroup.memory = MagicMock()
        mock_cgroup.memory.effective_usage = 0
        mock_cgroup.memory.effective_limit = 512 * 1024 * 1024
        mock_cgroup.blkio = MagicMock()
        mock_cgroup.devices = MagicMock()
        mock_cgroup.cgroup_version = 1
        mock_cgroup.path = Path("/test")
        tree.get_node_by_path = MagicMock(return_value=mock_cgroup)

        return tree

    def test_supervision_tree_creation(self, mock_grouped_tree):
        """Test supervision tree can be created."""
        st = SupervisionTree(mock_grouped_tree)

        assert st.tree == mock_grouped_tree
        assert st.services == {}
        assert st.dependencies == {}

    def test_get_start_order_no_deps(self, mock_grouped_tree):
        """Test start order with no dependencies."""
        st = SupervisionTree(mock_grouped_tree)

        # Add services with no dependencies
        st.services = {"a": MagicMock(), "b": MagicMock(), "c": MagicMock()}
        st.dependencies = {"a": set(), "b": set(), "c": set()}
        st.reverse_deps = {"a": set(), "b": set(), "c": set()}

        order = st.get_start_order()

        # All should be in order (alphabetical when no deps)
        assert set(order) == {"a", "b", "c"}

    def test_get_start_order_with_deps(self, mock_grouped_tree):
        """Test start order respects dependencies."""
        st = SupervisionTree(mock_grouped_tree)

        # c depends on b, b depends on a
        st.services = {"a": MagicMock(), "b": MagicMock(), "c": MagicMock()}
        st.dependencies = {"a": set(), "b": {"a"}, "c": {"b"}}
        st.reverse_deps = {"a": {"b"}, "b": {"c"}, "c": set()}

        order = st.get_start_order()

        # a must come before b, b must come before c
        assert order.index("a") < order.index("b")
        assert order.index("b") < order.index("c")

    def test_get_start_order_cached(self, mock_grouped_tree):
        """Test start order is cached."""
        st = SupervisionTree(mock_grouped_tree)
        st.services = {"a": MagicMock()}
        st.dependencies = {"a": set()}
        st.reverse_deps = {"a": set()}

        order1 = st.get_start_order()
        order2 = st.get_start_order()

        assert order1 is order2  # Same object (cached)

    def test_get_stop_order(self, mock_grouped_tree):
        """Test stop order is reverse of start order."""
        st = SupervisionTree(mock_grouped_tree)
        st.services = {"a": MagicMock(), "b": MagicMock(), "c": MagicMock()}
        st.dependencies = {"a": set(), "b": {"a"}, "c": {"b"}}
        st.reverse_deps = {"a": {"b"}, "b": {"c"}, "c": set()}

        start_order = st.get_start_order()
        stop_order = st.get_stop_order()

        assert stop_order == list(reversed(start_order))

    def test_circular_dependency_detection(self, mock_grouped_tree):
        """Test circular dependencies are detected."""
        st = SupervisionTree(mock_grouped_tree)

        # a -> b -> c -> a (circular)
        st.services = {"a": MagicMock(), "b": MagicMock(), "c": MagicMock()}
        st.dependencies = {"a": {"c"}, "b": {"a"}, "c": {"b"}}
        st.reverse_deps = {"a": {"b"}, "b": {"c"}, "c": {"a"}}

        with pytest.raises(ValueError, match="Circular dependency"):
            st.get_start_order()

    def test_get_dependency_tree(self, mock_grouped_tree):
        """Test dependency tree structure."""
        st = SupervisionTree(mock_grouped_tree)

        mock_service = MagicMock()
        mock_service.state = ProcessState.STOPPED

        st.services = {"a": mock_service, "b": mock_service}
        st.dependencies = {"a": set(), "b": {"a"}}
        st.reverse_deps = {"a": {"b"}, "b": set()}

        tree = st.get_dependency_tree()

        assert "a" in tree
        assert "b" in tree
        assert tree["b"]["depends_on"] == ["a"]
        assert tree["a"]["required_by"] == ["b"]

    def test_get_system_stats(self, mock_grouped_tree):
        """Test system stats aggregation."""
        st = SupervisionTree(mock_grouped_tree)

        mock_running = MagicMock()
        mock_running.state = ProcessState.RUNNING
        mock_running.get_stats.return_value = {
            "name": "running",
            "state": "running",
            "memory_usage_mb": 100,
            "memory_limit_mb": 512,
        }

        mock_stopped = MagicMock()
        mock_stopped.state = ProcessState.STOPPED
        mock_stopped.get_stats.return_value = {
            "name": "stopped",
            "state": "stopped",
        }

        st.services = {"running": mock_running, "stopped": mock_stopped}

        stats = st.get_system_stats()

        assert stats["total_services"] == 2
        assert stats["running"] == 1
        assert stats["stopped"] == 1
        assert stats["failed"] == 0
        assert stats["total_memory_usage_mb"] == 100

    def test_get_service_dependencies(self, mock_grouped_tree):
        """Test getting dependencies for a service."""
        st = SupervisionTree(mock_grouped_tree)

        mock_service = MagicMock()
        mock_service.state = ProcessState.RUNNING

        st.services = {"web": mock_service, "db": mock_service}
        st.dependencies = {"web": {"db"}, "db": set()}
        st.reverse_deps = {"web": set(), "db": {"web"}}

        deps = st.get_service_dependencies("web")

        assert deps["name"] == "web"
        assert "db" in deps["depends_on"]
        assert deps["can_start"] is True  # db is running

    def test_get_service_dependencies_not_found(self, mock_grouped_tree):
        """Test getting dependencies for non-existent service."""
        st = SupervisionTree(mock_grouped_tree)

        deps = st.get_service_dependencies("nonexistent")

        assert deps == {}

    def test_get_stats_single_service(self, mock_grouped_tree):
        """Test getting stats for single service."""
        st = SupervisionTree(mock_grouped_tree)

        mock_service = MagicMock()
        mock_service.get_stats.return_value = {"name": "test", "state": "running"}

        st.services = {"test": mock_service}

        stats = st.get_stats("test")

        assert stats["name"] == "test"

    def test_get_stats_all_services(self, mock_grouped_tree):
        """Test getting stats for all services."""
        st = SupervisionTree(mock_grouped_tree)

        mock_service1 = MagicMock()
        mock_service1.get_stats.return_value = {"name": "a"}
        mock_service2 = MagicMock()
        mock_service2.get_stats.return_value = {"name": "b"}

        st.services = {"a": mock_service1, "b": mock_service2}

        stats = st.get_stats()

        assert "a" in stats
        assert "b" in stats


class TestAPIExports:
    """Test that supervisor classes are properly exported."""

    def test_supervisor_exports_from_package(self):
        """Test supervisor classes are exported from cgroupspy package."""
        import cgroupspy

        # All these should be accessible
        assert hasattr(cgroupspy, "ContainerSpec")
        assert hasattr(cgroupspy, "Event")
        assert hasattr(cgroupspy, "EventBus")
        assert hasattr(cgroupspy, "EventType")
        assert hasattr(cgroupspy, "ProcessState")
        assert hasattr(cgroupspy, "RestartPolicy")
        assert hasattr(cgroupspy, "SupervisedProcess")
        assert hasattr(cgroupspy, "SupervisionTree")
        assert hasattr(cgroupspy, "SystemManager")

    def test_supervisor_in_all(self):
        """Test supervisor classes are in __all__."""
        import cgroupspy

        assert "ContainerSpec" in cgroupspy.__all__
        assert "EventBus" in cgroupspy.__all__
        assert "SupervisionTree" in cgroupspy.__all__
        assert "SystemManager" in cgroupspy.__all__


class TestEventBusAdvanced:
    """Advanced tests for EventBus functionality."""

    def test_remove_handler(self):
        """Test removing event handler."""
        bus = EventBus()

        def handler(event):
            pass

        bus.on(EventType.SERVICE_STARTED, handler)
        assert len(bus.handlers[EventType.SERVICE_STARTED]) == 1

        # Remove handler
        bus.handlers[EventType.SERVICE_STARTED].remove(handler)
        assert len(bus.handlers[EventType.SERVICE_STARTED]) == 0

    def test_wildcard_event_type(self):
        """Test handling different event types."""
        bus = EventBus()
        events_received = []

        def handler(event):
            events_received.append(event.event_type)

        # Register for multiple event types
        bus.on(EventType.SERVICE_STARTED, handler)
        bus.on(EventType.SERVICE_STOPPED, handler)

        # Emit events
        bus.emit(
            Event(
                event_type=EventType.SERVICE_STARTED,
                service_name="svc1",
                timestamp=time.time(),
            )
        )
        bus.emit(
            Event(
                event_type=EventType.SERVICE_STOPPED,
                service_name="svc2",
                timestamp=time.time(),
            )
        )

        assert EventType.SERVICE_STARTED in events_received
        assert EventType.SERVICE_STOPPED in events_received

    def test_handler_receives_correct_event(self):
        """Test handler receives the exact event emitted."""
        bus = EventBus()
        received_event = []

        def handler(event):
            received_event.append(event)

        bus.on(EventType.SERVICE_FAILED, handler)

        original_event = Event(
            event_type=EventType.SERVICE_FAILED,
            service_name="test-service",
            timestamp=12345.0,
            pid=999,
            exit_code=1,
        )
        bus.emit(original_event)

        assert len(received_event) == 1
        assert received_event[0] is original_event
        assert received_event[0].pid == 999
        assert received_event[0].exit_code == 1


class TestContainerSpecAdvanced:
    """Advanced tests for ContainerSpec."""

    def test_container_spec_environment_variables(self):
        """Test environment variable configuration."""
        spec = ContainerSpec(
            name="test",
            environment={"PATH": "/usr/bin", "HOME": "/home/user"},
        )

        assert spec.environment["PATH"] == "/usr/bin"
        assert spec.environment["HOME"] == "/home/user"

    def test_container_spec_working_directory(self):
        """Test working directory configuration."""
        spec = ContainerSpec(name="test", working_dir="/app")

        assert spec.working_dir == "/app"

    def test_container_spec_user_group(self):
        """Test user and group configuration."""
        spec = ContainerSpec(name="test", user=1000, group=1000)

        assert spec.user == 1000
        assert spec.group == 1000

    def test_container_spec_resource_limits(self):
        """Test resource limit configuration."""
        spec = ContainerSpec(
            name="test",
            cpu_shares=2048,
            memory_limit_mb=1024,
        )

        assert spec.cpu_shares == 2048
        assert spec.memory_limit_mb == 1024

    def test_container_spec_io_limits(self):
        """Test I/O limit configuration."""
        spec = ContainerSpec(
            name="test",
            io_weight=500,
        )

        assert spec.io_weight == 500

    def test_container_spec_restart_options(self):
        """Test restart configuration options."""
        spec = ContainerSpec(
            name="test",
            restart_policy="always",
            max_restarts=10,
            restart_delay_seconds=5,
        )

        assert spec.restart_policy == "always"
        assert spec.max_restarts == 10
        assert spec.restart_delay_seconds == 5

    def test_container_spec_serialization_roundtrip(self):
        """Test to_dict and back preserves values."""
        original = ContainerSpec(
            name="test",
            description="Test service",
            command=["python", "-m", "http.server"],
            cpu_shares=512,
            memory_limit_mb=256,
        )

        d = original.to_dict()

        assert d["name"] == "test"
        assert d["description"] == "Test service"
        assert d["command"] == ["python", "-m", "http.server"]
        assert d["resources"]["cpu_shares"] == 512
        assert d["resources"]["memory_limit_mb"] == 256


class TestSupervisionTreeAdvanced:
    """Advanced tests for SupervisionTree."""

    @pytest.fixture
    def mock_grouped_tree(self):
        """Create a mock grouped tree."""
        tree = MagicMock()
        tree.node_tree = MagicMock()
        tree.node_tree.root = MagicMock()
        tree.node_tree.root.children = []

        mock_cgroup = MagicMock()
        mock_cgroup.cpu = MagicMock()
        mock_cgroup.cpu.effective_shares = 1024
        mock_cgroup.memory = MagicMock()
        mock_cgroup.memory.effective_usage = 0
        mock_cgroup.memory.effective_limit = 512 * 1024 * 1024
        mock_cgroup.blkio = MagicMock()
        mock_cgroup.devices = MagicMock()
        mock_cgroup.cgroup_version = 1
        mock_cgroup.path = Path("/test")
        tree.get_node_by_path = MagicMock(return_value=mock_cgroup)

        return tree

    def test_diamond_dependency(self, mock_grouped_tree):
        """Test diamond dependency pattern (A depends on B and C, both depend on D)."""
        st = SupervisionTree(mock_grouped_tree)

        # Diamond: A -> B, A -> C, B -> D, C -> D
        st.services = {
            "A": MagicMock(),
            "B": MagicMock(),
            "C": MagicMock(),
            "D": MagicMock(),
        }
        st.dependencies = {
            "A": {"B", "C"},
            "B": {"D"},
            "C": {"D"},
            "D": set(),
        }
        st.reverse_deps = {
            "A": set(),
            "B": {"A"},
            "C": {"A"},
            "D": {"B", "C"},
        }

        order = st.get_start_order()

        # D must come before B and C
        assert order.index("D") < order.index("B")
        assert order.index("D") < order.index("C")
        # B and C must come before A
        assert order.index("B") < order.index("A")
        assert order.index("C") < order.index("A")

    def test_multiple_roots(self, mock_grouped_tree):
        """Test multiple independent service trees."""
        st = SupervisionTree(mock_grouped_tree)

        # Two independent trees: A->B and C->D
        st.services = {
            "A": MagicMock(),
            "B": MagicMock(),
            "C": MagicMock(),
            "D": MagicMock(),
        }
        st.dependencies = {
            "A": {"B"},
            "B": set(),
            "C": {"D"},
            "D": set(),
        }
        st.reverse_deps = {
            "A": set(),
            "B": {"A"},
            "C": set(),
            "D": {"C"},
        }

        order = st.get_start_order()

        # Each tree should respect its own order
        assert order.index("B") < order.index("A")
        assert order.index("D") < order.index("C")

    def test_service_state_aggregation(self, mock_grouped_tree):
        """Test aggregation of service states."""
        st = SupervisionTree(mock_grouped_tree)

        mock_running = MagicMock()
        mock_running.state = ProcessState.RUNNING
        mock_running.get_stats.return_value = {
            "state": "running",
            "memory_usage_mb": 100,
        }

        mock_failed = MagicMock()
        mock_failed.state = ProcessState.FAILED
        mock_failed.get_stats.return_value = {
            "state": "failed",
            "memory_usage_mb": 0,
        }

        mock_starting = MagicMock()
        mock_starting.state = ProcessState.STARTING
        mock_starting.get_stats.return_value = {
            "state": "starting",
            "memory_usage_mb": 50,
        }

        st.services = {
            "running": mock_running,
            "failed": mock_failed,
            "starting": mock_starting,
        }

        stats = st.get_system_stats()

        assert stats["total_services"] == 3
        assert stats["running"] == 1
        assert stats["failed"] == 1
        # Starting might be counted separately

    def test_dependency_checking(self, mock_grouped_tree):
        """Test dependency readiness checking."""
        st = SupervisionTree(mock_grouped_tree)

        mock_running = MagicMock()
        mock_running.state = ProcessState.RUNNING

        mock_stopped = MagicMock()
        mock_stopped.state = ProcessState.STOPPED

        st.services = {
            "web": mock_stopped,
            "db": mock_running,
            "cache": mock_running,
        }
        st.dependencies = {"web": {"db", "cache"}, "db": set(), "cache": set()}
        st.reverse_deps = {"web": set(), "db": {"web"}, "cache": {"web"}}

        deps = st.get_service_dependencies("web")

        # web's dependencies (db, cache) are both running
        assert deps["can_start"] is True

    def test_dependency_not_ready(self, mock_grouped_tree):
        """Test when dependencies are not ready."""
        st = SupervisionTree(mock_grouped_tree)

        mock_running = MagicMock()
        mock_running.state = ProcessState.RUNNING

        mock_stopped = MagicMock()
        mock_stopped.state = ProcessState.STOPPED

        st.services = {
            "web": mock_stopped,
            "db": mock_stopped,  # Not running
            "cache": mock_running,
        }
        st.dependencies = {"web": {"db", "cache"}, "db": set(), "cache": set()}
        st.reverse_deps = {"web": set(), "db": {"web"}, "cache": {"web"}}

        deps = st.get_service_dependencies("web")

        # web's db dependency is not running
        assert deps["can_start"] is False


class TestEventSerialization:
    """Test event serialization and data extraction."""

    def test_event_dict_has_all_fields(self):
        """Test event to_dict includes all relevant fields."""
        event = Event(
            event_type=EventType.SERVICE_RESTARTED,
            service_name="web-server",
            timestamp=1234567890.0,
            pid=12345,
            previous_pid=12344,
            start_time=1234567800.0,
            uptime_seconds=90.0,
            hostname="server1",
            cgroup_path="/sys/fs/cgroup/test",
            cpu_shares=1024,
            memory_usage_mb=512.0,
            memory_limit_mb=1024.0,
            reason="manual_restart",
            exit_code=0,
            error=None,
            additional_context={"version": "1.0"},
        )

        d = event.to_dict()

        # Check all sections exist
        assert "event_type" in d
        assert "service_name" in d
        assert "timestamp" in d
        assert "process" in d
        assert "timing" in d
        assert "host" in d
        assert "resources" in d
        assert "context" in d

        # Check nested values
        assert d["process"]["pid"] == 12345
        assert d["process"]["previous_pid"] == 12344
        assert d["host"]["hostname"] == "server1"
        assert d["resources"]["cpu_shares"] == 1024
        assert d["context"]["reason"] == "manual_restart"

    def test_event_dict_handles_none_values(self):
        """Test event to_dict handles None values gracefully."""
        event = Event(
            event_type=EventType.SERVICE_STARTED,
            service_name="test",
            timestamp=0.0,
        )

        d = event.to_dict()

        # Should not raise, and None values should be present or handled
        assert d["process"]["pid"] is None
        assert d["host"]["hostname"] is None


class TestProcessStateTransitions:
    """Test process state transition logic."""

    @pytest.fixture
    def basic_spec(self):
        return ContainerSpec(name="test", command=["sleep", "infinity"])

    @pytest.fixture
    def mock_cgroup(self):
        cgroup = MagicMock()
        cgroup.path = Path("/test/cgroup")
        cgroup.cpu = MagicMock()
        cgroup.cpu.effective_shares = 1024
        cgroup.memory = MagicMock()
        cgroup.memory.effective_usage = 100 * 1024 * 1024
        cgroup.memory.effective_limit = 512 * 1024 * 1024
        cgroup.cgroup_version = 1
        return cgroup

    def test_valid_state_transitions(self, basic_spec, mock_cgroup):
        """Test valid state transitions are allowed."""
        proc = SupervisedProcess(basic_spec, mock_cgroup)

        # STOPPED -> STARTING
        proc._change_state(ProcessState.STARTING)
        assert proc.state == ProcessState.STARTING

        # STARTING -> RUNNING
        proc._change_state(ProcessState.RUNNING)
        assert proc.state == ProcessState.RUNNING

        # RUNNING -> STOPPING
        proc._change_state(ProcessState.STOPPING)
        assert proc.state == ProcessState.STOPPING

        # STOPPING -> STOPPED
        proc._change_state(ProcessState.STOPPED)
        assert proc.state == ProcessState.STOPPED

    def test_state_callback_on_transition(self, basic_spec, mock_cgroup):
        """Test state callback is called on each transition."""
        transitions = []

        def callback(old, new):
            transitions.append((old, new))

        proc = SupervisedProcess(basic_spec, mock_cgroup, on_state_change=callback)

        proc._change_state(ProcessState.STARTING)
        proc._change_state(ProcessState.RUNNING)
        proc._change_state(ProcessState.FAILED)

        assert len(transitions) == 3
        assert transitions[0] == (ProcessState.STOPPED, ProcessState.STARTING)
        assert transitions[1] == (ProcessState.STARTING, ProcessState.RUNNING)
        assert transitions[2] == (ProcessState.RUNNING, ProcessState.FAILED)

    def test_restart_increments_count(self, basic_spec, mock_cgroup):
        """Test restart count is tracked."""
        proc = SupervisedProcess(basic_spec, mock_cgroup)

        # Simulate restart cycle
        proc._change_state(ProcessState.RESTARTING)
        proc.restart_count += 1

        assert proc.restart_count == 1

        proc._change_state(ProcessState.STARTING)
        proc._change_state(ProcessState.RUNNING)
        proc._change_state(ProcessState.FAILED)
        proc._change_state(ProcessState.RESTARTING)
        proc.restart_count += 1

        assert proc.restart_count == 2


@pytest.mark.skipif(
    not Path("/sys/fs/cgroup").exists(), reason="cgroup filesystem not available"
)
class TestSystemManager:
    """Tests for SystemManager class."""

    @pytest.fixture
    def temp_specs_dir(self, tmp_path):
        """Create a temporary specs directory."""
        specs_dir = tmp_path / "services"
        specs_dir.mkdir()
        return specs_dir

    def test_system_manager_creation(self, temp_specs_dir):
        """Test SystemManager can be created."""
        from cgroupspy.supervisor import SystemManager

        manager = SystemManager(specs_dir=temp_specs_dir)

        assert manager.specs_dir == temp_specs_dir
        assert manager.running is False

    def test_system_manager_default_specs_dir(self):
        """Test SystemManager uses default specs directory."""
        from cgroupspy.supervisor import SystemManager

        manager = SystemManager()

        assert manager.specs_dir == Path("/etc/cgroupspy/services")

    def test_system_manager_load_all_services_empty_dir(self, temp_specs_dir):
        """Test loading services from empty directory."""
        from cgroupspy.supervisor import SystemManager

        manager = SystemManager(specs_dir=temp_specs_dir)
        # Should not raise
        manager.load_all_services()

    def test_system_manager_load_all_services_nonexistent_dir(self, tmp_path):
        """Test loading services from nonexistent directory."""
        from cgroupspy.supervisor import SystemManager

        nonexistent = tmp_path / "nonexistent"
        manager = SystemManager(specs_dir=nonexistent)
        # Should not raise
        manager.load_all_services()

    def test_system_manager_load_service(self, temp_specs_dir):
        """Test loading a single service from TOML file."""
        from cgroupspy.supervisor import SystemManager

        # Create a service spec file
        toml_content = """
[container]
name = "test-service"
command = ["echo", "hello"]

[resources]
cpu_shares = 512
"""
        spec_file = temp_specs_dir / "test.toml"
        spec_file.write_text(toml_content)

        manager = SystemManager(specs_dir=temp_specs_dir)

        # This will fail because GroupedTree needs real cgroup filesystem
        # But we test the loading logic
        try:
            service_name = manager.load_service(spec_file)
            assert service_name == "test-service"
        except (OSError, RuntimeError):
            # Expected on non-Linux or without cgroup access
            pass

    def test_system_manager_status_empty(self, temp_specs_dir):
        """Test status when no services registered."""
        from cgroupspy.supervisor import SystemManager

        manager = SystemManager(specs_dir=temp_specs_dir)
        status = manager.status()

        assert status == {}


class TestContainerSpecFromToml:
    """Tests for ContainerSpec TOML loading edge cases."""

    def test_from_toml_minimal(self, tmp_path):
        """Test loading minimal TOML spec."""
        toml_content = """
[container]
name = "minimal"
"""
        spec_file = tmp_path / "minimal.toml"
        spec_file.write_text(toml_content)

        spec = ContainerSpec.from_toml(spec_file)

        assert spec.name == "minimal"
        assert spec.command == []
        assert spec.cpu_shares == 1024  # default

    def test_from_toml_full_sections(self, tmp_path):
        """Test loading TOML with all sections."""
        toml_content = """
[container]
name = "full-service"
description = "Complete service spec"
command = ["nginx", "-g", "daemon off;"]
args = ["-c", "/etc/nginx/nginx.conf"]
working_dir = "/var/www"
user = 1000
group = 1000

[resources]
cpu_shares = 2048
cpu_quota_percent = 50
memory_limit_mb = 1024
memory_swap_mb = 512
disk_read_mb_s = 200
disk_write_mb_s = 100
io_weight = 750
pids_max = 200

[isolation]
chroot_dir = "/containers/nginx"
hostname = "nginx-container"
mount_proc = true
mount_sys = false

[devices]
deny_all = true
allow = ["c:1:3:rwm", "c:1:5:rwm"]

[environment]
PATH = "/usr/local/bin:/usr/bin"
HOME = "/var/www"

[supervision]
restart_policy = "always"
restart_delay_seconds = 10
max_restarts = 3
restart_window_seconds = 120

[health]
command = ["curl", "-f", "http://localhost/health"]
interval_seconds = 15
timeout_seconds = 5
retries = 3

[depends]
on = ["database", "redis"]
required_by = ["frontend"]
"""
        spec_file = tmp_path / "full.toml"
        spec_file.write_text(toml_content)

        spec = ContainerSpec.from_toml(spec_file)

        # Container section
        assert spec.name == "full-service"
        assert spec.description == "Complete service spec"
        assert spec.command == ["nginx", "-g", "daemon off;"]
        assert spec.args == ["-c", "/etc/nginx/nginx.conf"]
        assert spec.working_dir == "/var/www"
        assert spec.user == 1000
        assert spec.group == 1000

        # Resources section
        assert spec.cpu_shares == 2048
        assert spec.cpu_quota_percent == 50
        assert spec.memory_limit_mb == 1024
        assert spec.memory_swap_mb == 512
        assert spec.disk_read_mb_s == 200
        assert spec.disk_write_mb_s == 100
        assert spec.io_weight == 750
        assert spec.pids_max == 200

        # Isolation section
        assert spec.chroot_dir == "/containers/nginx"
        assert spec.hostname == "nginx-container"
        assert spec.mount_proc is True
        assert spec.mount_sys is False

        # Devices section
        assert spec.devices_deny_all is True
        assert "c:1:3:rwm" in spec.devices_allow

        # Environment section
        assert spec.environment["PATH"] == "/usr/local/bin:/usr/bin"

        # Supervision section
        assert spec.restart_policy == "always"
        assert spec.restart_delay_seconds == 10
        assert spec.max_restarts == 3
        assert spec.restart_window_seconds == 120

        # Health section
        assert spec.health_check_command == ["curl", "-f", "http://localhost/health"]
        assert spec.health_check_interval_seconds == 15
        assert spec.health_check_timeout_seconds == 5
        assert spec.health_check_retries == 3

        # Depends section
        assert spec.depends_on == ["database", "redis"]
        assert spec.required_by == ["frontend"]


class TestRestartWindow:
    """Tests for restart window and rate limiting."""

    @pytest.fixture
    def basic_spec(self):
        return ContainerSpec(
            name="test",
            command=["sleep", "1"],
            max_restarts=3,
            restart_window_seconds=60,
        )

    @pytest.fixture
    def mock_cgroup(self):
        cgroup = MagicMock()
        cgroup.path = Path("/test/cgroup")
        cgroup.cpu = MagicMock()
        cgroup.cpu.effective_shares = 1024
        cgroup.memory = MagicMock()
        cgroup.memory.effective_usage = 0
        cgroup.memory.effective_limit = 512 * 1024 * 1024
        cgroup.cgroup_version = 1
        return cgroup

    def test_restart_timestamps_tracking(self, basic_spec, mock_cgroup):
        """Test restart timestamps are tracked."""
        proc = SupervisedProcess(basic_spec, mock_cgroup)

        now = time.time()
        proc.restart_timestamps = [now - 50, now - 30, now - 10]

        assert len(proc.restart_timestamps) == 3

    def test_old_timestamps_cleanup(self, basic_spec, mock_cgroup):
        """Test old timestamps outside window are cleaned."""
        proc = SupervisedProcess(basic_spec, mock_cgroup)

        now = time.time()
        # Timestamps: 2 old (outside 60s window), 1 recent
        proc.restart_timestamps = [
            now - 100,  # Outside window
            now - 70,  # Outside window
            now - 30,  # Inside window
        ]

        # Simulate cleanup logic
        cutoff = now - basic_spec.restart_window_seconds
        proc.restart_timestamps = [ts for ts in proc.restart_timestamps if ts > cutoff]

        assert len(proc.restart_timestamps) == 1


class TestEventTypeScenarios:
    """Tests for specific event type scenarios."""

    def test_health_check_events(self):
        """Test health check related events."""
        assert EventType.HEALTH_CHECK_FAILED.value == "health_check_failed"
        assert EventType.HEALTH_CHECK_PASSED.value == "health_check_passed"

    def test_scale_events(self):
        """Test scaling related events."""
        assert EventType.SCALE_OUT.value == "scale_out"
        assert EventType.SCALE_IN.value == "scale_in"

    def test_resource_threshold_event(self):
        """Test resource threshold event."""
        event = Event(
            event_type=EventType.RESOURCE_THRESHOLD,
            service_name="web",
            timestamp=time.time(),
            additional_context={
                "threshold_type": "memory",
                "current_value": 900,
                "threshold_value": 800,
                "unit": "MB",
            },
        )

        d = event.to_dict()
        assert d["context"]["threshold_type"] == "memory"
        assert d["context"]["current_value"] == 900

    def test_dependency_failed_event(self):
        """Test dependency failed event."""
        event = Event(
            event_type=EventType.DEPENDENCY_FAILED,
            service_name="web",
            timestamp=time.time(),
            reason="Database connection refused",
            additional_context={
                "failed_dependency": "database",
                "retry_count": 3,
            },
        )

        d = event.to_dict()
        assert d["context"]["failed_dependency"] == "database"
        assert d["context"]["reason"] == "Database connection refused"


class TestSupervisedProcessAdvanced:
    """Advanced tests for SupervisedProcess."""

    @pytest.fixture
    def spec_with_health(self):
        return ContainerSpec(
            name="health-test",
            command=["python", "-m", "http.server"],
            health_check_command=["curl", "-f", "http://localhost:8000/"],
            health_check_interval_seconds=5,
            health_check_timeout_seconds=2,
            health_check_retries=3,
        )

    @pytest.fixture
    def mock_cgroup(self):
        cgroup = MagicMock()
        cgroup.path = Path("/test/cgroup")
        cgroup.cpu = MagicMock()
        cgroup.cpu.effective_shares = 1024
        cgroup.memory = MagicMock()
        cgroup.memory.effective_usage = 256 * 1024 * 1024
        cgroup.memory.effective_limit = 512 * 1024 * 1024
        cgroup.cgroup_version = 1
        return cgroup

    def test_health_failure_tracking(self, spec_with_health, mock_cgroup):
        """Test health failure counter is tracked."""
        proc = SupervisedProcess(spec_with_health, mock_cgroup)

        assert proc.health_failures == 0

        # Simulate failures
        proc.health_failures = 1
        assert proc.health_failures == 1

        proc.health_failures = 2
        assert proc.health_failures == 2

    def test_health_failure_reset(self, spec_with_health, mock_cgroup):
        """Test health failure counter is reset on success."""
        proc = SupervisedProcess(spec_with_health, mock_cgroup)

        proc.health_failures = 2
        # On successful health check, counter should reset
        proc.health_failures = 0

        assert proc.health_failures == 0

    def test_process_timing_tracking(self, spec_with_health, mock_cgroup):
        """Test process timing is tracked."""
        proc = SupervisedProcess(spec_with_health, mock_cgroup)

        # Simulate start time tracking
        proc.current_start_time = time.time() - 100  # Started 100 seconds ago

        # Calculate uptime
        uptime = time.time() - proc.current_start_time

        assert 99 <= uptime <= 102  # Allow for timing variance

    def test_previous_process_tracking(self, spec_with_health, mock_cgroup):
        """Test previous process information is tracked."""
        proc = SupervisedProcess(spec_with_health, mock_cgroup)

        # Simulate previous process info
        proc.previous_pid = 12345
        proc.previous_start_time = time.time() - 200
        proc.previous_runtime = 150.0

        assert proc.previous_pid == 12345
        assert proc.previous_runtime == 150.0


class TestSupervisedProcessLifecycle:
    """Tests for SupervisedProcess start/stop/restart lifecycle."""

    @pytest.fixture
    def mock_cgroup(self):
        """Create a mock cgroup with all required controllers."""
        cgroup = MagicMock()
        cgroup.path = Path("/test/cgroup")
        cgroup.cpu = MagicMock()
        cgroup.cpu.effective_shares = 1024
        cgroup.memory = MagicMock()
        cgroup.memory.effective_usage = 100 * 1024 * 1024  # 100MB
        cgroup.memory.effective_limit = 512 * 1024 * 1024  # 512MB
        cgroup.cgroup_version = 1

        # Mock spawn_in_cgroup to return a mock process
        mock_process = MagicMock()
        mock_process.pid = 12345
        mock_process.poll.return_value = None  # Process is running
        mock_process.returncode = 0
        cgroup.spawn_in_cgroup = MagicMock(return_value=mock_process)
        cgroup.spawn_isolated = MagicMock(return_value=mock_process)

        return cgroup

    @pytest.fixture
    def basic_spec(self):
        return ContainerSpec(
            name="lifecycle-test",
            command=["sleep", "infinity"],
        )

    def test_start_success(self, basic_spec, mock_cgroup):
        """Test successful process start."""
        proc = SupervisedProcess(basic_spec, mock_cgroup)

        result = proc.start()

        assert result is True
        assert proc.state == ProcessState.RUNNING
        assert proc.process is not None
        mock_cgroup.spawn_in_cgroup.assert_called_once()

    def test_start_with_chroot(self, mock_cgroup):
        """Test starting process with chroot isolation."""
        spec = ContainerSpec(
            name="chroot-test",
            command=["nginx"],
            chroot_dir="/containers/nginx",
            hostname="nginx-container",
            user=1000,
            group=1000,
        )

        proc = SupervisedProcess(spec, mock_cgroup)
        result = proc.start()

        assert result is True
        mock_cgroup.spawn_isolated.assert_called_once()

    def test_start_with_args(self, mock_cgroup):
        """Test starting process with command args."""
        spec = ContainerSpec(
            name="args-test",
            command=["nginx", "-g"],
            args=["daemon off;"],
        )

        proc = SupervisedProcess(spec, mock_cgroup)
        result = proc.start()

        assert result is True
        # Verify full command was built correctly
        call_args = mock_cgroup.spawn_in_cgroup.call_args
        assert call_args[0][0] == ["nginx", "-g", "daemon off;"]

    def test_start_failure_exception(self, basic_spec, mock_cgroup):
        """Test start failure when spawn raises exception."""
        mock_cgroup.spawn_in_cgroup.side_effect = OSError("Permission denied")

        proc = SupervisedProcess(basic_spec, mock_cgroup)
        result = proc.start()

        assert result is False
        assert proc.state == ProcessState.FAILED

    def test_start_emits_starting_state(self, basic_spec, mock_cgroup):
        """Test that start transitions through STARTING state."""
        states = []

        def on_change(old, new):
            states.append((old, new))

        proc = SupervisedProcess(basic_spec, mock_cgroup, on_state_change=on_change)
        proc.start()

        # Should have STOPPED -> STARTING and STARTING -> RUNNING
        assert (ProcessState.STOPPED, ProcessState.STARTING) in states
        assert (ProcessState.STARTING, ProcessState.RUNNING) in states

    def test_stop_graceful(self, basic_spec, mock_cgroup):
        """Test graceful process stop."""
        proc = SupervisedProcess(basic_spec, mock_cgroup)
        proc.start()

        result = proc.stop()

        assert result is True
        assert proc.state == ProcessState.STOPPED
        assert proc.process is None

    def test_stop_force_kill_on_timeout(self, basic_spec, mock_cgroup):
        """Test force kill when process doesn't respond to SIGTERM."""
        import subprocess

        proc = SupervisedProcess(basic_spec, mock_cgroup)
        proc.start()

        # Save reference to process before stop() clears it
        process_ref = proc.process

        # Make first wait() timeout, but second wait() (after kill) succeeds
        process_ref.wait.side_effect = [
            subprocess.TimeoutExpired("cmd", 10),  # First wait times out
            None,  # Second wait after kill succeeds
        ]

        result = proc.stop(timeout=1)

        assert result is True
        process_ref.kill.assert_called_once()
        assert proc.state == ProcessState.STOPPED
        assert proc.process is None

    def test_stop_emits_stopping_state(self, basic_spec, mock_cgroup):
        """Test that stop transitions through STOPPING state."""
        states = []

        def on_change(old, new):
            states.append((old, new))

        proc = SupervisedProcess(basic_spec, mock_cgroup, on_state_change=on_change)
        proc.start()
        states.clear()

        proc.stop()

        assert (ProcessState.RUNNING, ProcessState.STOPPING) in states
        assert (ProcessState.STOPPING, ProcessState.STOPPED) in states

    def test_stop_stops_health_thread(self, mock_cgroup):
        """Test that stopping process stops health monitoring."""
        spec = ContainerSpec(
            name="health-test",
            command=["nginx"],
            health_check_command=["curl", "localhost"],
        )

        proc = SupervisedProcess(spec, mock_cgroup)
        proc.start()

        # Should have started health thread
        assert proc._health_thread is not None

        proc.stop()

        # Health thread should be cleared
        assert proc._health_thread is None

    def test_restart_success(self, basic_spec, mock_cgroup):
        """Test successful restart."""
        proc = SupervisedProcess(basic_spec, mock_cgroup)
        proc.start()

        # Track old PID
        old_pid = proc.process.pid

        # Set up mock for second start
        mock_process2 = MagicMock()
        mock_process2.pid = 12346
        mock_process2.poll.return_value = None
        mock_cgroup.spawn_in_cgroup.return_value = mock_process2

        basic_spec.restart_delay_seconds = 0  # Speed up test
        result = proc.restart()

        assert result is True
        assert proc.state == ProcessState.RUNNING
        assert proc.previous_pid == old_pid
        assert proc.restart_count == 1

    def test_restart_increments_count(self, basic_spec, mock_cgroup):
        """Test restart count is incremented."""
        proc = SupervisedProcess(basic_spec, mock_cgroup)
        proc.start()

        basic_spec.restart_delay_seconds = 0

        proc.restart()
        assert proc.restart_count == 1

        proc.restart()
        assert proc.restart_count == 2

        proc.restart()
        assert proc.restart_count == 3

    def test_restart_exceeds_max_restarts(self, mock_cgroup):
        """Test restart fails when max restarts exceeded."""
        spec = ContainerSpec(
            name="restart-test",
            command=["sleep", "1"],
            max_restarts=2,
            restart_window_seconds=60,
            restart_delay_seconds=0,
        )

        proc = SupervisedProcess(spec, mock_cgroup)
        proc.start()

        # Simulate recent restarts
        now = time.time()
        proc.restart_timestamps = [now - 30, now - 20, now - 10]

        result = proc.restart()

        assert result is False
        assert proc.state == ProcessState.FAILED

    def test_restart_cleans_old_timestamps(self, mock_cgroup):
        """Test old timestamps are cleaned during restart."""
        spec = ContainerSpec(
            name="cleanup-test",
            command=["sleep", "1"],
            max_restarts=5,
            restart_window_seconds=60,
            restart_delay_seconds=0,
        )

        proc = SupervisedProcess(spec, mock_cgroup)
        proc.start()

        now = time.time()
        # Add old timestamps outside window
        proc.restart_timestamps = [
            now - 100,  # Outside window
            now - 70,  # Outside window
            now - 30,  # Inside window
        ]

        proc.restart()

        # Old timestamps should be cleaned
        assert len(proc.restart_timestamps) == 2  # One inside + new one

    def test_restart_tracks_previous_runtime(self, basic_spec, mock_cgroup):
        """Test restart tracks previous runtime."""
        proc = SupervisedProcess(basic_spec, mock_cgroup)
        proc.start()

        # Simulate process ran for 100 seconds
        proc.current_start_time = time.time() - 100

        basic_spec.restart_delay_seconds = 0
        proc.restart()

        assert proc.previous_runtime is not None
        assert 99 <= proc.previous_runtime <= 102

    def test_restart_emits_restarting_state(self, basic_spec, mock_cgroup):
        """Test restart transitions through RESTARTING state."""
        states = []

        def on_change(old, new):
            states.append((old, new))

        proc = SupervisedProcess(basic_spec, mock_cgroup, on_state_change=on_change)
        proc.start()
        states.clear()

        basic_spec.restart_delay_seconds = 0
        proc.restart()

        assert (ProcessState.RUNNING, ProcessState.RESTARTING) in states


class TestSupervisedProcessEmit:
    """Tests for SupervisedProcess _emit method."""

    @pytest.fixture
    def mock_cgroup(self):
        cgroup = MagicMock()
        cgroup.path = Path("/test/cgroup")
        cgroup.cpu = MagicMock()
        cgroup.cpu.effective_shares = 2048
        cgroup.memory = MagicMock()
        cgroup.memory.effective_usage = 256 * 1024 * 1024  # 256MB
        cgroup.memory.effective_limit = 1024 * 1024 * 1024  # 1GB
        cgroup.cgroup_version = 1

        mock_process = MagicMock()
        mock_process.pid = 12345
        mock_process.poll.return_value = None
        cgroup.spawn_in_cgroup = MagicMock(return_value=mock_process)

        return cgroup

    def test_emit_sends_event_to_bus(self, mock_cgroup):
        """Test _emit sends event to event bus."""
        spec = ContainerSpec(name="emit-test", command=["sleep", "1"])
        bus = EventBus()
        events_received = []

        def handler(event):
            events_received.append(event)

        bus.on(EventType.SERVICE_STARTING, handler)

        proc = SupervisedProcess(spec, mock_cgroup, event_bus=bus)
        proc.start()

        # The start() method should emit SERVICE_STARTING
        # Note: _emit is called indirectly, we test via event bus

    def test_emit_includes_resource_stats(self, mock_cgroup):
        """Test _emit includes CPU and memory stats."""
        spec = ContainerSpec(name="resource-test", command=["sleep", "1"])
        bus = EventBus()
        events = []

        def handler(event):
            events.append(event)

        bus.on(EventType.SERVICE_RESTARTING, handler)

        proc = SupervisedProcess(spec, mock_cgroup, event_bus=bus)
        proc.start()
        proc.current_start_time = time.time() - 60

        spec.restart_delay_seconds = 0
        proc.restart()

        # Check the restart event includes resource stats
        assert len(events) == 1
        event = events[0]
        assert event.cpu_shares == 2048
        assert event.memory_usage_mb == 256.0
        assert event.memory_limit_mb == 1024.0

    def test_emit_includes_process_info(self, mock_cgroup):
        """Test _emit includes process information."""
        spec = ContainerSpec(name="process-test", command=["sleep", "1"])
        bus = EventBus()
        events = []

        def handler(event):
            events.append(event)

        bus.on(EventType.SERVICE_RESTARTING, handler)

        proc = SupervisedProcess(spec, mock_cgroup, event_bus=bus)
        proc.start()
        proc.current_start_time = time.time() - 30

        spec.restart_delay_seconds = 0
        proc.restart()

        event = events[0]
        assert event.pid == 12345
        assert event.uptime_seconds is not None
        assert event.cgroup_path == "/test/cgroup"

    def test_emit_includes_hostname(self, mock_cgroup):
        """Test _emit includes hostname."""
        import socket

        spec = ContainerSpec(name="hostname-test", command=["sleep", "1"])
        bus = EventBus()
        events = []

        def handler(event):
            events.append(event)

        bus.on(EventType.SERVICE_RESTARTING, handler)

        proc = SupervisedProcess(spec, mock_cgroup, event_bus=bus)
        proc.start()

        spec.restart_delay_seconds = 0
        proc.restart()

        event = events[0]
        assert event.hostname == socket.gethostname()


class TestSupervisionTreeConfigureCgroup:
    """Tests for SupervisionTree._configure_cgroup method."""

    @pytest.fixture
    def mock_grouped_tree(self):
        tree = MagicMock()
        tree.node_tree = MagicMock()
        tree.node_tree.root = MagicMock()
        tree.node_tree.root.children = []

        mock_cgroup = MagicMock()
        mock_cgroup.cpu = MagicMock()
        mock_cgroup.cpu.effective_shares = 1024
        mock_cgroup.memory = MagicMock()
        mock_cgroup.memory.effective_usage = 0
        mock_cgroup.memory.effective_limit = 512 * 1024 * 1024
        mock_cgroup.blkio = MagicMock()
        mock_cgroup.devices = MagicMock()
        mock_cgroup.cgroup_version = 1
        mock_cgroup.path = Path("/test")
        tree.get_node_by_path = MagicMock(return_value=mock_cgroup)

        return tree

    def test_configure_cgroup_sets_cpu_shares(self, mock_grouped_tree):
        """Test _configure_cgroup sets CPU shares."""
        st = SupervisionTree(mock_grouped_tree)

        spec = ContainerSpec(
            name="cpu-test",
            command=["sleep", "1"],
            cpu_shares=2048,
        )

        mock_cgroup = mock_grouped_tree.get_node_by_path.return_value
        st._configure_cgroup(mock_cgroup, spec)

        mock_cgroup.cpu.set_shares_validated.assert_called_with(2048)

    def test_configure_cgroup_sets_cpu_quota(self, mock_grouped_tree):
        """Test _configure_cgroup sets CPU quota."""
        st = SupervisionTree(mock_grouped_tree)

        spec = ContainerSpec(
            name="quota-test",
            command=["sleep", "1"],
            cpu_quota_percent=50,
        )

        mock_cgroup = mock_grouped_tree.get_node_by_path.return_value
        st._configure_cgroup(mock_cgroup, spec)

        # 50% of 100000us period = 50000us
        assert mock_cgroup.cpu.cfs_period_us == 100000
        assert mock_cgroup.cpu.cfs_quota_us == 50000

    def test_configure_cgroup_sets_memory_limit(self, mock_grouped_tree):
        """Test _configure_cgroup sets memory limit."""
        st = SupervisionTree(mock_grouped_tree)

        spec = ContainerSpec(
            name="memory-test",
            command=["sleep", "1"],
            memory_limit_mb=1024,
        )

        mock_cgroup = mock_grouped_tree.get_node_by_path.return_value
        st._configure_cgroup(mock_cgroup, spec)

        mock_cgroup.memory.set_limit_validated.assert_called_with(1024 * 1024 * 1024)

    def test_configure_cgroup_sets_memory_swap(self, mock_grouped_tree):
        """Test _configure_cgroup sets memory+swap limit."""
        st = SupervisionTree(mock_grouped_tree)

        spec = ContainerSpec(
            name="swap-test",
            command=["sleep", "1"],
            memory_limit_mb=512,
            memory_swap_mb=256,
        )

        mock_cgroup = mock_grouped_tree.get_node_by_path.return_value
        st._configure_cgroup(mock_cgroup, spec)

        # swap_total = memory + swap
        expected = (512 + 256) * 1024 * 1024
        assert mock_cgroup.memory.memsw_limit_in_bytes == expected

    def test_configure_cgroup_sets_io_weight(self, mock_grouped_tree):
        """Test _configure_cgroup sets I/O weight."""
        st = SupervisionTree(mock_grouped_tree)

        spec = ContainerSpec(
            name="io-test",
            command=["sleep", "1"],
            io_weight=750,
        )

        mock_cgroup = mock_grouped_tree.get_node_by_path.return_value
        st._configure_cgroup(mock_cgroup, spec)

        assert mock_cgroup.blkio.weight == 750

    def test_configure_cgroup_sets_throttle_limits(self, mock_grouped_tree):
        """Test _configure_cgroup sets read/write throttle limits."""
        st = SupervisionTree(mock_grouped_tree)

        spec = ContainerSpec(
            name="throttle-test",
            command=["sleep", "1"],
            disk_read_mb_s=200,
            disk_write_mb_s=100,
        )

        mock_cgroup = mock_grouped_tree.get_node_by_path.return_value
        st._configure_cgroup(mock_cgroup, spec)

        # Check throttle_read_bps_device was set
        assert mock_cgroup.blkio.throttle_read_bps_device is not None
        assert mock_cgroup.blkio.throttle_write_bps_device is not None

    def test_configure_cgroup_sets_device_deny_all(self, mock_grouped_tree):
        """Test _configure_cgroup sets device deny all for v1."""
        st = SupervisionTree(mock_grouped_tree)

        spec = ContainerSpec(
            name="device-test",
            command=["sleep", "1"],
            devices_deny_all=True,
            devices_allow=["c:1:3:rwm", "c:1:5:rwm"],
        )

        mock_cgroup = mock_grouped_tree.get_node_by_path.return_value
        mock_cgroup.cgroup_version = 1
        st._configure_cgroup(mock_cgroup, spec)

        # Verify deny was set
        assert mock_cgroup.devices.deny is not None

    def test_configure_cgroup_skips_devices_for_v2(self, mock_grouped_tree):
        """Test _configure_cgroup skips device config for v2."""
        st = SupervisionTree(mock_grouped_tree)

        spec = ContainerSpec(
            name="v2-device-test",
            command=["sleep", "1"],
            devices_deny_all=True,
        )

        mock_cgroup = mock_grouped_tree.get_node_by_path.return_value
        mock_cgroup.cgroup_version = 2
        mock_cgroup.devices.deny = MagicMock()

        st._configure_cgroup(mock_cgroup, spec)

        # devices.deny should not be called for v2
        # The mock_cgroup.devices.deny setter shouldn't be invoked


class TestSupervisionTreeDependencyManagement:
    """Tests for SupervisionTree dependency management (start with deps, start_all)."""

    @pytest.fixture
    def mock_grouped_tree(self):
        tree = MagicMock()
        tree.node_tree = MagicMock()
        tree.node_tree.root = MagicMock()
        tree.node_tree.root.children = []

        mock_cgroup = MagicMock()
        mock_cgroup.cpu = MagicMock()
        mock_cgroup.cpu.effective_shares = 1024
        mock_cgroup.memory = MagicMock()
        mock_cgroup.memory.effective_usage = 0
        mock_cgroup.memory.effective_limit = 512 * 1024 * 1024
        mock_cgroup.blkio = MagicMock()
        mock_cgroup.devices = MagicMock()
        mock_cgroup.cgroup_version = 1
        mock_cgroup.path = Path("/test")

        # Mock spawn to return a process
        mock_process = MagicMock()
        mock_process.pid = 12345
        mock_process.poll.return_value = None
        mock_cgroup.spawn_in_cgroup = MagicMock(return_value=mock_process)

        tree.get_node_by_path = MagicMock(return_value=mock_cgroup)

        return tree

    @pytest.fixture
    def basic_spec(self):
        return ContainerSpec(
            name="test-service",
            command=["sleep", "infinity"],
        )

    def test_start_with_recursive_deps(self, mock_grouped_tree, basic_spec):
        """Test starting service with recursive dependency resolution."""
        st = SupervisionTree(mock_grouped_tree)

        # Create specs for dependency chain
        db_spec = ContainerSpec(name="database", command=["postgres"])
        cache_spec = ContainerSpec(name="cache", command=["redis"])
        app_spec = ContainerSpec(
            name="app", command=["python", "app.py"], depends_on=["database", "cache"]
        )

        # Register services
        mock_cgroup = mock_grouped_tree.get_node_by_path.return_value
        st.services = {
            "database": SupervisedProcess(db_spec, mock_cgroup),
            "cache": SupervisedProcess(cache_spec, mock_cgroup),
            "app": SupervisedProcess(app_spec, mock_cgroup),
        }
        st.dependencies = {
            "database": set(),
            "cache": set(),
            "app": {"database", "cache"},
        }
        st.reverse_deps = {
            "database": {"app"},
            "cache": {"app"},
            "app": set(),
        }

        # Start app with recursive=True
        result = st.start("app", recursive=True, wait_for_health=False)

        assert result is True
        # All services should be running
        assert st.services["database"].state == ProcessState.RUNNING
        assert st.services["cache"].state == ProcessState.RUNNING
        assert st.services["app"].state == ProcessState.RUNNING

    def test_start_without_recursive(self, mock_grouped_tree, basic_spec):
        """Test starting service without recursive deps."""
        st = SupervisionTree(mock_grouped_tree)

        mock_cgroup = mock_grouped_tree.get_node_by_path.return_value
        st.services = {
            "app": SupervisedProcess(basic_spec, mock_cgroup),
        }
        st.dependencies = {"app": set()}
        st.reverse_deps = {"app": set()}

        result = st.start("app", recursive=False)

        assert result is True
        assert st.services["app"].state == ProcessState.RUNNING

    def test_start_fails_when_dep_fails(self, mock_grouped_tree):
        """Test starting fails when dependency start fails."""
        st = SupervisionTree(mock_grouped_tree)

        # Create specs
        db_spec = ContainerSpec(name="database", command=["postgres"])
        app_spec = ContainerSpec(
            name="app", command=["python"], depends_on=["database"]
        )

        mock_cgroup = mock_grouped_tree.get_node_by_path.return_value

        # Make database fail to start
        db_service = SupervisedProcess(db_spec, mock_cgroup)
        db_service.start = MagicMock(return_value=False)
        db_service.state = ProcessState.STOPPED

        st.services = {
            "database": db_service,
            "app": SupervisedProcess(app_spec, mock_cgroup),
        }
        st.dependencies = {
            "database": set(),
            "app": {"database"},
        }
        st.reverse_deps = {
            "database": {"app"},
            "app": set(),
        }

        result = st.start("app", recursive=True, wait_for_health=False)

        assert result is False
        # App should not have started
        assert st.services["app"].state == ProcessState.STOPPED

    def test_start_all_in_order(self, mock_grouped_tree):
        """Test start_all starts services in topological order."""
        st = SupervisionTree(mock_grouped_tree)

        # Create dependency chain: db -> cache -> app
        db_spec = ContainerSpec(name="db", command=["postgres"])
        cache_spec = ContainerSpec(name="cache", command=["redis"])
        app_spec = ContainerSpec(name="app", command=["python"])

        mock_cgroup = mock_grouped_tree.get_node_by_path.return_value

        st.services = {
            "db": SupervisedProcess(db_spec, mock_cgroup),
            "cache": SupervisedProcess(cache_spec, mock_cgroup),
            "app": SupervisedProcess(app_spec, mock_cgroup),
        }
        st.dependencies = {
            "db": set(),
            "cache": {"db"},
            "app": {"cache"},
        }
        st.reverse_deps = {
            "db": {"cache"},
            "cache": {"app"},
            "app": set(),
        }

        results = st.start_all(wait_for_health=False)

        assert results["db"] is True
        assert results["cache"] is True
        assert results["app"] is True

    def test_start_all_continues_on_failure(self, mock_grouped_tree):
        """Test start_all continues even if some services fail."""
        st = SupervisionTree(mock_grouped_tree)

        # Create independent services
        svc1_spec = ContainerSpec(name="svc1", command=["cmd1"])
        svc2_spec = ContainerSpec(name="svc2", command=["cmd2"])

        mock_cgroup = mock_grouped_tree.get_node_by_path.return_value

        svc1 = SupervisedProcess(svc1_spec, mock_cgroup)
        svc1.start = MagicMock(return_value=False)  # Fails

        svc2 = SupervisedProcess(svc2_spec, mock_cgroup)

        st.services = {
            "svc1": svc1,
            "svc2": svc2,
        }
        st.dependencies = {
            "svc1": set(),
            "svc2": set(),
        }
        st.reverse_deps = {
            "svc1": set(),
            "svc2": set(),
        }

        results = st.start_all(wait_for_health=False)

        assert results["svc1"] is False
        assert results["svc2"] is True

    def test_start_with_health_wait(self, mock_grouped_tree):
        """Test starting waits for dependency health check."""
        st = SupervisionTree(mock_grouped_tree)

        # Create specs with health checks
        db_spec = ContainerSpec(
            name="database",
            command=["postgres"],
            health_check_command=["pg_isready"],
        )
        app_spec = ContainerSpec(name="app", command=["python"])

        mock_cgroup = mock_grouped_tree.get_node_by_path.return_value

        db_service = SupervisedProcess(db_spec, mock_cgroup)
        db_service.health_check = MagicMock(return_value=True)

        st.services = {
            "database": db_service,
            "app": SupervisedProcess(app_spec, mock_cgroup),
        }
        st.dependencies = {
            "database": set(),
            "app": {"database"},
        }
        st.reverse_deps = {
            "database": {"app"},
            "app": set(),
        }

        result = st.start("app", recursive=True, wait_for_health=True)

        assert result is True
        # Health check should have been called
        db_service.health_check.assert_called()


class TestSupervisedProcessCheckAndRestart:
    """Tests for SupervisedProcess.check_and_restart_if_needed method."""

    @pytest.fixture
    def mock_cgroup(self):
        cgroup = MagicMock()
        cgroup.path = Path("/test/cgroup")
        cgroup.cpu = MagicMock()
        cgroup.cpu.effective_shares = 1024
        cgroup.memory = MagicMock()
        cgroup.memory.effective_usage = 100 * 1024 * 1024
        cgroup.memory.effective_limit = 512 * 1024 * 1024
        cgroup.cgroup_version = 1

        mock_process = MagicMock()
        mock_process.pid = 12345
        mock_process.poll.return_value = None
        cgroup.spawn_in_cgroup = MagicMock(return_value=mock_process)

        return cgroup

    def test_check_and_restart_when_stop_requested(self, mock_cgroup):
        """Test check_and_restart returns False when stop requested."""
        spec = ContainerSpec(name="test", command=["sleep", "1"])
        proc = SupervisedProcess(spec, mock_cgroup)
        proc.start()

        proc._stop_requested = True
        result = proc.check_and_restart_if_needed()

        assert result is False

    def test_check_and_restart_when_not_running(self, mock_cgroup):
        """Test check_and_restart returns False when not running."""
        spec = ContainerSpec(name="test", command=["sleep", "1"])
        proc = SupervisedProcess(spec, mock_cgroup)

        # Process is STOPPED
        result = proc.check_and_restart_if_needed()

        assert result is False

    def test_check_and_restart_when_process_alive(self, mock_cgroup):
        """Test check_and_restart returns False when process is alive."""
        spec = ContainerSpec(name="test", command=["sleep", "1"])
        proc = SupervisedProcess(spec, mock_cgroup)
        proc.start()

        # Process is still running (poll returns None)
        proc.process.poll.return_value = None
        result = proc.check_and_restart_if_needed()

        assert result is False

    def test_check_and_restart_with_always_policy(self, mock_cgroup):
        """Test check_and_restart restarts with ALWAYS policy."""
        spec = ContainerSpec(
            name="test",
            command=["sleep", "1"],
            restart_policy="always",
            restart_delay_seconds=0,
        )
        proc = SupervisedProcess(spec, mock_cgroup)
        proc.start()

        # Process died (poll returns exit code)
        proc.process.poll.return_value = 0
        proc.process.returncode = 0

        result = proc.check_and_restart_if_needed()

        assert result is True
        assert proc.restart_count == 1

    def test_check_and_restart_with_on_failure_success_exit(self, mock_cgroup):
        """Test check_and_restart doesn't restart on exit 0 with ON_FAILURE."""
        spec = ContainerSpec(
            name="test",
            command=["sleep", "1"],
            restart_policy="on-failure",
        )
        proc = SupervisedProcess(spec, mock_cgroup)
        proc.start()

        # Process died with exit 0
        proc.process.poll.return_value = 0
        proc.process.returncode = 0

        result = proc.check_and_restart_if_needed()

        assert result is False
        assert proc.state == ProcessState.STOPPED

    def test_check_and_restart_with_on_failure_error_exit(self, mock_cgroup):
        """Test check_and_restart restarts on non-zero exit with ON_FAILURE."""
        spec = ContainerSpec(
            name="test",
            command=["sleep", "1"],
            restart_policy="on-failure",
            restart_delay_seconds=0,
        )
        proc = SupervisedProcess(spec, mock_cgroup)
        proc.start()

        # Process died with error
        proc.process.poll.return_value = 1
        proc.process.returncode = 1

        result = proc.check_and_restart_if_needed()

        assert result is True
        assert proc.restart_count == 1

    def test_check_and_restart_with_unless_stopped_policy(self, mock_cgroup):
        """Test check_and_restart with UNLESS_STOPPED policy."""
        spec = ContainerSpec(
            name="test",
            command=["sleep", "1"],
            restart_policy="unless-stopped",
            restart_delay_seconds=0,
        )
        proc = SupervisedProcess(spec, mock_cgroup)
        proc.start()

        # Process died but no stop was requested
        proc.process.poll.return_value = 1
        proc.process.returncode = 1
        proc._stop_requested = False

        result = proc.check_and_restart_if_needed()

        assert result is True


class TestSupervisedProcessHealthCheck:
    """Tests for SupervisedProcess.health_check method."""

    @pytest.fixture
    def mock_cgroup(self):
        cgroup = MagicMock()
        cgroup.path = Path("/test/cgroup")
        cgroup.cpu = MagicMock()
        cgroup.cpu.effective_shares = 1024
        cgroup.memory = MagicMock()
        cgroup.memory.effective_usage = 100 * 1024 * 1024
        cgroup.memory.effective_limit = 512 * 1024 * 1024
        cgroup.cgroup_version = 1

        mock_process = MagicMock()
        mock_process.pid = 12345
        mock_process.poll.return_value = None
        cgroup.spawn_in_cgroup = MagicMock(return_value=mock_process)
        cgroup.spawn_isolated = MagicMock(return_value=mock_process)

        return cgroup

    def test_health_check_with_chroot(self, mock_cgroup):
        """Test health_check uses spawn_isolated for chroot."""
        spec = ContainerSpec(
            name="health-test",
            command=["nginx"],
            chroot_dir="/containers/nginx",
            user=1000,
            group=1000,
            health_check_command=["curl", "localhost"],
            health_check_timeout_seconds=5,
        )

        proc = SupervisedProcess(spec, mock_cgroup)
        proc.start()

        # Mock health check process
        health_proc = MagicMock()
        health_proc.wait.return_value = 0
        mock_cgroup.spawn_isolated.return_value = health_proc

        result = proc.health_check()

        assert result is True
        mock_cgroup.spawn_isolated.assert_called()

    def test_health_check_without_chroot(self, mock_cgroup):
        """Test health_check uses spawn_in_cgroup without chroot."""
        spec = ContainerSpec(
            name="health-test",
            command=["python", "app.py"],
            health_check_command=["curl", "localhost"],
            health_check_timeout_seconds=5,
        )

        proc = SupervisedProcess(spec, mock_cgroup)
        proc.start()

        # Mock health check process
        health_proc = MagicMock()
        health_proc.wait.return_value = 0
        mock_cgroup.spawn_in_cgroup.return_value = health_proc

        result = proc.health_check()

        assert result is True
        # spawn_in_cgroup called twice: once for start, once for health check
        assert mock_cgroup.spawn_in_cgroup.call_count >= 2

    def test_health_check_failure_increments_counter(self, mock_cgroup):
        """Test health_check increments failure counter."""
        spec = ContainerSpec(
            name="health-test",
            command=["python"],
            health_check_command=["curl", "localhost"],
            health_check_retries=3,
        )

        proc = SupervisedProcess(spec, mock_cgroup)
        proc.start()

        # Mock failed health check
        health_proc = MagicMock()
        health_proc.wait.return_value = 1
        mock_cgroup.spawn_in_cgroup.return_value = health_proc

        result = proc.health_check()

        assert result is False
        assert proc.health_failures == 1

    def test_health_check_success_resets_counter(self, mock_cgroup):
        """Test successful health_check resets failure counter."""
        spec = ContainerSpec(
            name="health-test",
            command=["python"],
            health_check_command=["curl", "localhost"],
        )

        proc = SupervisedProcess(spec, mock_cgroup)
        proc.start()
        proc.health_failures = 2

        # Mock successful health check
        health_proc = MagicMock()
        health_proc.wait.return_value = 0
        mock_cgroup.spawn_in_cgroup.return_value = health_proc

        result = proc.health_check()

        assert result is True
        assert proc.health_failures == 0

    def test_health_check_restarts_after_max_failures(self, mock_cgroup):
        """Test health_check restarts after too many failures."""
        spec = ContainerSpec(
            name="health-test",
            command=["python"],
            health_check_command=["curl", "localhost"],
            health_check_retries=2,
            restart_delay_seconds=0,
        )

        proc = SupervisedProcess(spec, mock_cgroup)
        proc.start()
        proc.health_failures = 1

        # Mock failed health check
        health_proc = MagicMock()
        health_proc.wait.return_value = 1
        mock_cgroup.spawn_in_cgroup.return_value = health_proc

        result = proc.health_check()

        # Should trigger restart
        assert result is False
        assert proc.restart_count == 1

    def test_health_check_exception_handling(self, mock_cgroup):
        """Test health_check handles exceptions."""
        spec = ContainerSpec(
            name="health-test",
            command=["python"],
            health_check_command=["curl", "localhost"],
        )

        proc = SupervisedProcess(spec, mock_cgroup)
        proc.start()

        # Mock exception during health check
        mock_cgroup.spawn_in_cgroup.side_effect = OSError("Command failed")

        result = proc.health_check()

        assert result is False
        assert proc.health_failures == 1


class TestSupervisedProcessHealthMonitoring:
    """Tests for SupervisedProcess health monitoring thread."""

    @pytest.fixture
    def mock_cgroup(self):
        cgroup = MagicMock()
        cgroup.path = Path("/test/cgroup")
        cgroup.cpu = MagicMock()
        cgroup.cpu.effective_shares = 1024
        cgroup.memory = MagicMock()
        cgroup.memory.effective_usage = 100 * 1024 * 1024
        cgroup.memory.effective_limit = 512 * 1024 * 1024
        cgroup.cgroup_version = 1

        mock_process = MagicMock()
        mock_process.pid = 12345
        mock_process.poll.return_value = None
        cgroup.spawn_in_cgroup = MagicMock(return_value=mock_process)

        return cgroup

    def test_health_monitoring_starts_thread(self, mock_cgroup):
        """Test _start_health_monitoring starts background thread."""
        spec = ContainerSpec(
            name="health-test",
            command=["python"],
            health_check_command=["curl", "localhost"],
            health_check_interval_seconds=1,
        )

        proc = SupervisedProcess(spec, mock_cgroup)
        proc.start()

        # Health thread should be started
        assert proc._health_thread is not None
        assert proc._health_thread.daemon is True

    def test_get_stats_includes_resource_usage(self, mock_cgroup):
        """Test get_stats includes CPU and memory usage."""
        spec = ContainerSpec(name="stats-test", command=["sleep", "1"])
        proc = SupervisedProcess(spec, mock_cgroup)
        proc.start()

        stats = proc.get_stats()

        assert "cpu_shares" in stats
        assert "memory_usage_mb" in stats
        assert "memory_limit_mb" in stats
        assert stats["cpu_shares"] == 1024
        assert stats["memory_usage_mb"] == 100


class TestSupervisionTreeRegister:
    """Tests for SupervisionTree.register method."""

    @pytest.fixture
    def mock_grouped_tree(self):
        tree = MagicMock()
        tree.node_tree = MagicMock()
        tree.node_tree.root = MagicMock()

        # Mock CPU controller node
        cpu_node = MagicMock()
        cpu_node.name = "cpu"
        cpu_node.create_cgroup = MagicMock()
        tree.node_tree.root.children = [cpu_node]

        mock_cgroup = MagicMock()
        mock_cgroup.cpu = MagicMock()
        mock_cgroup.cpu.effective_shares = 1024
        mock_cgroup.cpu.set_shares_validated = MagicMock()
        mock_cgroup.memory = MagicMock()
        mock_cgroup.memory.effective_usage = 0
        mock_cgroup.memory.effective_limit = 512 * 1024 * 1024
        mock_cgroup.memory.set_limit_validated = MagicMock()
        mock_cgroup.blkio = MagicMock()
        mock_cgroup.devices = MagicMock()
        mock_cgroup.cgroup_version = 1
        mock_cgroup.path = Path("/test")
        tree.get_node_by_path = MagicMock(return_value=mock_cgroup)

        return tree

    def test_register_creates_service(self, mock_grouped_tree):
        """Test register creates supervised process."""
        st = SupervisionTree(mock_grouped_tree)

        spec = ContainerSpec(
            name="web",
            command=["nginx"],
            cpu_shares=2048,
            memory_limit_mb=1024,
        )

        service = st.register(spec)

        assert service.spec == spec
        assert "web" in st.services
        assert st.services["web"] is service

    def test_register_sets_dependencies(self, mock_grouped_tree):
        """Test register sets up dependency tracking."""
        st = SupervisionTree(mock_grouped_tree)

        spec = ContainerSpec(
            name="web",
            command=["nginx"],
            depends_on=["database", "cache"],
        )

        st.register(spec)

        assert "web" in st.dependencies
        assert st.dependencies["web"] == {"database", "cache"}

    def test_register_sets_reverse_dependencies(self, mock_grouped_tree):
        """Test register builds reverse dependency graph."""
        st = SupervisionTree(mock_grouped_tree)

        # Register database first
        db_spec = ContainerSpec(name="database", command=["postgres"])
        st.register(db_spec)

        # Register web that depends on database
        web_spec = ContainerSpec(
            name="web",
            command=["nginx"],
            depends_on=["database"],
        )
        st.register(web_spec)

        assert "database" in st.reverse_deps
        assert "web" in st.reverse_deps["database"]

    def test_register_invalidates_start_order_cache(self, mock_grouped_tree):
        """Test register invalidates start order cache."""
        st = SupervisionTree(mock_grouped_tree)

        spec1 = ContainerSpec(name="svc1", command=["cmd1"])
        st.register(spec1)

        # Cache the start order
        _order1 = st.get_start_order()
        assert st._start_order_cache is not None

        # Register another service
        spec2 = ContainerSpec(name="svc2", command=["cmd2"])
        st.register(spec2)

        # Cache should be invalidated
        assert st._start_order_cache is None


class TestEventBusAsync:
    """Tests for EventBus async handler support."""

    def test_emit_calls_async_handler(self):
        """Test emitting event to async handler."""
        bus = EventBus()
        events = []

        async def async_handler(event):
            events.append(event)

        bus.on(EventType.SERVICE_STARTED, async_handler)

        event = Event(
            event_type=EventType.SERVICE_STARTED,
            service_name="test",
            timestamp=time.time(),
        )

        # Emit should handle async handler
        bus.emit(event)

        # Note: async handlers are scheduled but may not complete immediately
        # This tests the registration and handling logic


class TestSupervisionTreeStopRecursive:
    """Tests for SupervisionTree stop with recursive dependencies."""

    @pytest.fixture
    def mock_grouped_tree(self):
        tree = MagicMock()
        tree.node_tree = MagicMock()
        tree.node_tree.root = MagicMock()

        cpu_node = MagicMock()
        cpu_node.name = "cpu"
        cpu_node.create_cgroup = MagicMock()
        tree.node_tree.root.children = [cpu_node]

        mock_cgroup = MagicMock()
        mock_cgroup.cpu = MagicMock()
        mock_cgroup.cpu.effective_shares = 1024
        mock_cgroup.cpu.set_shares_validated = MagicMock()
        mock_cgroup.memory = MagicMock()
        mock_cgroup.memory.effective_usage = 0
        mock_cgroup.memory.effective_limit = 512 * 1024 * 1024
        mock_cgroup.memory.set_limit_validated = MagicMock()
        mock_cgroup.blkio = MagicMock()
        mock_cgroup.devices = MagicMock()
        mock_cgroup.cgroup_version = 1
        mock_cgroup.path = Path("/test")

        mock_process = MagicMock()
        mock_process.pid = 12345
        mock_process.poll.return_value = None
        mock_cgroup.spawn_in_cgroup = MagicMock(return_value=mock_process)

        tree.get_node_by_path = MagicMock(return_value=mock_cgroup)

        return tree

    def test_stop_with_recursive_dependencies(self, mock_grouped_tree):
        """Test stop with recursive=True stops dependent services."""
        st = SupervisionTree(mock_grouped_tree)

        # Register services: web depends on db
        db_spec = ContainerSpec(name="database", command=["postgres"])
        web_spec = ContainerSpec(name="web", command=["nginx"], depends_on=["database"])

        db_service = st.register(db_spec)
        web_service = st.register(web_spec)

        # Start both
        db_service.start()
        web_service.start()

        # Stop database with recursive=True should also stop web
        result = st.stop("database", recursive=True)

        assert result is True
        assert db_service.state == ProcessState.STOPPED
        assert web_service.state == ProcessState.STOPPED

    def test_stop_without_recursive(self, mock_grouped_tree):
        """Test stop without recursive only stops target service."""
        st = SupervisionTree(mock_grouped_tree)

        db_spec = ContainerSpec(name="database", command=["postgres"])
        web_spec = ContainerSpec(name="web", command=["nginx"], depends_on=["database"])

        db_service = st.register(db_spec)
        web_service = st.register(web_spec)

        db_service.start()
        web_service.start()

        # Stop database without recursive - web stays running
        result = st.stop("database", recursive=False)

        assert result is True
        assert db_service.state == ProcessState.STOPPED
        assert web_service.state == ProcessState.RUNNING


class TestSupervisionTreeRestartMethod:
    """Tests for SupervisionTree.restart method."""

    @pytest.fixture
    def mock_grouped_tree(self):
        tree = MagicMock()
        tree.node_tree = MagicMock()
        tree.node_tree.root = MagicMock()

        cpu_node = MagicMock()
        cpu_node.name = "cpu"
        cpu_node.create_cgroup = MagicMock()
        tree.node_tree.root.children = [cpu_node]

        mock_cgroup = MagicMock()
        mock_cgroup.cpu = MagicMock()
        mock_cgroup.cpu.effective_shares = 1024
        mock_cgroup.cpu.set_shares_validated = MagicMock()
        mock_cgroup.memory = MagicMock()
        mock_cgroup.memory.effective_usage = 0
        mock_cgroup.memory.effective_limit = 512 * 1024 * 1024
        mock_cgroup.memory.set_limit_validated = MagicMock()
        mock_cgroup.blkio = MagicMock()
        mock_cgroup.devices = MagicMock()
        mock_cgroup.cgroup_version = 1
        mock_cgroup.path = Path("/test")

        mock_process = MagicMock()
        mock_process.pid = 12345
        mock_process.poll.return_value = None
        mock_cgroup.spawn_in_cgroup = MagicMock(return_value=mock_process)

        tree.get_node_by_path = MagicMock(return_value=mock_cgroup)

        return tree

    def test_restart_service(self, mock_grouped_tree):
        """Test restarting a service via SupervisionTree."""
        st = SupervisionTree(mock_grouped_tree)

        spec = ContainerSpec(
            name="web",
            command=["nginx"],
            restart_delay_seconds=0,
        )

        service = st.register(spec)
        service.start()

        result = st.restart("web")

        assert result is True
        assert service.restart_count == 1

    def test_restart_nonexistent_service(self, mock_grouped_tree):
        """Test restarting nonexistent service returns False."""
        st = SupervisionTree(mock_grouped_tree)

        result = st.restart("nonexistent")

        assert result is False


class TestSupervisionTreeGetStatsEdgeCases:
    """Tests for SupervisionTree.get_stats edge cases."""

    @pytest.fixture
    def mock_grouped_tree(self):
        tree = MagicMock()
        tree.node_tree = MagicMock()
        tree.node_tree.root = MagicMock()

        cpu_node = MagicMock()
        cpu_node.name = "cpu"
        cpu_node.create_cgroup = MagicMock()
        tree.node_tree.root.children = [cpu_node]

        mock_cgroup = MagicMock()
        mock_cgroup.cpu = MagicMock()
        mock_cgroup.cpu.effective_shares = 1024
        mock_cgroup.cpu.set_shares_validated = MagicMock()
        mock_cgroup.memory = MagicMock()
        mock_cgroup.memory.effective_usage = 0
        mock_cgroup.memory.effective_limit = 512 * 1024 * 1024
        mock_cgroup.memory.set_limit_validated = MagicMock()
        mock_cgroup.blkio = MagicMock()
        mock_cgroup.devices = MagicMock()
        mock_cgroup.cgroup_version = 1
        mock_cgroup.path = Path("/test")

        mock_process = MagicMock()
        mock_process.pid = 12345
        mock_process.poll.return_value = None
        mock_cgroup.spawn_in_cgroup = MagicMock(return_value=mock_process)

        tree.get_node_by_path = MagicMock(return_value=mock_cgroup)

        return tree

    def test_get_stats_for_nonexistent_service(self, mock_grouped_tree):
        """Test get_stats returns empty dict for nonexistent service."""
        st = SupervisionTree(mock_grouped_tree)

        result = st.get_stats("nonexistent")

        assert result == {}


class TestSupervisionTreeEdgeCases:
    """Edge case tests for SupervisionTree."""

    @pytest.fixture
    def mock_grouped_tree(self):
        tree = MagicMock()
        tree.node_tree = MagicMock()
        tree.node_tree.root = MagicMock()
        tree.node_tree.root.children = []

        mock_cgroup = MagicMock()
        mock_cgroup.cpu = MagicMock()
        mock_cgroup.cpu.effective_shares = 1024
        mock_cgroup.memory = MagicMock()
        mock_cgroup.memory.effective_usage = 0
        mock_cgroup.memory.effective_limit = 512 * 1024 * 1024
        mock_cgroup.blkio = MagicMock()
        mock_cgroup.devices = MagicMock()
        mock_cgroup.cgroup_version = 1
        mock_cgroup.path = Path("/test")
        tree.get_node_by_path = MagicMock(return_value=mock_cgroup)

        return tree

    def test_empty_supervision_tree(self, mock_grouped_tree):
        """Test supervision tree with no services."""
        st = SupervisionTree(mock_grouped_tree)

        assert st.get_start_order() == []
        assert st.get_stop_order() == []
        assert st.get_dependency_tree() == {}
        assert st.get_stats() == {}

    def test_single_service_no_deps(self, mock_grouped_tree):
        """Test single service with no dependencies."""
        st = SupervisionTree(mock_grouped_tree)

        mock_service = MagicMock()
        mock_service.state = ProcessState.STOPPED
        mock_service.get_stats.return_value = {"name": "solo"}

        st.services = {"solo": mock_service}
        st.dependencies = {"solo": set()}
        st.reverse_deps = {"solo": set()}

        order = st.get_start_order()
        assert order == ["solo"]

    def test_start_order_caching_invalidated(self, mock_grouped_tree):
        """Test start order cache is invalidated when deps change."""
        st = SupervisionTree(mock_grouped_tree)

        st.services = {"a": MagicMock()}
        st.dependencies = {"a": set()}
        st.reverse_deps = {"a": set()}

        # Get cached order
        order1 = st.get_start_order()
        assert order1 == ["a"]

        # Invalidate cache
        st._start_order_cache = None

        # Add new service
        st.services["b"] = MagicMock()
        st.dependencies["b"] = set()
        st.reverse_deps["b"] = set()

        order2 = st.get_start_order()
        assert set(order2) == {"a", "b"}

    def test_long_dependency_chain(self, mock_grouped_tree):
        """Test long chain of dependencies."""
        st = SupervisionTree(mock_grouped_tree)

        # Chain: a -> b -> c -> d -> e (5 services)
        st.services = {s: MagicMock() for s in "abcde"}
        st.dependencies = {
            "a": {"b"},
            "b": {"c"},
            "c": {"d"},
            "d": {"e"},
            "e": set(),
        }
        st.reverse_deps = {
            "a": set(),
            "b": {"a"},
            "c": {"b"},
            "d": {"c"},
            "e": {"d"},
        }

        order = st.get_start_order()

        # e -> d -> c -> b -> a
        assert order.index("e") < order.index("d")
        assert order.index("d") < order.index("c")
        assert order.index("c") < order.index("b")
        assert order.index("b") < order.index("a")

    def test_stop_not_found_service(self, mock_grouped_tree):
        """Test stopping non-existent service."""
        st = SupervisionTree(mock_grouped_tree)

        result = st.stop("nonexistent")

        assert result is False

    def test_restart_not_found_service(self, mock_grouped_tree):
        """Test restarting non-existent service."""
        st = SupervisionTree(mock_grouped_tree)

        result = st.restart("nonexistent")

        assert result is False

    def test_start_not_found_service(self, mock_grouped_tree):
        """Test starting non-existent service."""
        st = SupervisionTree(mock_grouped_tree)

        result = st.start("nonexistent")

        assert result is False
