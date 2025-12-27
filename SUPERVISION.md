# System Supervision with cgroupspy

Complete guide to the cgroupspy supervision system - a modern alternative to systemd with cgroup integration.

## Table of Contents

- [Overview](#overview)
- [Quick Start](#quick-start)
- [Service Configuration](#service-configuration)
- [Resource Limits](#resource-limits)
- [Health Monitoring](#health-monitoring)
- [Dependency Management](#dependency-management)
- [Event System](#event-system)
- [Complete Examples](#complete-examples)

## Overview

The cgroupspy supervision system provides:

- **Process lifecycle management** - Start, stop, restart with state tracking
- **Health monitoring** - Automatic health checks with configurable retries
- **Resource control** - CPU, memory, I/O limits via cgroups
- **Dependency management** - Services start in correct order
- **Event callbacks** - Monitor and react to system events
- **TOML configuration** - Declarative service definitions

## Quick Start

### 1. Define Service

Create `web.toml`:

```toml
[container]
name = "web-server"
command = ["nginx", "-g", "daemon off;"]

[resources]
cpu_shares = 2048
memory_limit_mb = 1024

[supervision]
restart_policy = "on-failure"

[health]
command = ["curl", "-f", "http://localhost/health"]
interval_seconds = 30
```

### 2. Run Service

```python
from pathlib import Path
from cgroupspy import GroupedTree, SupervisionTree, ContainerSpec

# Load spec
spec = ContainerSpec.from_toml(Path("web.toml"))

# Setup supervision
tree = GroupedTree()
supervision = SupervisionTree(tree)

# Register and start
service = supervision.register(spec)
service.start()

print(f"Service started: PID {service.process.pid}")
print(f"State: {service.state.value}")
```

## Service Configuration

### ContainerSpec Fields

#### Container Identity

```python
spec = ContainerSpec(
    name="service-name",        # Unique identifier
    description="Description",  # Human-readable description
    command=["executable"],     # Main command to run
    args=["--flag", "value"],  # Additional arguments
)
```

#### Working Environment

```python
spec = ContainerSpec(
    name="app",
    command=["python3", "app.py"],
    working_dir="/app",            # Working directory
    user=1000,                      # Run as UID
    group=1000,                     # Run as GID
    environment={                   # Environment variables
        "PATH": "/usr/bin",
        "HOME": "/app",
    },
)
```

#### Resource Limits

```python
spec = ContainerSpec(
    name="app",
    command=["app"],
    cpu_shares=2048,               # CPU priority (2-262144)
    cpu_quota_percent=100,         # Max CPU % (100 = 1 core)
    memory_limit_mb=1024,          # Memory hard limit
    memory_swap_mb=512,            # Additional swap
    disk_read_mb_s=100,            # Disk read throttle (MB/s)
    disk_write_mb_s=50,            # Disk write throttle (MB/s)
    io_weight=500,                 # I/O priority (100-1000)
    pids_max=100,                  # Max processes/threads
)
```

#### Complete Isolation (Optional)

```python
spec = ContainerSpec(
    name="isolated-app",
    command=["app"],
    chroot_dir="/containers/app",  # Filesystem isolation
    hostname="app-container",       # UTS namespace
    mount_proc=True,                # Mount /proc
    mount_sys=False,                # Mount /sys
    devices_deny_all=True,          # Deny all devices
    devices_allow=[                 # Whitelist devices
        "c 1:3 rwm",  # /dev/null
        "c 1:5 rwm",  # /dev/zero
    ],
)
```

## Resource Limits

### CPU Control

```python
spec = ContainerSpec(
    name="cpu-demo",
    command=["workload"],
    cpu_shares=2048,          # Relative priority (default: 1024)
    cpu_quota_percent=150,    # Max 150% CPU (1.5 cores)
)
```

**How it works:**

- `cpu_shares`: Relative weight when CPU is contended
- `cpu_quota_percent`: Hard limit (100 = 1 core, 200 = 2 cores)

### Memory Control

```python
spec = ContainerSpec(
    name="memory-demo",
    command=["app"],
    memory_limit_mb=1024,     # Hard limit: 1GB RAM
    memory_swap_mb=512,       # Additional 512MB swap
)
```

**Behavior:**

- Process killed (OOM) if exceeds `memory_limit_mb`
- `memory_swap_mb` adds to total (mem + swap = 1.5GB in example)

### I/O Control

```python
from cgroupspy import DeviceThrottle

spec = ContainerSpec(
    name="io-demo",
    command=["app"],
    disk_read_mb_s=200,       # Read throttle: 200 MB/s
    disk_write_mb_s=100,      # Write throttle: 100 MB/s
    io_weight=750,            # I/O priority (default: 500)
)
```

**Device major/minor numbers:**

- `8:0` - /dev/sda (common)
- `259:0` - /dev/nvme0n1
- Use `lsblk -o NAME,MAJ:MIN` to find device numbers

### Device Control (v1 only)

```python
spec = ContainerSpec(
    name="restricted",
    command=["app"],
    devices_deny_all=True,     # Deny all by default
    devices_allow=[
        "c 1:3 rwm",   # /dev/null
        "c 1:5 rwm",   # /dev/zero
        "c 1:8 rwm",   # /dev/random
        "c 1:9 rwm",   # /dev/urandom
        "c 5:0 rwm",   # /dev/tty
    ],
)
```

**Format**: `[type] [major]:[minor] [permissions]`

- Type: `c` (char), `b` (block), `a` (all)
- Permissions: `r` (read), `w` (write), `m` (mknod)

## Health Monitoring

### Basic Health Check

```python
spec = ContainerSpec(
    name="app",
    command=["python3", "app.py"],
    health_check_command=["curl", "-f", "http://localhost:8000/health"],
    health_check_interval_seconds=30,   # Check every 30s
    health_check_timeout_seconds=5,     # Timeout after 5s
    health_check_retries=3,             # Restart after 3 failures
)
```

**Behavior:**

1. Service starts
2. Every 30s, health check runs in background thread
3. If check fails 3 times consecutively, service restarts automatically
4. On successful check, failure counter resets

### Health Check in Isolated Environment

```python
spec = ContainerSpec(
    name="isolated-app",
    command=["app"],
    chroot_dir="/containers/app",
    health_check_command=["curl", "localhost:8000"],
)
```

When `chroot_dir` is set, health checks run inside the same isolated environment.

## Restart Policies

### Policy Types

```python
class RestartPolicy(Enum):
    NO = "no"                      # Never restart
    ALWAYS = "always"              # Always restart
    ON_FAILURE = "on-failure"      # Restart on non-zero exit
    UNLESS_STOPPED = "unless-stopped"  # Restart unless manually stopped
```

### Rate Limiting

```python
spec = ContainerSpec(
    name="app",
    command=["app"],
    restart_policy="always",
    restart_delay_seconds=5,       # Wait 5s between restarts
    max_restarts=5,                # Max 5 restarts
    restart_window_seconds=60,     # Within 60s window
)
```

**Behavior:**

- If service restarts more than 5 times in 60 seconds, it enters `FAILED` state
- Prevents rapid restart loops

## Dependency Management

### Basic Dependencies

```python
# Database service (no dependencies)
db_spec = ContainerSpec(
    name="database",
    command=["postgres"],
)

# Web service (depends on database)
web_spec = ContainerSpec(
    name="web",
    command=["nginx"],
    depends_on=["database"],  # Wait for database
)

# Register both
supervision = SupervisionTree(tree)
supervision.register(db_spec)
supervision.register(web_spec)

# Start all in correct order
supervision.start_all()  # Starts database, then web
```

### Topological Ordering

The supervision tree automatically orders services:

```python
# Complex dependency graph
specs = [
    ContainerSpec(name="db", command=["postgres"]),
    ContainerSpec(name="cache", command=["redis"], depends_on=["db"]),
    ContainerSpec(name="api", command=["api"], depends_on=["db", "cache"]),
    ContainerSpec(name="web", command=["nginx"], depends_on=["api"]),
]

for spec in specs:
    supervision.register(spec)

# Automatically starts in order: db → cache → api → web
supervision.start_all()
```

### Cascading Stop

```python
# Stop with dependents
supervision.stop("database", recursive=True)
# Stops: web → api → cache → database (reverse order)

# Stop without dependents
supervision.stop("database", recursive=False)
# Only stops database (may break dependents!)
```

## Event System

### Event Types

```python
class EventType(Enum):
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
```

### Sync Callbacks

```python
from cgroupspy import EventBus, EventType

bus = EventBus()

def log_starts(event):
    """Simple sync callback."""
    print(f"Service {event.service_name} started at PID {event.pid}")

bus.on(EventType.SERVICE_STARTED, log_starts)
```

### Async Callbacks

```python
async def send_to_slack(event):
    """Async callback - automatically detected!"""
    async with aiohttp.ClientSession() as session:
        await session.post(
            "https://hooks.slack.com/services/...",
            json={"text": f"Service {event.service_name}: {event.event_type.value}"}
        )

bus.on(EventType.SERVICE_FAILED, send_to_slack)
```

**Auto-detection:** EventBus automatically detects sync vs async handlers using `inspect.iscoroutinefunction()`.

### Event Context

Every event includes complete context:

```python
def handle_restart(event):
    print(f"Service: {event.service_name}")
    print(f"Event: {event.event_type.value}")

    # Process info
    print(f"Current PID: {event.pid}")
    print(f"Previous PID: {event.previous_pid}")

    # Timing
    print(f"Uptime: {event.uptime_seconds}s")
    print(f"Previous runtime: {event.previous_runtime_seconds}s")

    # Resources
    print(f"CPU shares: {event.cpu_shares}")
    print(f"Memory: {event.memory_usage_mb}MB / {event.memory_limit_mb}MB")

    # Host info
    print(f"Host: {event.hostname}")
    print(f"Cgroup: {event.cgroup_path}")

    # Context
    print(f"Reason: {event.reason}")
    print(f"Additional: {event.additional_context}")
```

## Complete Examples

### Example 1: Simple Web Server

```python
from cgroupspy import GroupedTree, SupervisionTree, ContainerSpec

# Setup
tree = GroupedTree()
supervision = SupervisionTree(tree)

# Define service
spec = ContainerSpec(
    name="nginx",
    command=["nginx", "-g", "daemon off;"],
    cpu_shares=2048,
    memory_limit_mb=512,
    restart_policy="always",
)

# Start
service = supervision.register(spec)
service.start()

# Monitor
import time
while True:
    stats = service.get_stats()
    print(f"State: {stats['state']}, Memory: {stats.get('memory_usage_mb', 0)}MB")
    time.sleep(5)
```

### Example 2: Multi-Service Application

```python
from cgroupspy import GroupedTree, SupervisionTree, ContainerSpec

tree = GroupedTree()
supervision = SupervisionTree(tree)

# Database
db = ContainerSpec(
    name="postgres",
    command=["postgres"],
    memory_limit_mb=2048,
    restart_policy="always",
)

# Cache
cache = ContainerSpec(
    name="redis",
    command=["redis-server"],
    memory_limit_mb=512,
    depends_on=["postgres"],
)

# API
api = ContainerSpec(
    name="api",
    command=["python3", "api.py"],
    memory_limit_mb=1024,
    depends_on=["postgres", "redis"],
    health_check_command=["curl", "-f", "http://localhost:8000/health"],
)

# Register all
for spec in [db, cache, api]:
    supervision.register(spec)

# Start all in dependency order
supervision.start_all()
```

### Example 3: With Event Monitoring

```python
from cgroupspy import GroupedTree, SupervisionTree, ContainerSpec, EventBus, EventType

# Setup event bus
bus = EventBus()

def alert_on_failure(event):
    print(f"ALERT: {event.service_name} failed!")
    print(f"Reason: {event.reason}")
    print(f"Exit code: {event.exit_code}")

def log_restarts(event):
    print(f"Restart: {event.service_name} (count: {event.additional_context.get('restart_count')})")

bus.on(EventType.SERVICE_FAILED, alert_on_failure)
bus.on(EventType.SERVICE_RESTARTING, log_restarts)

# Create service with event bus
tree = GroupedTree()
supervision = SupervisionTree(tree)

spec = ContainerSpec(
    name="app",
    command=["python3", "app.py"],
    restart_policy="on-failure",
    max_restarts=5,
)

service = supervision.register(spec)
service.event_bus = bus  # Attach event bus
service.start()
```

### Example 4: Complete Isolation

```python
from cgroupspy import GroupedTree, SupervisionTree, ContainerSpec

spec = ContainerSpec(
    name="sandboxed-app",
    command=["python3", "untrusted.py"],

    # Resource limits
    cpu_shares=512,
    memory_limit_mb=256,
    pids_max=50,

    # Complete isolation
    chroot_dir="/containers/sandbox",
    hostname="sandbox-container",
    user=65534,  # nobody
    group=65534,  # nogroup
    mount_proc=True,
    mount_sys=False,

    # Minimal device access
    devices_deny_all=True,
    devices_allow=[
        "c 1:3 rwm",   # /dev/null
        "c 1:5 rwm",   # /dev/zero
        "c 1:8 rwm",   # /dev/random
        "c 1:9 rwm",   # /dev/urandom
    ],

    # Health check
    health_check_command=["pgrep", "python3"],
    health_check_interval_seconds=10,
)

# This runs with:
# - Filesystem isolation (chroot)
# - Resource limits (CPU, memory, PIDs)
# - Minimal device access
# - Unprivileged user
# - Health monitoring
```

## Programmatic API

### SupervisedProcess Methods

```python
from cgroupspy import SupervisedProcess, ProcessState

# Start service
success = service.start()  # Returns True if started

# Check state
print(service.state)  # ProcessState.RUNNING

# Stop service
service.stop(timeout=10)  # SIGTERM, then SIGKILL after timeout

# Restart service
service.restart()  # Stop, wait, start

# Health check
healthy = service.health_check()  # Returns True if healthy

# Get stats
stats = service.get_stats()
print(stats)
# {
#     'name': 'app',
#     'state': 'running',
#     'pid': 12345,
#     'restart_count': 2,
#     'cpu_shares': 2048,
#     'memory_usage_mb': 256,
#     'memory_limit_mb': 1024,
# }
```

### SupervisionTree Methods

```python
from cgroupspy import SupervisionTree

# Register service
service = supervision.register(spec)

# Start single service
supervision.start("app", recursive=True)  # Start with dependencies

# Start all services
results = supervision.start_all()  # Returns {name: success}

# Stop single service
supervision.stop("app", recursive=True)  # Stop with dependents

# Restart service
supervision.restart("app")

# Get stats
stats = supervision.get_stats()  # All services
app_stats = supervision.get_stats("app")  # Single service

# Get system stats
system_stats = supervision.get_system_stats()
# {
#     'total_services': 5,
#     'running': 3,
#     'stopped': 1,
#     'failed': 1,
#     'total_memory_usage_mb': 2048,
# }

# Get dependency info
deps = supervision.get_service_dependencies("app")
# {
#     'name': 'app',
#     'depends_on': ['database', 'cache'],
#     'required_by': ['frontend'],
#     'can_start': True,  # All dependencies running
# }
```

## State Machine

### Process States

```python
class ProcessState(Enum):
    STOPPED = "stopped"
    STARTING = "starting"
    RUNNING = "running"
    STOPPING = "stopping"
    FAILED = "failed"
    RESTARTING = "restarting"
```

### State Transitions

```
STOPPED → STARTING → RUNNING
                ↓
              STOPPING → STOPPED
                ↓
              FAILED

RUNNING → RESTARTING → STARTING → RUNNING
```

### State Callbacks

```python
def on_state_change(old_state, new_state):
    print(f"Transition: {old_state.value} → {new_state.value}")

service = SupervisedProcess(
    spec,
    cgroup,
    on_state_change=on_state_change
)
```

## TOML Configuration Format

### Complete Example

```toml
# ============================================================================
# Container Identity
# ============================================================================
[container]
name = "my-service"
description = "Example service with all options"
command = ["python3", "-m", "http.server"]
args = ["8000"]
working_dir = "/app"
user = 1000
group = 1000

# ============================================================================
# Resource Limits
# ============================================================================
[resources]
cpu_shares = 2048              # CPU priority
cpu_quota_percent = 100        # Max 1 core
memory_limit_mb = 1024         # 1GB RAM
memory_swap_mb = 512           # +512MB swap
disk_read_mb_s = 100           # Read: 100 MB/s
disk_write_mb_s = 50           # Write: 50 MB/s
io_weight = 500                # I/O priority
pids_max = 100                 # Max processes

# ============================================================================
# Isolation (Optional)
# ============================================================================
[isolation]
chroot_dir = "/containers/app"
hostname = "app-container"
mount_proc = true
mount_sys = false

# ============================================================================
# Device Access (v1 only)
# ============================================================================
[devices]
deny_all = true
allow = [
    "c:1:3:rwm",  # /dev/null
    "c:1:5:rwm",  # /dev/zero
]

# ============================================================================
# Environment Variables
# ============================================================================
[environment]
PATH = "/usr/local/bin:/usr/bin"
HOME = "/app"
DATABASE_URL = "postgres://localhost/db"

# ============================================================================
# Supervision
# ============================================================================
[supervision]
restart_policy = "on-failure"
restart_delay_seconds = 5
max_restarts = 5
restart_window_seconds = 60

# ============================================================================
# Health Monitoring
# ============================================================================
[health]
command = ["curl", "-f", "http://localhost:8000/health"]
interval_seconds = 30
timeout_seconds = 5
retries = 3

# ============================================================================
# Dependencies
# ============================================================================
[depends]
on = ["database", "cache"]
required_by = ["frontend"]
```

### Loading from TOML

```python
from pathlib import Path
from cgroupspy import ContainerSpec

spec = ContainerSpec.from_toml(Path("service.toml"))
print(spec.name)
print(spec.command)
print(spec.cpu_shares)
```

## Event Callback Examples

### Monitoring

```python
def log_all_events(event):
    """Log all system events."""
    print(f"{event.timestamp}: {event.event_type.value} - {event.service_name}")

bus.on(EventType.SERVICE_STARTED, log_all_events)
bus.on(EventType.SERVICE_STOPPED, log_all_events)
bus.on(EventType.SERVICE_FAILED, log_all_events)
```

### Alerting

```python
def send_alert(event):
    """Send alert on service failure."""
    if event.exit_code and event.exit_code != 0:
        # Send to PagerDuty, Slack, email, etc.
        alert(
            title=f"Service {event.service_name} failed",
            details=f"Exit code: {event.exit_code}, Reason: {event.reason}",
            severity="critical",
        )

bus.on(EventType.SERVICE_FAILED, send_alert)
```

### Resource Monitoring

```python
def check_memory_usage(event):
    """Alert on high memory usage."""
    if event.memory_usage_mb and event.memory_limit_mb:
        usage_percent = (event.memory_usage_mb / event.memory_limit_mb) * 100

        if usage_percent > 90:
            print(f"HIGH MEMORY: {event.service_name} at {usage_percent:.1f}%")

bus.on(EventType.SERVICE_STARTED, check_memory_usage)
```

### Prometheus Metrics

```python
from prometheus_client import Counter, Gauge

# Metrics
restarts = Counter('service_restarts_total', 'Total restarts', ['service'])
memory_usage = Gauge('service_memory_mb', 'Memory usage MB', ['service'])

def update_metrics(event):
    """Update Prometheus metrics."""
    if event.event_type == EventType.SERVICE_RESTARTING:
        restarts.labels(service=event.service_name).inc()

    if event.memory_usage_mb:
        memory_usage.labels(service=event.service_name).set(event.memory_usage_mb)

bus.on(EventType.SERVICE_RESTARTING, update_metrics)
bus.on(EventType.SERVICE_STARTED, update_metrics)
```

## SystemManager (Complete Orchestrator)

### Setup

```python
from pathlib import Path
from cgroupspy import SystemManager

# Create manager with service directory
manager = SystemManager(specs_dir=Path("/etc/cgroupspy/services"))

# Load all .toml files from directory
manager.load_all_services()

# Start all services
manager.start_all()

# Run supervision loop
manager.run()  # Blocks, handles restarts/health checks
```

### Directory Structure

```
/etc/cgroupspy/services/
├── database.toml
├── cache.toml
├── api.toml
└── web.toml
```

Each `.toml` file is automatically loaded and supervised.

## Best Practices

### 1. Resource Limits

Always set memory limits to prevent OOM kills:

```python
spec = ContainerSpec(
    name="app",
    command=["app"],
    memory_limit_mb=1024,  # Required!
    cpu_shares=2048,       # Recommended
)
```

### 2. Health Checks

Add health checks for auto-recovery:

```python
spec = ContainerSpec(
    name="web",
    command=["nginx"],
    health_check_command=["curl", "-f", "http://localhost/health"],
    health_check_interval_seconds=30,
    health_check_retries=3,
)
```

### 3. Restart Policies

Use appropriate restart policy:

```python
# Long-running services
restart_policy="always"

# Batch jobs that should succeed
restart_policy="on-failure"

# Services that should stay stopped when manually stopped
restart_policy="unless-stopped"
```

### 4. Rate Limiting

Prevent restart loops:

```python
spec = ContainerSpec(
    name="app",
    command=["app"],
    max_restarts=5,            # Max 5 restarts
    restart_window_seconds=60,  # Within 60 seconds
)
```

### 5. Event Monitoring

Always monitor critical services:

```python
def alert_on_failure(event):
    # Send to alerting system
    pass

bus.on(EventType.SERVICE_FAILED, alert_on_failure)
```

## Troubleshooting

### Service Won't Start

```python
stats = service.get_stats()
print(f"State: {stats['state']}")
print(f"Restart count: {stats['restart_count']}")

# Check dependencies
deps = supervision.get_service_dependencies("app")
if not deps.get('can_start'):
    print(f"Cannot start - dependencies not running: {deps['depends_on']}")
```

### High Restart Rate

```python
# Check restart timestamps
print(service.restart_timestamps)

# Increase restart window
spec.restart_window_seconds = 120
spec.max_restarts = 10
```

### Health Checks Failing

```python
# Test health check manually
result = service.health_check()
print(f"Health check result: {result}")
print(f"Failures: {service.health_failures}")

# Adjust timeouts
spec.health_check_timeout_seconds = 10
spec.health_check_retries = 5
```

## Deployment Patterns

### Blue-Green Deployment

Zero-downtime deployment by switching between two identical environments:

```python
from cgroupspy import GroupedTree, SupervisionTree, ContainerSpec

tree = GroupedTree()
supervision = SupervisionTree(tree)

# Blue environment (current production)
blue_spec = ContainerSpec(
    name="app-blue",
    command=["python3", "app.py"],
    cpu_shares=2048,
    memory_limit_mb=1024,
)

# Green environment (new version)
green_spec = ContainerSpec(
    name="app-green",
    command=["python3", "app.py"],  # New code
    cpu_shares=2048,
    memory_limit_mb=1024,
)

# Register both
blue_service = supervision.register(blue_spec)
green_service = supervision.register(green_spec)

# 1. Blue is running (production)
blue_service.start()

# 2. Deploy green (new version)
green_service.start()

# 3. Wait for green to be healthy
import time
for _ in range(10):
    if green_service.health_check():
        break
    time.sleep(1)

# 4. Switch traffic to green
switch_load_balancer_to("app-green")

# 5. Stop blue (old version)
blue_service.stop()

# 6. Cleanup
supervision.tree.get_node_by_path("/app-blue").delete_cgroup("app-blue")
```

### Canary Deployment

Gradual rollout with automatic rollback:

```python
from cgroupspy import GroupedTree, SupervisionTree, ContainerSpec

tree = GroupedTree()
supervision = SupervisionTree(tree)

# Stable version
stable_spec = ContainerSpec(
    name="app-stable",
    command=["python3", "app.py"],
    cpu_shares=4096,  # 90% traffic
    memory_limit_mb=2048,
)

# Canary version (10% traffic)
canary_spec = ContainerSpec(
    name="app-canary",
    command=["python3", "app.py"],  # New code
    cpu_shares=512,  # 10% traffic
    memory_limit_mb=256,
    health_check_command=["curl", "-f", "http://localhost/health"],
    max_restarts=1,  # Fail fast on canary
)

stable = supervision.register(stable_spec)
canary = supervision.register(canary_spec)

stable.start()
canary.start()

# Observe canary for 5 minutes
import time
observation_period = 300
start = time.time()

while time.time() - start < observation_period:
    canary_stats = canary.get_stats()

    if canary_stats['state'] == 'failed':
        print("Canary failed - rolling back!")
        canary.stop()
        break

    if canary_stats['restart_count'] > 0:
        print("Canary restarted - rolling back!")
        canary.stop()
        break

    time.sleep(10)
else:
    print("Canary successful - promoting to production")
    # Gradually shift traffic from stable to canary
```

### Auto-Scaling

Scale instances based on load:

```python
from cgroupspy import GroupedTree, SupervisionTree, ContainerSpec

class AutoScaler:
    def __init__(self, service_name: str, min_instances: int, max_instances: int):
        self.tree = GroupedTree()
        self.supervision = SupervisionTree(self.tree)
        self.service_name = service_name
        self.min_instances = min_instances
        self.max_instances = max_instances
        self.instances = []

    def scale_out(self):
        """Add an instance."""
        if len(self.instances) >= self.max_instances:
            return False

        instance_id = len(self.instances)
        spec = ContainerSpec(
            name=f"{self.service_name}-{instance_id}",
            command=["python3", "worker.py", str(instance_id)],
            cpu_shares=1024,
            memory_limit_mb=512,
        )

        service = self.supervision.register(spec)
        service.start()
        self.instances.append(service)
        return True

    def scale_in(self):
        """Remove an instance."""
        if len(self.instances) <= self.min_instances:
            return False

        service = self.instances.pop()
        service.stop()
        return True

    def check_and_scale(self):
        """Scale based on metrics."""
        # Get aggregate memory usage
        total_usage = sum(
            s.get_stats().get('memory_usage_mb', 0)
            for s in self.instances
        )
        total_limit = sum(
            s.get_stats().get('memory_limit_mb', 512)
            for s in self.instances
        )

        usage_percent = (total_usage / total_limit) * 100

        if usage_percent > 80:
            self.scale_out()
            print(f"Scaled out to {len(self.instances)} instances")
        elif usage_percent < 30 and len(self.instances) > self.min_instances:
            self.scale_in()
            print(f"Scaled in to {len(self.instances)} instances")

# Usage
scaler = AutoScaler("worker", min_instances=2, max_instances=10)

# Start with minimum
for _ in range(scaler.min_instances):
    scaler.scale_out()

# Auto-scale based on load
import time
while True:
    scaler.check_and_scale()
    time.sleep(30)
```

## Monitoring Integrations

### Prometheus Metrics

Export metrics to Prometheus:

```python
from prometheus_client import Counter, Gauge, start_http_server
from cgroupspy import EventBus, EventType

# Define metrics
service_restarts = Counter('service_restarts_total', 'Service restarts', ['service'])
service_state = Gauge('service_state', 'Service state (1=running)', ['service'])
memory_usage = Gauge('service_memory_mb', 'Memory usage MB', ['service'])
cpu_shares = Gauge('service_cpu_shares', 'CPU shares', ['service'])

# Create event handlers
def update_prometheus_metrics(event):
    """Update Prometheus metrics on events."""
    if event.event_type == EventType.SERVICE_RESTARTING:
        service_restarts.labels(service=event.service_name).inc()

    if event.event_type == EventType.SERVICE_STARTED:
        service_state.labels(service=event.service_name).set(1)

    if event.event_type == EventType.SERVICE_STOPPED:
        service_state.labels(service=event.service_name).set(0)

    # Update resource metrics
    if event.memory_usage_mb:
        memory_usage.labels(service=event.service_name).set(event.memory_usage_mb)
    if event.cpu_shares:
        cpu_shares.labels(service=event.service_name).set(event.cpu_shares)

# Register handlers
bus = EventBus()
bus.on(EventType.SERVICE_RESTARTING, update_prometheus_metrics)
bus.on(EventType.SERVICE_STARTED, update_prometheus_metrics)
bus.on(EventType.SERVICE_STOPPED, update_prometheus_metrics)

# Start Prometheus HTTP server
start_http_server(9090)

# Metrics now available at http://localhost:9090/metrics
```

### Slack Notifications

Send alerts to Slack:

```python
import asyncio
import aiohttp
from cgroupspy import EventBus, EventType

async def send_slack_alert(event):
    """Send Slack notification (async)."""
    webhook_url = "https://hooks.slack.com/services/YOUR/WEBHOOK/URL"

    color = "danger" if "FAILED" in event.event_type.value else "good"

    message = {
        "text": f"Service Alert: {event.service_name}",
        "attachments": [{
            "color": color,
            "fields": [
                {"title": "Event", "value": event.event_type.value, "short": True},
                {"title": "PID", "value": str(event.pid), "short": True},
                {"title": "Host", "value": event.hostname, "short": True},
                {"title": "Memory", "value": f"{event.memory_usage_mb:.0f}MB", "short": True},
            ],
            "footer": event.cgroup_path,
            "ts": int(event.timestamp),
        }]
    }

    async with aiohttp.ClientSession() as session:
        await session.post(webhook_url, json=message)

# Register async handler (auto-detected!)
bus = EventBus()
bus.on(EventType.SERVICE_FAILED, send_slack_alert)
bus.on(EventType.SERVICE_RESTARTING, send_slack_alert)
```

### PagerDuty Integration

Trigger incidents for critical failures:

```python
import asyncio
import aiohttp
from cgroupspy import EventBus, EventType

async def trigger_pagerduty(event):
    """Create PagerDuty incident."""
    api_key = "YOUR_PAGERDUTY_API_KEY"

    incident = {
        "routing_key": api_key,
        "event_action": "trigger",
        "dedup_key": f"{event.service_name}-failure",
        "payload": {
            "summary": f"Service {event.service_name} failed",
            "severity": "critical",
            "source": event.hostname,
            "custom_details": {
                "pid": event.pid,
                "exit_code": event.exit_code,
                "memory_usage_mb": event.memory_usage_mb,
                "uptime_seconds": event.uptime_seconds,
                "restart_count": event.additional_context.get('restart_count'),
            }
        }
    }

    async with aiohttp.ClientSession() as session:
        await session.post(
            "https://events.pagerduty.com/v2/enqueue",
            json=incident
        )

bus = EventBus()
bus.on(EventType.SERVICE_FAILED, trigger_pagerduty)
```

## Operational Guides

### Continuous Monitoring Loop

Monitor all services in production:

```python
from cgroupspy import SystemManager
import time

manager = SystemManager()
manager.load_all_services()
manager.start_all()

while True:
    system_stats = manager.supervision.get_system_stats()

    print(f"\nSYSTEM: {system_stats['running']}/{system_stats['total_services']} running")
    print(f"Total Memory: {system_stats.get('total_memory_usage_mb', 0):.0f}MB")

    # Check each service
    for name in manager.supervision.services:
        stats = manager.supervision.get_stats(name)

        if stats['state'] != 'running':
            print(f"  ✗ {name}: {stats['state']}")
            continue

        # Memory pressure check
        if stats.get('memory_usage_mb') and stats.get('memory_limit_mb'):
            usage_pct = (stats['memory_usage_mb'] / stats['memory_limit_mb']) * 100

            if usage_pct > 90:
                print(f"  🔴 {name}: CRITICAL {usage_pct:.0f}% memory")
            elif usage_pct > 75:
                print(f"  🟡 {name}: WARNING {usage_pct:.0f}% memory")
            else:
                print(f"  ✓ {name}: {usage_pct:.0f}% memory")

        # Restart tracking
        if stats['restart_count'] > 5:
            print(f"  ⚠️  {name}: {stats['restart_count']} restarts (high!)")

    time.sleep(10)  # Update every 10 seconds
```

### Dynamic Service Management

Start/stop services based on demand:

```python
from cgroupspy import SystemManager

manager = SystemManager()
manager.load_all_services()

# Start core services
manager.start_service('database')
manager.start_service('cache')

# Conditional startup based on health
while True:
    db_stats = manager.supervision.get_stats('database')

    # Only start backend if database is healthy
    if db_stats.get('state') == 'running' and db_stats.get('health_failures', 0) == 0:
        backend_stats = manager.supervision.get_stats('backend')
        if not backend_stats or backend_stats['state'] != 'running':
            print("Database healthy - starting backend")
            manager.start_service('backend')

    time.sleep(10)
```

### Rolling Restart

Restart services one at a time:

```python
from cgroupspy import SupervisionTree
import time

def rolling_restart(supervision: SupervisionTree, service_names: list[str]):
    """Restart services one at a time for zero downtime."""
    for name in service_names:
        print(f"Restarting {name}...")
        supervision.restart(name)

        # Wait for stabilization
        for _ in range(30):  # 30 seconds
            stats = supervision.get_stats(name)
            if stats['state'] == 'running' and stats.get('health_failures', 0) == 0:
                break
            time.sleep(1)
        else:
            print(f"Warning: {name} not healthy after restart")

        print(f"✓ {name} restarted successfully")
        time.sleep(5)  # Buffer between restarts

# Usage
rolling_restart(supervision, ["worker-1", "worker-2", "worker-3"])
```

## Advanced Usage

### Custom State Callbacks

```python
def track_state_changes(old_state, new_state):
    """Track all state transitions."""
    print(f"{old_state.value} → {new_state.value}")

    # Send to time-series database
    influx.write_point(
        measurement="service_state",
        tags={"service": spec.name},
        fields={"state": new_state.value},
    )

service = SupervisedProcess(spec, cgroup, on_state_change=track_state_changes)
```

### Supervision Loop

```python
# Run custom supervision logic
while True:
    for service in supervision.services.values():
        # Auto-restart if needed
        service.check_and_restart_if_needed()

        # Check resource usage
        stats = service.get_stats()
        if stats.get('memory_usage_mb', 0) > 900:
            print(f"Warning: {service.spec.name} high memory")

    time.sleep(1)
```

### Programmatic Service Creation

```python
# Create services programmatically
services = []
for i in range(10):
    spec = ContainerSpec(
        name=f"worker-{i}",
        command=["python3", "worker.py", str(i)],
        cpu_shares=1024,
        memory_limit_mb=512,
    )
    services.append(supervision.register(spec))

# Start all workers
for service in services:
    service.start()
```

## ContainerSpec Field Reference

Complete reference for all ContainerSpec fields with types, defaults, and constraints.

### Identity Fields

| Field         | Type  | Default      | Description                |
| ------------- | ----- | ------------ | -------------------------- |
| `name`        | `str` | **required** | Unique service identifier  |
| `description` | `str` | `""`         | Human-readable description |

### Execution Fields

| Field         | Type        | Default | Description                     |
| ------------- | ----------- | ------- | ------------------------------- |
| `command`     | `list[str]` | `[]`    | Main command to execute         |
| `args`        | `list[str]` | `[]`    | Additional command arguments    |
| `working_dir` | `str`       | `"/"`   | Working directory for process   |
| `user`        | `int`       | `65534` | UID to run as (65534 = nobody)  |
| `group`       | `int`       | `65534` | GID to run as (65534 = nogroup) |

### Resource Limit Fields

| Field               | Type          | Default | Constraints                 | Description                       |
| ------------------- | ------------- | ------- | --------------------------- | --------------------------------- |
| `cpu_shares`        | `int`         | `1024`  | v1: 2-262144<br>v2: 1-10000 | CPU priority weight               |
| `cpu_quota_percent` | `int \| None` | `None`  | >= 1 or None                | Max CPU percentage (100 = 1 core) |
| `memory_limit_mb`   | `int`         | `512`   | >= 4 MB                     | Hard memory limit in megabytes    |
| `memory_swap_mb`    | `int`         | `0`     | >= 0                        | Additional swap in megabytes      |
| `disk_read_mb_s`    | `int`         | `100`   | >= 0                        | Disk read throttle (MB/s)         |
| `disk_write_mb_s`   | `int`         | `50`    | >= 0                        | Disk write throttle (MB/s)        |
| `io_weight`         | `int`         | `500`   | 100-1000                    | I/O priority weight               |
| `pids_max`          | `int`         | `100`   | >= 1                        | Maximum processes/threads         |

**CPU shares explained:**

- Lower values = less CPU time when contended
- Higher values = more CPU time when contended
- Default 1024 = normal priority
- Example: shares=2048 gets 2x more CPU than shares=1024 when both compete

**CPU quota explained:**

- `100` = max 1 full core (100% of one CPU)
- `200` = max 2 cores (200% CPU)
- `50` = max 0.5 cores (50% of one CPU)
- `None` = unlimited

**Memory limit:**

- Minimum: 4 MB (one memory page)
- Process is OOM-killed if it exceeds limit
- Should be page-aligned (multiples of 4096 bytes) for best performance

### Isolation Fields

| Field        | Type          | Default | Description                                     |
| ------------ | ------------- | ------- | ----------------------------------------------- |
| `chroot_dir` | `str \| None` | `None`  | Path to chroot directory (filesystem isolation) |
| `hostname`   | `str \| None` | `None`  | Container hostname (UTS namespace)              |
| `mount_proc` | `bool`        | `True`  | Mount /proc in chroot                           |
| `mount_sys`  | `bool`        | `False` | Mount /sys in chroot (usually not needed)       |

**Chroot usage:**

- If `chroot_dir` is set, process runs with filesystem isolation
- Requires `spawn_isolated()` (automatically used)
- Directory must contain complete rootfs (bin/, lib/, etc.)

### Device Control Fields (cgroups v1 only)

| Field              | Type        | Default   | Description                  |
| ------------------ | ----------- | --------- | ---------------------------- |
| `devices_deny_all` | `bool`      | `True`    | Deny all devices by default  |
| `devices_allow`    | `list[str]` | See below | Whitelist of allowed devices |

**Default allowed devices:**

```python
[
    "c:1:3:rwm",   # /dev/null
    "c:1:5:rwm",   # /dev/zero
    "c:1:8:rm",    # /dev/random
    "c:1:9:rm",    # /dev/urandom
]
```

**Device specification format:**

```
[type]:[major]:[minor]:[permissions]
```

- **Type**: `c` (char), `b` (block), `a` (all)
- **Major/Minor**: Device numbers or `*` for wildcard
- **Permissions**: `r` (read), `w` (write), `m` (mknod)

**Common devices:**

```python
"c:1:3:rwm"    # /dev/null
"c:1:5:rwm"    # /dev/zero
"c:1:8:rwm"    # /dev/random
"c:1:9:rwm"    # /dev/urandom
"c:5:0:rwm"    # /dev/tty
"c:5:2:rwm"    # /dev/ptmx
"b:8:0:rwm"    # /dev/sda (first SCSI disk)
"b:259:0:rwm"  # /dev/nvme0n1 (first NVMe)
```

Use `lsblk -o NAME,MAJ:MIN` to find device numbers on your system.

### Environment Fields

| Field         | Type             | Default | Description                       |
| ------------- | ---------------- | ------- | --------------------------------- |
| `environment` | `dict[str, str]` | `{}`    | Environment variables for process |

**Example:**

```python
environment={
    "PATH": "/usr/local/bin:/usr/bin",
    "HOME": "/app",
    "DATABASE_URL": "postgres://localhost/db",
    "LOG_LEVEL": "info",
}
```

### Supervision Fields

| Field                    | Type  | Default        | Valid Values                                           | Description                             |
| ------------------------ | ----- | -------------- | ------------------------------------------------------ | --------------------------------------- |
| `restart_policy`         | `str` | `"on-failure"` | `"no"`, `"always"`, `"on-failure"`, `"unless-stopped"` | When to restart process                 |
| `restart_delay_seconds`  | `int` | `5`            | >= 0                                                   | Delay between stop and start on restart |
| `max_restarts`           | `int` | `5`            | >= 1                                                   | Max restarts within time window         |
| `restart_window_seconds` | `int` | `60`           | >= 1                                                   | Time window for counting restarts       |

**Restart policies:**

- `"no"` - Never restart
- `"always"` - Always restart (even on exit 0)
- `"on-failure"` - Restart only on non-zero exit code
- `"unless-stopped"` - Restart unless manually stopped

**Rate limiting:**

- If service restarts more than `max_restarts` times within `restart_window_seconds`, it enters `FAILED` state
- Prevents rapid restart loops (flip-flopping)

### Health Check Fields

| Field                           | Type                | Default | Description                           |
| ------------------------------- | ------------------- | ------- | ------------------------------------- |
| `health_check_command`          | `list[str] \| None` | `None`  | Command to run for health check       |
| `health_check_interval_seconds` | `int`               | `30`    | How often to run health check         |
| `health_check_timeout_seconds`  | `int`               | `5`     | Max time for health check to complete |
| `health_check_retries`          | `int`               | `3`     | Consecutive failures before restart   |

**Health check behavior:**

1. If `health_check_command` is `None`, service is always considered healthy
2. Health checks run in background thread every `interval_seconds`
3. If check returns non-zero exit code, failure counter increments
4. After `retries` consecutive failures, service automatically restarts
5. Any successful check resets failure counter to 0

**Example health checks:**

```python
# HTTP endpoint
health_check_command=["curl", "-f", "http://localhost:8000/health"]

# Process check
health_check_command=["pgrep", "nginx"]

# Custom script
health_check_command=["/usr/local/bin/check-app.sh"]

# TCP port check
health_check_command=["nc", "-z", "localhost", "8080"]
```

### Dependency Fields

| Field         | Type        | Default | Description                                         |
| ------------- | ----------- | ------- | --------------------------------------------------- |
| `depends_on`  | `list[str]` | `[]`    | Services this service depends on (must start first) |
| `required_by` | `list[str]` | `[]`    | Services that depend on this service                |

**Dependency behavior:**

- Services in `depends_on` are started first (topological order)
- When using `supervision.start(service, recursive=True)`, dependencies start automatically
- When using `supervision.stop(service, recursive=True)`, dependents stop first
- Circular dependencies raise `ValueError`

## Field Constraints and Validation

### CPU Constraints

```python
# v1 (cgroups v1)
MIN_SHARES = 2
MAX_SHARES = 262144
DEFAULT_SHARES = 1024

# v2 (cgroups v2)
MIN_WEIGHT = 1
MAX_WEIGHT = 10000
DEFAULT_WEIGHT = 100

# Quota/Period
MIN_QUOTA_US = 1000  # Microseconds
MIN_PERIOD_US = 1000
DEFAULT_PERIOD_US = 100000  # 100ms
```

### Memory Constraints

```python
MIN_MEMORY_BYTES = 4096  # 4KB (one page)
PAGE_SIZE = 4096         # For alignment
MIN_SWAPPINESS = 0
MAX_SWAPPINESS = 100
```

### I/O Constraints

```python
MIN_IO_WEIGHT = 100
MAX_IO_WEIGHT = 1000
DEFAULT_IO_WEIGHT = 500
```

### Validation Methods

Controllers provide validation methods:

```python
# CPU validation
cpu.set_shares_validated(2048)  # Enforces MIN_SHARES <= value <= MAX_SHARES

# Memory validation
memory.set_limit_validated(1024**3)  # Enforces >= 4096 bytes, warns if not page-aligned

# CPUSet validation
cpuset.validate_cpu_set({0, 1, 2, 3})  # Warns if CPU IDs >= system CPU count
cpuset.validate_mem_set({0})  # Validates NUMA node IDs
```

## TOML Section Mapping

How TOML sections map to ContainerSpec fields:

```toml
[container]          → name, description, command, args, working_dir, user, group
[resources]          → cpu_shares, cpu_quota_percent, memory_limit_mb, etc.
[isolation]          → chroot_dir, hostname, mount_proc, mount_sys
[devices]            → devices_deny_all, devices_allow
[environment]        → environment (dict)
[supervision]        → restart_policy, restart_delay_seconds, max_restarts, restart_window_seconds
[health]             → health_check_command, health_check_interval_seconds, etc.
[depends]            → depends_on (from "on" key), required_by (from "required_by" key)
```

## Python API Reference

Complete reference for all supervision classes and methods.

### ContainerSpec

**Constructor:**

```python
ContainerSpec(
    name: str,                              # Required - unique service name
    description: str = "",
    command: list[str] = [],
    args: list[str] = [],
    working_dir: str = "/",
    user: int = 65534,
    group: int = 65534,
    cpu_shares: int = 1024,
    cpu_quota_percent: int | None = None,
    memory_limit_mb: int = 512,
    memory_swap_mb: int = 0,
    disk_read_mb_s: int = 100,
    disk_write_mb_s: int = 50,
    io_weight: int = 500,
    pids_max: int = 100,
    chroot_dir: str | None = None,
    hostname: str | None = None,
    mount_proc: bool = True,
    mount_sys: bool = False,
    devices_deny_all: bool = True,
    devices_allow: list[str] = [...],       # Default: /dev/null, /dev/zero, etc.
    environment: dict[str, str] = {},
    restart_policy: str = "on-failure",
    restart_delay_seconds: int = 5,
    max_restarts: int = 5,
    restart_window_seconds: int = 60,
    health_check_command: list[str] | None = None,
    health_check_interval_seconds: int = 30,
    health_check_timeout_seconds: int = 5,
    health_check_retries: int = 3,
    depends_on: list[str] = [],
    required_by: list[str] = [],
)
```

**Class Methods:**

```python
@classmethod
ContainerSpec.from_toml(path: Path) -> ContainerSpec
    """Load spec from TOML file."""
    # Returns: ContainerSpec instance

spec.to_dict() -> dict
    """Export spec as dictionary."""
    # Returns: Dict with all fields organized by section
```

### SupervisedProcess

**Constructor:**

```python
SupervisedProcess(
    spec: ContainerSpec,
    cgroup: NodeControlGroup,
    event_bus: EventBus | None = None,
    on_state_change: Callable[[ProcessState, ProcessState], None] | None = None
)
```

**Methods:**

```python
service.start() -> bool
    """Start the supervised process.

    Returns:
        True if started successfully, False otherwise
    """

service.stop(timeout: int = 10) -> bool
    """Stop the process gracefully (SIGTERM), force kill after timeout.

    Args:
        timeout: Seconds to wait before SIGKILL

    Returns:
        True if stopped successfully
    """

service.restart() -> bool
    """Restart the process (stop, delay, start).

    Returns:
        True if restarted successfully, False if restart limit exceeded
    """

service.health_check() -> bool
    """Run health check command.

    Returns:
        True if healthy, False if check failed or process not running
    """

service.check_and_restart_if_needed() -> bool
    """Check if process died and restart based on policy.

    Returns:
        True if service was restarted, False otherwise
    """

service.get_stats() -> dict
    """Get current service statistics.

    Returns:
        Dict with keys:
            - name: str
            - state: str ("running", "stopped", "failed", etc.)
            - pid: int | None
            - restart_count: int
            - cpu_shares: int (if running)
            - memory_usage_mb: int (if running)
            - memory_limit_mb: int | None (if running)
    """
```

**Properties:**

```python
service.state -> ProcessState
    """Current process state (STOPPED, STARTING, RUNNING, etc.)."""

service.process -> subprocess.Popen | None
    """Running process handle, or None if not running."""

service.restart_count -> int
    """Total number of restarts."""

service.health_failures -> int
    """Current consecutive health check failures."""
```

### SupervisionTree

**Constructor:**

```python
SupervisionTree(tree: GroupedTree)
    """Create supervision tree from grouped cgroup tree."""
```

**Methods:**

```python
supervision.register(spec: ContainerSpec) -> SupervisedProcess
    """Register a service in the supervision tree.

    Creates cgroup, configures resources, and returns SupervisedProcess.

    Args:
        spec: Container specification

    Returns:
        SupervisedProcess instance ready to start

    Raises:
        RuntimeError: If cgroup creation fails
    """

supervision.start(
    service_name: str,
    recursive: bool = False,
    wait_for_health: bool = True
) -> bool
    """Start a service.

    Args:
        service_name: Service to start
        recursive: If True, start dependencies first
        wait_for_health: If True, wait for dependencies to be healthy

    Returns:
        True if started successfully, False otherwise
    """

supervision.start_all(wait_for_health: bool = True) -> dict[str, bool]
    """Start all services in topological dependency order.

    Args:
        wait_for_health: Wait for each service to be healthy before starting next

    Returns:
        Dict mapping service_name to success (True/False)
    """

supervision.stop(service_name: str, recursive: bool = False) -> bool
    """Stop a service.

    Args:
        service_name: Service to stop
        recursive: If True, stop dependent services first

    Returns:
        True if stopped successfully, False if service not found
    """

supervision.restart(service_name: str) -> bool
    """Restart a service.

    Args:
        service_name: Service to restart

    Returns:
        True if restarted successfully
    """

supervision.get_stats(service_name: str | None = None) -> dict
    """Get statistics for service(s).

    Args:
        service_name: If provided, return stats for single service.
                     If None, return stats for all services.

    Returns:
        If service_name: Dict with service stats
        If None: Dict mapping service_name to stats
        If service not found: Empty dict {}
    """

supervision.get_system_stats() -> dict
    """Get aggregate system statistics.

    Returns:
        Dict with keys:
            - total_services: int
            - running: int
            - stopped: int
            - failed: int
            - total_memory_usage_mb: int
    """

supervision.get_service_dependencies(service_name: str) -> dict
    """Get dependency information for a service.

    Args:
        service_name: Service to check

    Returns:
        Dict with keys:
            - name: str
            - depends_on: list[str]
            - required_by: list[str]
            - can_start: bool (True if all dependencies running)
        Empty dict {} if service not found
    """

supervision.get_start_order() -> list[str]
    """Get services in topological startup order (cached).

    Returns:
        List of service names in dependency order

    Raises:
        ValueError: If circular dependency detected
    """

supervision.get_stop_order() -> list[str]
    """Get services in reverse topological order for shutdown.

    Returns:
        List of service names in reverse dependency order
    """

supervision.get_dependency_tree() -> dict
    """Get complete dependency tree structure.

    Returns:
        Dict mapping service_name to:
            - depends_on: list[str]
            - required_by: list[str]
            - state: str
    """
```

**Properties:**

```python
supervision.services -> dict[str, SupervisedProcess]
    """All registered services."""

supervision.dependencies -> dict[str, set[str]]
    """Mapping of service_name to set of dependencies."""

supervision.reverse_deps -> dict[str, set[str]]
    """Mapping of service_name to set of dependents."""
```

### EventBus

**Constructor:**

```python
EventBus()
    """Create event bus for pub/sub event handling."""
```

**Methods:**

```python
bus.on(event_type: EventType, handler: Callable[[Event], None]) -> None
    """Register event handler (sync or async - auto-detected).

    Args:
        event_type: Type of event to listen for
        handler: Callback function (sync or async)

    Example:
        def my_handler(event):
            print(event.service_name)

        async def async_handler(event):
            await send_alert(event)

        bus.on(EventType.SERVICE_STARTED, my_handler)
        bus.on(EventType.SERVICE_FAILED, async_handler)
    """

bus.emit(event: Event) -> None
    """Emit event to all registered handlers.

    Args:
        event: Event to emit

    Note: Sync handlers run immediately, async handlers scheduled in event loop
    """
```

### Event

**Constructor:**

```python
Event(
    event_type: EventType,
    service_name: str,
    timestamp: float,
    # Process information (optional)
    pid: int | None = None,
    previous_pid: int | None = None,
    # Timing information (optional)
    start_time: float | None = None,
    previous_start_time: float | None = None,
    uptime_seconds: float | None = None,
    previous_runtime_seconds: float | None = None,
    # Host information (optional)
    hostname: str | None = None,
    cgroup_path: str | None = None,
    # Resource information (optional)
    cpu_shares: int | None = None,
    memory_usage_mb: float | None = None,
    memory_limit_mb: float | None = None,
    # Event context (optional)
    reason: str | None = None,
    exit_code: int | None = None,
    error: str | None = None,
    additional_context: dict[str, Any] = {},
)
```

**Methods:**

```python
event.to_dict() -> dict
    """Export event as dictionary with all fields.

    Returns:
        Dict with sections: event_type, service_name, timestamp,
        process, timing, host, resources, context
    """
```

### SystemManager

**Constructor:**

```python
SystemManager(specs_dir: Path = Path("/etc/cgroupspy/services"))
    """Create system manager.

    Args:
        specs_dir: Directory containing .toml service specs
    """
```

**Methods:**

```python
manager.load_service(spec_path: Path) -> str
    """Load single service from TOML file.

    Args:
        spec_path: Path to .toml file

    Returns:
        Service name that was loaded
    """

manager.load_all_services() -> None
    """Load all .toml files from specs_dir."""

manager.start_service(service_name: str) -> bool
    """Start a service by name.

    Args:
        service_name: Name of service to start

    Returns:
        True if started successfully
    """

manager.stop_service(service_name: str) -> bool
    """Stop a service by name.

    Args:
        service_name: Name of service to stop

    Returns:
        True if stopped successfully
    """

manager.status() -> dict
    """Get status of all services.

    Returns:
        Dict mapping service_name to service stats
    """

manager.run() -> None
    """Run main supervision loop (blocks forever).

    Continuously monitors services, handles restarts and health checks.
    """
```

### Node

**Constructor:**

```python
Node(
    name: str | Path,
    parent: Node | None = None,
    cgroup_version: int | None = None,  # Auto-detected if None
)
```

**Methods:**

```python
node.create_cgroup(name: str) -> Node
    """Create child cgroup.

    Args:
        name: Name of new cgroup (must not contain '/' or '..')

    Returns:
        New Node instance for the child cgroup

    Raises:
        RuntimeError: If cgroup already exists
        ValueError: If name contains path traversal
    """

node.delete_cgroup(name: str) -> None
    """Delete child cgroup.

    Args:
        name: Name of cgroup to delete
    """

node.delete_empty_children() -> None
    """Recursively delete all empty child cgroups."""

node.add_process(pid: int) -> None
    """Add process to cgroup.

    Args:
        pid: Process ID to add

    Raises:
        ValueError: If pid <= 0
    """

node.add_current_process() -> None
    """Add current process to this cgroup."""

node.add_thread(tid: int) -> None
    """Add thread to cgroup.

    Args:
        tid: Thread ID to add

    Raises:
        ValueError: If tid <= 0
    """

node.get_processes() -> list[int]:
    """Get all process IDs in this cgroup.

    Returns:
        List of PIDs
    """

node.get_threads() -> list[int]:
    """Get all thread IDs in this cgroup.

    Returns:
        List of TIDs
    """

node.spawn_in_cgroup(
    command: list[str],
    cwd: str | None = None,
    env: dict[str, str] | None = None,
) -> subprocess.Popen:
    """Spawn process with cgroup limits applied before exec.

    Args:
        command: Command and arguments
        cwd: Working directory
        env: Environment variables

    Returns:
        Popen instance for spawned process

    Note: Process starts with limits already active (no race condition)
    """

node.spawn_isolated(
    command: list[str],
    chroot_dir: Path,
    working_dir: str = "/",
    uid: int = 65534,
    gid: int = 65534,
    hostname: str | None = None,
    env: dict[str, str] | None = None,
) -> subprocess.Popen:
    """Spawn process with complete isolation (chroot + cgroup).

    Args:
        command: Command and arguments
        chroot_dir: Root directory for filesystem isolation
        working_dir: Working directory inside chroot
        uid: User ID to run as
        gid: Group ID to run as
        hostname: Container hostname (UTS namespace)
        env: Environment variables

    Returns:
        Popen instance for spawned process

    Requires:
        - Root privileges or CAP_SYS_ADMIN
        - chroot_dir must contain complete rootfs
    """

node.execute_in_cgroup(func: Callable, *args, **kwargs) -> Any:
    """Execute function with current process in cgroup.

    Args:
        func: Function to execute
        *args: Positional arguments for func
        **kwargs: Keyword arguments for func

    Returns:
        Return value from func

    Note: Attempts to restore original cgroup after execution
    """
```

**Context Managers:**

```python
with node.limit_process(pid: int) as node:
    """Context manager to limit a specific process.

    Args:
        pid: Process ID to limit

    Yields:
        The node (for convenience)
    """

with node.limit_current_process() as node:
    """Context manager to limit current process.

    Yields:
        The node (for convenience)

    Note: Attempts to restore original cgroup on exit
    """
```

**Properties:**

```python
node.name -> str
    """Cgroup name (e.g., 'myapp')."""

node.parent -> Node | None
    """Parent node in hierarchy, or None for root."""

node.children -> list[Node]
    """List of child nodes."""

node.full_path -> Path
    """Absolute filesystem path (cached).
    Example: Path('/sys/fs/cgroup/cpu/myapp')
    """

node.path -> Path
    """Relative cgroup path (cached).
    Example: Path('/cpu/myapp')
    """

node.cgroup_version -> int
    """Cgroup version: 1 or 2."""

node.controller_type -> str | None
    """Controller type ('cpu', 'memory', etc.) or None."""

node.controller -> Controller | None
    """Controller instance for this node, or None."""

node.node_type -> str
    """Node type: 'root', 'controller_root', 'slice', 'scope', or 'cgroup'."""
```

### NodeControlGroup

Extends Node with controller aggregation.

**Constructor:**

```python
NodeControlGroup(
    name: str,
    parent: NodeControlGroup | None = None
)
```

**Methods:**

```python
group.add_node(node: Node) -> None
    """Add a Node to this group (registers its controller).

    Args:
        node: Node with controller to add

    Raises:
        RuntimeError: If controller already assigned
    """

group.add_process(pid: int) -> None
    """Add process to all controllers in group."""

group.add_current_process() -> None
    """Add current process to all controllers."""

group.get_processes() -> set[int]:
    """Get all PIDs from all controllers (deduplicated)."""
```

**Properties:**

```python
group.controllers -> dict[str, Controller]
    """Mapping of controller_type to Controller instance."""

group.nodes -> list[Node]
    """All nodes that have been added to this group."""

group.cpu -> CpuController | None
    """CPU controller if available."""

group.memory -> MemoryController | None
    """Memory controller if available."""

group.cpuset -> CpuSetController | None
    """CPUSet controller if available."""

group.blkio -> BlkIOController | None
    """BlkIO controller if available."""

group.devices -> DevicesController | None
    """Devices controller if available (v1 only)."""

group.tasks -> set[int]
    """All task IDs across all controllers."""

group.group_tasks -> set[int]
    """All task IDs including children."""
```

### Tree Classes

**Tree:**

```python
Tree(
    root_path: str | Path = "/sys/fs/cgroup",
    groups: list[str] | None = None,        # Limit to specific controllers
    sub_groups: list[str] | None = None,    # Limit to specific subgroups
    cgroup_version: int | None = None,      # Auto-detect if None
)

tree.get_node_by_path(path: str | Path) -> Node | None
    """Get node by path in O(1) time.

    Args:
        path: Relative path like '/memory/mygroup' or Path object

    Returns:
        Node if found, None otherwise
    """

tree.walk() -> Iterator[Node]:
    """Walk all nodes (pre-order depth-first)."""

tree.walk_up() -> Iterator[Node]:
    """Walk all nodes (post-order depth-first)."""

tree.invalidate_index() -> None:
    """Rebuild path index after tree modifications."""
```

**GroupedTree:**

```python
GroupedTree(
    root_path: str | Path = "/sys/fs/cgroup",
    groups: list[str] | None = None,
    sub_groups: list[str] | None = None,
    cgroup_version: int | None = None,
)

grouped_tree.get_node_by_path(path: str | Path) -> NodeControlGroup | None
    """Get node by path, returns NodeControlGroup with all controllers.

    Args:
        path: Relative path like '/myapp'

    Returns:
        NodeControlGroup with cpu, memory, etc. or None
    """

grouped_tree.node_tree -> NodeControlGroup
    """Root of the grouped node tree."""
```

**VMTree:**

```python
VMTree(
    root_path: str | Path = "/sys/fs/cgroup",
    groups: list[str] | None = None,
    cgroup_version: int | None = None,
)

vm_tree.get_vm_node(vm_name: str) -> NodeVM | None
    """Get VM node by name or UUID.

    Args:
        vm_name: VM name or UUID (with or without .libvirt-qemu suffix)

    Returns:
        NodeVM instance or None
    """

vm_tree.node_tree -> NodeControlGroup
    """Root of VM node tree."""
```

### Controller Methods

**All controllers support:**

```python
controller.get_property(filename: str | Path) -> str
    """Read cgroup file.

    Returns:
        File contents as string, or "-1" if file doesn't exist
    """

controller.set_property(filename: str | Path, value: str) -> int
    """Write cgroup file.

    Returns:
        Number of bytes written
    """

controller.get_content(key: str) -> Any
    """Get parsed content for interface property.

    Args:
        key: Interface name (e.g., 'shares', 'limit_in_bytes')

    Returns:
        Parsed value (type depends on interface)
        None if interface doesn't exist or is writeonly
    """

controller.get_interface(key: str) -> BaseFileInterface | None
    """Get interface descriptor by name.

    Returns:
        Interface descriptor or None
    """

controller.list_interfaces() -> list[str]
    """List all available interface names."""
```

**CpuController specific:**

```python
cpu.set_shares_validated(shares: int) -> None
    """Set CPU shares with validation.

    Args:
        shares: CPU shares (v1: 2-262144, v2: auto-converted)

    Raises:
        ValueError: If shares out of range
    """

cpu.effective_shares -> int
    """CPU shares (v1) or weight (v2), normalized to v1 scale."""
```

**MemoryController specific:**

```python
memory.set_limit_validated(limit_bytes: int) -> None
    """Set memory limit with validation.

    Args:
        limit_bytes: Memory limit in bytes

    Raises:
        ValueError: If limit < 4096 bytes

    Warns:
        If not page-aligned (not multiple of 4096)
    """

memory.effective_limit -> int | None
    """Memory limit (v1: limit_in_bytes, v2: max)."""

memory.effective_usage -> int
    """Current memory usage (v1: usage_in_bytes, v2: current)."""

memory.validate_swappiness(value: int) -> None
    """Validate swappiness value.

    Args:
        value: Swappiness (0-100)

    Raises:
        ValueError: If not in range 0-100
    """
```

**CpuSetController specific:**

```python
cpuset.validate_cpu_set(cpu_set: set[int]) -> None
    """Validate CPU set.

    Args:
        cpu_set: Set of CPU IDs

    Raises:
        ValueError: If any CPU ID is negative

    Warns:
        If CPU IDs >= system CPU count
    """

cpuset.validate_mem_set(mem_set: set[int]) -> None
    """Validate memory node set.

    Args:
        mem_set: Set of NUMA node IDs

    Raises:
        ValueError: If any node ID is negative
    """
```

## See Also

- [README.md](README.md) - Quick start and feature overview
- [ARCHITECTURE.md](ARCHITECTURE.md) - Technical architecture details
- [cgroupspy/examples/event_callbacks.py](cgroupspy/examples/event_callbacks.py) - Complete event system example
