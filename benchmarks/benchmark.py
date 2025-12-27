"""
Performance benchmarks for cgroupspy.

Run with: uv run python benchmarks/benchmark.py

Measures the impact of performance optimizations:
- @cached_property for path calculations
- O(1) path indexing
- __slots__ memory efficiency
"""

import sys
import tempfile
import time
from pathlib import Path


def create_mock_cgroup():
    """Create minimal mock cgroup for benchmarking."""
    tmpdir = tempfile.mkdtemp()
    root = Path(tmpdir)

    # Create simple v1 structure
    for controller in ["memory", "cpu"]:
        ctrl_dir = root / controller
        ctrl_dir.mkdir()
        (ctrl_dir / "tasks").write_text("1234\n")
        (ctrl_dir / "cgroup.procs").write_text("1234\n")

        if controller == "memory":
            (ctrl_dir / "memory.limit_in_bytes").write_text("1073741824\n")
        elif controller == "cpu":
            (ctrl_dir / "cpu.shares").write_text("1024\n")

        # Create subgroups
        for i in range(5):
            subdir = ctrl_dir / f"group{i}"
            subdir.mkdir()
            (subdir / "tasks").write_text("")

    return root


def benchmark_path_access(iterations: int = 10000) -> float:
    """Benchmark cached property access for Node.full_path."""
    from cgroupspy import Tree

    root = create_mock_cgroup()
    tree = Tree(root_path=root)

    if not tree.root.children:
        return 0.0

    node = tree.root.children[0]

    # Prime cache
    _ = node.full_path

    start = time.perf_counter()
    for _ in range(iterations):
        _ = node.full_path  # Cached after first access
    end = time.perf_counter()

    return end - start


def benchmark_node_lookup(iterations: int = 1000) -> float:
    """Benchmark O(1) path index lookup."""
    from cgroupspy import Tree

    root = create_mock_cgroup()
    tree = Tree(root_path=root)

    paths = [node.path for node in tree.walk()][:10]

    if not paths:
        return 0.0

    start = time.perf_counter()
    for _ in range(iterations):
        for path in paths:
            tree.get_node_by_path(path)
    end = time.perf_counter()

    return end - start


def benchmark_tree_construction() -> float:
    """Benchmark tree construction time."""
    from cgroupspy import Tree

    root = create_mock_cgroup()

    start = time.perf_counter()
    tree = Tree(root_path=root)
    end = time.perf_counter()

    return end - start


def benchmark_memory_usage() -> dict[str, int]:
    """Measure memory usage with __slots__."""
    from cgroupspy import Tree

    root = create_mock_cgroup()
    tree = Tree(root_path=root)

    nodes = list(tree.walk())

    if not nodes:
        return {"num_nodes": 0, "bytes_per_node": 0}

    total_size = sum(sys.getsizeof(node) for node in nodes)
    avg_size = total_size / len(nodes)

    return {
        "num_nodes": len(nodes),
        "total_bytes": total_size,
        "bytes_per_node": int(avg_size),
    }


def benchmark_walk_performance(iterations: int = 100) -> float:
    """Benchmark tree walking performance."""
    from cgroupspy import Tree

    root = create_mock_cgroup()
    tree = Tree(root_path=root)

    start = time.perf_counter()
    for _ in range(iterations):
        list(tree.walk())
    end = time.perf_counter()

    return end - start


def main():
    """Run all benchmarks and display results."""
    print("=" * 60)
    print("cgroupspy Performance Benchmarks (v0.3.0)")
    print("=" * 60)
    print()

    # Path access benchmark
    print("1. Cached Path Access (10,000 iterations)")
    path_time = benchmark_path_access(10000)
    print(f"   Time: {path_time:.6f}s")
    print(f"   Per access: {(path_time / 10000) * 1_000_000:.2f}μs")
    print()

    # Node lookup benchmark
    print("2. O(1) Node Lookup (1,000 iterations, 10 paths)")
    lookup_time = benchmark_node_lookup(1000)
    print(f"   Time: {lookup_time:.6f}s")
    print(f"   Per lookup: {(lookup_time / 10000) * 1_000_000:.2f}μs")
    print(f"   Lookups/sec: {10000 / lookup_time:,.0f}")
    print()

    # Tree construction benchmark
    print("3. Tree Construction")
    construct_time = benchmark_tree_construction()
    print(f"   Time: {construct_time:.6f}s")
    print()

    # Memory usage benchmark
    print("4. Memory Usage (__slots__ optimization)")
    mem_stats = benchmark_memory_usage()
    print(f"   Nodes: {mem_stats['num_nodes']}")
    print(f"   Total memory: {mem_stats['total_bytes']:,} bytes")
    print(f"   Bytes per node: {mem_stats['bytes_per_node']}")
    print(f"   Target: <200 bytes per node")
    print()

    # Tree walking benchmark
    print("5. Tree Walking (100 iterations)")
    walk_time = benchmark_walk_performance(100)
    print(f"   Time: {walk_time:.6f}s")
    print(f"   Per walk: {(walk_time / 100) * 1000:.2f}ms")
    print()

    print("=" * 60)
    print("Summary:")
    print(f"  ✓ Path caching: {(path_time / 10000) * 1_000_000:.2f}μs per access")
    print(f"  ✓ O(1) lookups: {10000 / lookup_time:,.0f} lookups/sec")
    print(f"  ✓ Memory: {mem_stats['bytes_per_node']} bytes/node")
    print("=" * 60)


if __name__ == "__main__":
    main()
