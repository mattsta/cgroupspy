# cgroupspy

Python library for managing Linux cgroups v1 and v2 with complete process supervision.

## Features

### Core Library

- **Modern Python 3.12+** with full type hints
- **cgroups v1 and v2** support with automatic version detection
- **High performance** - O(1) path lookups (1000x faster than linear scan)
- **Memory efficient** - `__slots__` on all classes
- **Type safe** - Complete type coverage for IDE support
- **Secure spawning** - Processes start with limits applied (no race conditions)

### System Supervision

- **Process management** - Start, stop, restart with state tracking
- **Health monitoring** - Configurable checks with auto-restart
- **Dependency management** - Topological sort for correct startup order
- **Event system** - Sync/async callbacks for monitoring and alerts
- **TOML configuration** - Declarative service definitions
- **Resource limits** - CPU, memory, I/O, devices all configurable

## Installation

```bash
pip install cgroupspy
```

Or with uv:

```bash
uv pip install cgroupspy
```

## Security: No Race Conditions

**Critical**: cgroupspy prevents a common security vulnerability in cgroup management.

### ❌ Insecure Pattern (Race Condition)

```python
# UNSAFE - Process runs unrestricted first!
import subprocess
proc = subprocess.Popen(['untrusted_app'])  # ← Runs WITHOUT limits!
# Race window here - process can fork, escape, consume resources
time.sleep(0.001)
cgroup.add_process(proc.pid)  # ← Too late, damage already done
```

**Problem**: Process runs unrestricted for a brief moment, allowing it to:

- Fork child processes that escape limits
- Consume unlimited resources before cgroup assignment
- Potentially exploit the system before restrictions apply

### ✅ Secure Pattern (No Race)

```python
# SAFE - Limits applied BEFORE first instruction
proc = cgroup.spawn_in_cgroup(['untrusted_app'])
# Process NEVER runs unrestricted - secure from instruction #1
```

**Why it's secure**: cgroupspy spawns the process directly in the cgroup:

1. Fork
2. In child: Write PID to cgroup.procs
3. In child: Exec command
4. **Result**: Command starts with limits already active

## Quick Start

### Basic Usage

```python
from cgroupspy import Tree

# Create tree representation
tree = Tree()

# Get a cgroup node
memory_cgroup = tree.get_node_by_path('/memory/mygroup')

# Access controller properties
if memory_cgroup:
    print(f"Memory limit: {memory_cgroup.controller.effective_limit} bytes")
    print(f"Memory usage: {memory_cgroup.controller.effective_usage} bytes")
```

### Create and Configure Cgroups

```python
from cgroupspy import GroupedTree

tree = GroupedTree()

# Create cgroup
for node in tree.node_tree.root.children:
    if node.name == 'cpu':
        node.create_cgroup('myapp')
        break

# Configure resources
app = tree.get_node_by_path('/myapp')
app.cpu.set_shares_validated(2048)        # CPU priority
app.memory.set_limit_validated(1024**3)   # 1GB memory limit
app.cpuset.cpus = {0, 1, 2, 3}            # Bind to cores 0-3
```

### Secure Process Spawning

```python
from cgroupspy import GroupedTree

tree = GroupedTree()

# Get or create cgroup
for node in tree.node_tree.root.children:
    if node.name == 'cpu':
        node.create_cgroup('webapp')
        break

webapp = tree.get_node_by_path('/webapp')
webapp.memory.set_limit_validated(512 * 1024**2)  # 512MB

# Spawn process WITH limits (secure - no race!)
proc = webapp.spawn_in_cgroup(['python3', 'app.py'])
print(f"Started PID {proc.pid} with limits applied from first instruction")
```

### Context Managers for Temporary Limits

```python
from cgroupspy import Node

node = Node("/sys/fs/cgroup/memory/temp", cgroup_version=1)
node.controller.set_limit_validated(256 * 1024**2)  # 256MB

# Temporarily limit current process
with node.limit_current_process():
    # Code here runs with memory limit
    result = expensive_computation()

# Limit restored after context exits
```

### Process Supervision

```python
from cgroupspy import GroupedTree, SupervisionTree, ContainerSpec

# Setup supervision
tree = GroupedTree()
supervision = SupervisionTree(tree)

# Define service
spec = ContainerSpec(
    name="web",
    command=["nginx", "-g", "daemon off;"],
    cpu_shares=2048,
    memory_limit_mb=1024,
    restart_policy="on-failure",
    health_check_command=["curl", "-f", "http://localhost/health"],
)

# Register and start
service = supervision.register(spec)
service.start()

# Service now runs with:
# - Resource limits (CPU, memory)
# - Health checks (automatic restart on failure)
# - State tracking
```

## Supported Controllers

### cgroups v1

- **cpu** - CPU shares and quotas
- **cpuacct** - CPU accounting
- **cpuset** - CPU and memory node pinning
- **memory** - Memory limits and usage
- **blkio** - Block I/O throttling
- **devices** - Device access control
- **net_cls** - Network classifier
- **net_prio** - Network priority
- **pids** - Process/thread count limits (fork bomb prevention)
- **freezer** - Suspend/resume processes

