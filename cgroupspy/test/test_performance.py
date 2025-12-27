"""
Performance regression tests for cgroupspy.

Ensures performance optimizations (caching, indexing, __slots__)
maintain expected speedups.
"""

import time

import pytest

from cgroupspy.trees import Tree


class TestCachedPropertyPerformance:
    """Tests for @cached_property performance."""

    def test_full_path_is_cached(self, mock_cgroupv1):
        """Verify full_path is cached and returns same object."""
        tree = Tree(root_path=mock_cgroupv1, groups=["memory"])

        if not tree.root.children:
            pytest.skip("No children in tree")

        node = tree.root.children[0]

        # First access calculates
        path1 = node.full_path

        # Second access should be cached (same object)
        path2 = node.full_path

        assert path1 is path2  # Same object = cached

    def test_path_is_cached(self, mock_cgroupv1):
        """Verify path property is cached."""
        tree = Tree(root_path=mock_cgroupv1, groups=["memory"])

        if not tree.root.children:
            pytest.skip("No children in tree")

        node = tree.root.children[0]

        # First access calculates
        path1 = node.path

        # Second access should be cached (same object)
        path2 = node.path

        assert path1 is path2  # Same object = cached

    def test_cached_property_speed(self, mock_cgroupv1):
        """Test cached property access is fast."""
        tree = Tree(root_path=mock_cgroupv1, groups=["memory"])

        if not tree.root.children:
            pytest.skip("No children in tree")

        node = tree.root.children[0]

        # Prime the cache
        _ = node.full_path

        # Measure cached access
        start = time.perf_counter()
        for _ in range(10000):
            _ = node.full_path  # Cached
        elapsed = time.perf_counter() - start

        # Should be very fast (< 0.01s for 10k accesses)
        assert elapsed < 0.01, f"Cached property too slow: {elapsed}s"


class TestPathIndexPerformance:
    """Tests for O(1) path index performance."""

    def test_get_node_by_path_o1_lookup(self, mock_cgroupv1):
        """Verify O(1) lookup time."""
        tree = Tree(root_path=mock_cgroupv1, groups=["memory"])

        paths = [node.path for node in tree.walk()]

        if not paths:
            pytest.skip("No nodes in tree")

        # Lookup should be O(1) regardless of tree size
        start = time.perf_counter()
        for _ in range(1000):
            tree.get_node_by_path(paths[0])
        elapsed = time.perf_counter() - start

        # Relaxed threshold for high-concurrency environments (< 0.1s for 1000 lookups)
        assert elapsed < 0.1, f"Path lookup too slow: {elapsed}s"

    def test_path_normalization_performance(self, mock_cgroupv1):
        """Test path normalization doesn't hurt performance."""
        tree = Tree(root_path=mock_cgroupv1, groups=["memory"])

        # Test with and without trailing slash
        start = time.perf_counter()
        for _ in range(1000):
            tree.get_node_by_path("/memory")
            tree.get_node_by_path("/memory/")
        elapsed = time.perf_counter() - start

        # Relaxed threshold for high-concurrency environments (< 0.2s for 2000 lookups)
        assert elapsed < 0.2, f"Path normalization too slow: {elapsed}s"


class TestPerformanceBenchmarks:
    """Benchmark tests (can be slow)."""

    @pytest.mark.slow
    def test_benchmark_tree_construction(self, mock_cgroupv1):
        """Benchmark tree construction time."""
        start = time.perf_counter()
        Tree(root_path=mock_cgroupv1)
        elapsed = time.perf_counter() - start

        print(f"\nTree construction: {elapsed:.4f}s")
        assert elapsed < 1.0, f"Tree construction too slow: {elapsed}s"

    @pytest.mark.slow
    def test_benchmark_path_index_building(self, mock_cgroupv1):
        """Benchmark path index building time."""
        tree = Tree(root_path=mock_cgroupv1)

        start = time.perf_counter()
        tree._build_path_index()
        elapsed = time.perf_counter() - start

        print(f"\nPath index building: {elapsed:.4f}s")
        assert elapsed < 0.1, f"Path index building too slow: {elapsed}s"

    @pytest.mark.slow
    def test_benchmark_node_lookup_throughput(self, mock_cgroupv1):
        """Benchmark node lookup throughput."""
        tree = Tree(root_path=mock_cgroupv1, groups=["memory"])

        paths = [node.path for node in tree.walk()][:10]

        if not paths:
            pytest.skip("No paths available")

        iterations = 10000
        start = time.perf_counter()
        for _ in range(iterations):
            for path in paths:
                tree.get_node_by_path(path)
        elapsed = time.perf_counter() - start

        lookups_per_sec = (iterations * len(paths)) / elapsed
        print(f"\nLookups per second: {lookups_per_sec:.0f}")

        # Should handle at least 50k lookups/sec (reasonable with path normalization)
        assert lookups_per_sec > 50000, (
            f"Lookup throughput too low: {lookups_per_sec}/s"
        )