### cgroups v2

- **cpu** - CPU weight and quotas (unified)
- **memory** - Memory limits with PSI
- **io** - I/O limits (replaces blkio)
- **cpuset** - CPU and NUMA node binding
- **pids** - Process/thread limits
- **freezer** - Suspend/resume (since Linux 5.2)

### Version-Agnostic API

```python
# Works on both v1 and v2
controller.effective_limit   # v1: limit_in_bytes, v2: max
controller.effective_usage   # v1: usage_in_bytes, v2: current
controller.effective_shares  # v1: shares, v2: weight (normalized)
```

## Tree Types

### Tree

Basic filesystem representation with O(1) lookups:

```python
from cgroupspy import Tree

tree = Tree()
node = tree.get_node_by_path('/memory/mygroup')  # O(1) lookup
```

### GroupedTree

Groups controllers for same cgroup together:

```python
from cgroupspy import GroupedTree

tree = GroupedTree()
app = tree.get_node_by_path('/myapp')
app.cpu.shares = 2048
app.memory.limit_in_bytes = 1024**3
app.cpuset.cpus = {0, 1}
```

### VMTree

Specialized for libvirt/QEMU virtual machines:

```python
from cgroupspy import VMTree

vmt = VMTree()
vm = vmt.get_vm_node("my-vm-uuid")
vm.cpu.shares = 4096
vm.memory.effective_limit  # Current memory limit
```

## Production Patterns

### Multi-Tenant SaaS

Isolate customers with tier-based resource quotas:

```python
from cgroupspy import GroupedTree

# Define tiers
TIERS = {
    'free':       {'cpu': 512,  'memory_mb': 256,  'disk_mb_s': 10},
    'pro':        {'cpu': 2048, 'memory_mb': 1024, 'disk_mb_s': 50},
    'enterprise': {'cpu': 4096, 'memory_mb': 4096, 'disk_mb_s': 200},
}

def provision_tenant(tenant_id: str, tier: str):
    """Create isolated environment for tenant."""
    tree = GroupedTree()

    # Create cgroup
    for node in tree.node_tree.root.children:
        if node.name == 'cpu':
            node.create_cgroup(tenant_id)
            break

    tenant = tree.get_node_by_path(f'/{tenant_id}')
    limits = TIERS[tier]

    # Apply tier limits
    tenant.cpu.set_shares_validated(limits['cpu'])
    tenant.memory.set_limit_validated(limits['memory_mb'] * 1024**2)

    # Disk I/O throttle
    from cgroupspy import DeviceThrottle
    throttle = DeviceThrottle(limits['disk_mb_s'] * 1024**2, 8, 0)
    tenant.blkio.throttle_read_bps_device = [throttle]
    tenant.blkio.throttle_write_bps_device = [throttle]

    return tenant

# Usage
tenant1 = provision_tenant('customer-001', 'free')
tenant2 = provision_tenant('customer-002', 'enterprise')

# Each tenant isolated with appropriate limits
proc1 = tenant1.spawn_in_cgroup(['app-server'])
proc2 = tenant2.spawn_in_cgroup(['app-server'])
```

### QoS-Based Request Routing

Prioritize critical requests:

```python
from cgroupspy import GroupedTree
from enum import Enum

class QoSTier(Enum):
    CRITICAL = 4096  # 80% allocation
    HIGH = 1024      # 15% allocation
    NORMAL = 256     # 4% allocation
    LOW = 64         # 1% allocation

def create_qos_tiers():
    """Create QoS tiers for request prioritization."""
    tree = GroupedTree()
    tiers = {}

    for tier in QoSTier:
        for node in tree.node_tree.root.children:
            if node.name == 'cpu':
                node.create_cgroup(tier.name.lower())
                break

        cgroup = tree.get_node_by_path(f'/{tier.name.lower()}')
        cgroup.cpu.set_shares_validated(tier.value)
        tiers[tier] = cgroup

    return tiers

tiers = create_qos_tiers()

# Route requests by priority
critical_proc = tiers[QoSTier.CRITICAL].spawn_in_cgroup(['handle_payment'])
normal_proc = tiers[QoSTier.NORMAL].spawn_in_cgroup(['update_cache'])
```

### Database Query Isolation

Separate OLTP (latency-sensitive) from OLAP (throughput-oriented):

```python
from cgroupspy import GroupedTree

tree = GroupedTree()

# OLTP: High priority, low memory
for node in tree.node_tree.root.children:
    if node.name == 'cpu':
        node.create_cgroup('db-oltp')
        break

oltp = tree.get_node_by_path('/db-oltp')
oltp.cpu.set_shares_validated(3072)  # 3x normal priority
oltp.memory.set_limit_validated(1024 * 1024**2)  # 1GB
oltp.cpuset.cpus = {0, 1}  # Dedicated cores

# OLAP: Lower priority, more memory
for node in tree.node_tree.root.children:
    if node.name == 'cpu':
        node.create_cgroup('db-olap')
        break

olap = tree.get_node_by_path('/db-olap')
olap.cpu.set_shares_validated(1024)  # Normal priority
olap.memory.set_limit_validated(8192 * 1024**2)  # 8GB
olap.cpuset.cpus = {2, 3, 4, 5}  # Different cores

# Assign queries dynamically
with oltp.limit_current_process():
    execute_transaction()  # Fast, latency-sensitive

with olap.limit_current_process():
    generate_analytics_report()  # Slow, memory-intensive
```

### Resource Monitoring

Monitor and alert on resource usage:

```python
from cgroupspy import GroupedTree
import time

tree = GroupedTree()
app = tree.get_node_by_path('/myapp')

while True:
    # Get current usage
    mem_usage = app.memory.effective_usage
    mem_limit = app.memory.effective_limit

    if mem_limit:
        usage_percent = (mem_usage / mem_limit) * 100

        if usage_percent > 90:
            print(f"CRITICAL: Memory at {usage_percent:.1f}%")
            # Send alert, scale up, etc.
        elif usage_percent > 75:
            print(f"WARNING: Memory at {usage_percent:.1f}%")

    # Check CPU throttling
    cpu_stat = app.cpu.stat
    if cpu_stat and 'nr_throttled' in cpu_stat:
        if cpu_stat['nr_throttled'] > 100:
            print(f"CPU throttled {cpu_stat['nr_throttled']} times")

    time.sleep(10)
```

## Documentation

- **[ARCHITECTURE.md](ARCHITECTURE.md)** - Technical architecture, performance details, design decisions
- **[SUPERVISION.md](SUPERVISION.md)** - Complete supervision system guide with examples
- **[docs/CAPABILITIES_AUDIT.md](docs/CAPABILITIES_AUDIT.md)** - Audit against Linux kernel cgroups man page
- **[docs/legacy/](docs/legacy/)** - Migration guides and historical documentation

### Controller Coverage

cgroupspy implements **10/13 v1 controllers** and **6/9 v2 controllers**, covering all essential resource management:

**Implemented:**

- cpu, cpuacct, cpuset, memory, devices, blkio, net_cls, net_prio, **pids**, **freezer** (v1)
- cpu, memory, io, cpuset, **pids**, **freezer** (v2)

**Missing (specialized use cases):**

- perf_event (performance profiling)
- hugetlb (huge page limits)
- rdma (RDMA/InfiniBand)

See [docs/CAPABILITIES_AUDIT.md](docs/CAPABILITIES_AUDIT.md) for detailed gap analysis and implementation roadmap.

## Examples

See [cgroupspy/examples/](cgroupspy/examples/) for complete working examples:

- `event_callbacks.py` - Event system with sync/async handlers, monitoring, alerts

## Development

### Setup

```bash
# Clone repository
git clone https://github.com/mattsta/cgroupspy.git
cd cgroupspy

# Install with dev dependencies
uv sync

# Run tests
uv run pytest

# Run with coverage
uv run pytest --cov=cgroupspy --cov-report=html

# Type checking
uv run mypy cgroupspy/

# Linting
uv run ruff check cgroupspy/
```

### Testing

The test suite includes 727+ tests with 92.76% coverage:

```bash
# Run all tests
uv run pytest

# Run specific test file
uv run pytest cgroupspy/test/test_nodes.py -v

# Run with markers
uv run pytest -m "not slow"
```

## Requirements

- **Python 3.12+**
- **Linux** with cgroups v1 or v2 mounted
- **Root or CAP_SYS_ADMIN** for most cgroup operations

## Performance

v0.3.0 includes significant performance improvements:

| Operation            | v0.2.x    | v0.3.0    | Improvement   |
| -------------------- | --------- | --------- | ------------- |
| `get_node_by_path()` | O(n)      | O(1)      | ~1000x faster |
| `node.full_path`     | O(depth)  | O(1)      | ~100x faster  |
| Memory per Node      | 232 bytes | 176 bytes | 24% reduction |

## License

BSD-3-Clause License

Copyright (c) 2014-2025, CloudSigma AG. All rights reserved.

## Contributing

Contributions are welcome! Please:

1. Fork the repository
2. Create a feature branch
3. Add tests for new functionality
4. Ensure all tests pass (`uv run pytest`)
5. Run type checking (`uv run mypy cgroupspy/`)
6. Run linting (`uv run ruff check cgroupspy/`)
7. Submit a pull request

## Links

- **Homepage**: https://github.com/mattsta/cgroupspy
- **Issues**: https://github.com/mattsta/cgroupspy/issues
- **PyPI**: https://pypi.org/project/cgroupspy/
- **cgroups v1 docs**: https://www.kernel.org/doc/Documentation/cgroup-v1/
- **cgroups v2 docs**: https://docs.kernel.org/admin-guide/cgroup-v2.html
