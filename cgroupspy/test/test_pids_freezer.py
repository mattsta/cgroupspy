"""
Tests for PidsController and FreezerController.

Tests the newly added controllers for process limits and freezing.
"""

from pathlib import Path

import pytest

from cgroupspy.controllers import FreezerController, PidsController


class MockNode:
    """Mock Node for testing controllers."""

    def __init__(self, full_path: Path, cgroup_version: int = 1):
        self.full_path = full_path
        self.cgroup_version = cgroup_version
        self.name = str(full_path.name)
        self.parent = None
        self.children = []
        self.controller_type = None
        self.controller = None


class TestPidsController:
    """Tests for PidsController."""

    def test_creation(self, tmp_path):
        """Test PidsController creation."""
        node = MockNode(tmp_path, cgroup_version=1)
        controller = PidsController(node)

        assert controller.node is node
        assert controller.version == 1

    def test_max_pids_property(self, tmp_path):
        """Test max_pids property."""
        node = MockNode(tmp_path, cgroup_version=1)
        controller = PidsController(node)

        # Create file
        max_file = tmp_path / "pids.max"
        max_file.write_text("100\n")

        result = controller.max_pids

        assert result == 100

    def test_current_property(self, tmp_path):
        """Test current property (readonly)."""
        node = MockNode(tmp_path, cgroup_version=1)
        controller = PidsController(node)

        # Create file
        current_file = tmp_path / "pids.current"
        current_file.write_text("42\n")

        result = controller.current

        assert result == 42

    def test_set_max_validated(self, tmp_path):
        """Test set_max_validated method."""
        node = MockNode(tmp_path, cgroup_version=1)
        controller = PidsController(node)

        # Create file
        max_file = tmp_path / "pids.max"
        max_file.write_text("0\n")

        controller.set_max_validated(200)

        assert controller.max_pids == 200

    def test_set_max_validated_rejects_zero(self, tmp_path):
        """Test set_max_validated rejects values < 1."""
        node = MockNode(tmp_path, cgroup_version=1)
        controller = PidsController(node)

        with pytest.raises(ValueError, match="must be >= 1"):
            controller.set_max_validated(0)

    def test_set_max_validated_rejects_negative(self, tmp_path):
        """Test set_max_validated rejects negative values."""
        node = MockNode(tmp_path, cgroup_version=1)
        controller = PidsController(node)

        with pytest.raises(ValueError, match="must be >= 1"):
            controller.set_max_validated(-1)

    def test_pids_v2(self, tmp_path):
        """Test PidsController on v2."""
        node = MockNode(tmp_path, cgroup_version=2)
        controller = PidsController(node)

        # v2 uses same interface files
        max_file = tmp_path / "pids.max"
        max_file.write_text("150\n")

        assert controller.max_pids == 150

    def test_events_v2(self, tmp_path):
        """Test pids.events file (v2 only)."""
        node = MockNode(tmp_path, cgroup_version=2)
        controller = PidsController(node)

        # Create events file
        events_file = tmp_path / "pids.events"
        events_file.write_text("max 0\n")

        result = controller.events

        assert isinstance(result, dict)
        assert "max" in result


class TestFreezerController:
    """Tests for FreezerController."""

    def test_creation_v1(self, tmp_path):
        """Test FreezerController creation on v1."""
        node = MockNode(tmp_path, cgroup_version=1)
        controller = FreezerController(node)

        assert controller.node is node
        assert controller.version == 1

    def test_creation_v2(self, tmp_path):
        """Test FreezerController creation on v2."""
        node = MockNode(tmp_path, cgroup_version=2)
        controller = FreezerController(node)

        assert controller.node is node
        assert controller.version == 2

    def test_freeze_processes_v1(self, tmp_path):
        """Test freeze_processes on v1."""
        node = MockNode(tmp_path, cgroup_version=1)
        controller = FreezerController(node)

        # Create state file
        state_file = tmp_path / "freezer.state"
        state_file.write_text("THAWED\n")

        controller.freeze_processes()

        # Should write FROZEN
        assert "FROZEN" in state_file.read_text()

    def test_thaw_processes_v1(self, tmp_path):
        """Test thaw_processes on v1."""
        node = MockNode(tmp_path, cgroup_version=1)
        controller = FreezerController(node)

        # Create state file
        state_file = tmp_path / "freezer.state"
        state_file.write_text("FROZEN\n")

        controller.thaw_processes()

        # Should write THAWED
        assert "THAWED" in state_file.read_text()

    def test_is_frozen_v1_true(self, tmp_path):
        """Test is_frozen returns True when frozen (v1)."""
        node = MockNode(tmp_path, cgroup_version=1)
        controller = FreezerController(node)

        # Create state file
        state_file = tmp_path / "freezer.state"
        state_file.write_text("FROZEN\n")

        assert controller.is_frozen() is True

    def test_is_frozen_v1_false(self, tmp_path):
        """Test is_frozen returns False when thawed (v1)."""
        node = MockNode(tmp_path, cgroup_version=1)
        controller = FreezerController(node)

        # Create state file
        state_file = tmp_path / "freezer.state"
        state_file.write_text("THAWED\n")

        assert controller.is_frozen() is False

    def test_freeze_processes_v2(self, tmp_path):
        """Test freeze_processes on v2."""
        node = MockNode(tmp_path, cgroup_version=2)
        controller = FreezerController(node)

        # Create freeze file
        freeze_file = tmp_path / "cgroup.freeze"
        freeze_file.write_text("0\n")

        controller.freeze_processes()

        # Should write 1
        assert "1" in freeze_file.read_text()

    def test_thaw_processes_v2(self, tmp_path):
        """Test thaw_processes on v2."""
        node = MockNode(tmp_path, cgroup_version=2)
        controller = FreezerController(node)

        # Create freeze file
        freeze_file = tmp_path / "cgroup.freeze"
        freeze_file.write_text("1\n")

        controller.thaw_processes()

        # Should write 0
        assert "0" in freeze_file.read_text()

    def test_is_frozen_v2_true(self, tmp_path):
        """Test is_frozen returns True when frozen (v2)."""
        node = MockNode(tmp_path, cgroup_version=2)
        controller = FreezerController(node)

        # Create freeze file
        freeze_file = tmp_path / "cgroup.freeze"
        freeze_file.write_text("1\n")

        assert controller.is_frozen() is True

    def test_is_frozen_v2_false(self, tmp_path):
        """Test is_frozen returns False when thawed (v2)."""
        node = MockNode(tmp_path, cgroup_version=2)
        controller = FreezerController(node)

        # Create freeze file
        freeze_file = tmp_path / "cgroup.freeze"
        freeze_file.write_text("0\n")

        assert controller.is_frozen() is False

    def test_self_freezing_v1(self, tmp_path):
        """Test self_freezing property (v1 readonly)."""
        node = MockNode(tmp_path, cgroup_version=1)
        controller = FreezerController(node)

        # Create file
        self_freezing_file = tmp_path / "freezer.self_freezing"
        self_freezing_file.write_text("0\n")

        result = controller.self_freezing

        assert result == 0

    def test_parent_freezing_v1(self, tmp_path):
        """Test parent_freezing property (v1 readonly)."""
        node = MockNode(tmp_path, cgroup_version=1)
        controller = FreezerController(node)

        # Create file
        parent_freezing_file = tmp_path / "freezer.parent_freezing"
        parent_freezing_file.write_text("1\n")

        result = controller.parent_freezing

        assert result == 1


class TestPidsControllerIntegration:
    """Integration tests for PidsController."""

    def test_prevent_fork_bomb(self, tmp_path):
        """Test using pids controller to limit processes."""
        node = MockNode(tmp_path, cgroup_version=1)
        controller = PidsController(node)

        # Create files
        max_file = tmp_path / "pids.max"
        max_file.write_text("0\n")
        current_file = tmp_path / "pids.current"
        current_file.write_text("1\n")

        # Set limit to prevent fork bombs
        controller.set_max_validated(50)

        assert controller.max_pids == 50
        assert controller.current == 1

    def test_enforce_tenant_limits(self, tmp_path):
        """Test using pids controller for multi-tenant quotas."""
        node = MockNode(tmp_path, cgroup_version=2)
        controller = PidsController(node)

        # Create files
        max_file = tmp_path / "pids.max"
        max_file.write_text("0\n")

        # Free tier: 10 processes
        # Pro tier: 100 processes
        # Enterprise tier: 1000 processes

        # Set pro tier limit
        controller.set_max_validated(100)

        assert controller.max_pids == 100


class TestFreezerControllerIntegration:
    """Integration tests for FreezerController."""

    def test_checkpoint_workflow(self, tmp_path):
        """Test freezer for checkpointing workflow."""
        node = MockNode(tmp_path, cgroup_version=1)
        controller = FreezerController(node)

        # Create state file
        state_file = tmp_path / "freezer.state"
        state_file.write_text("THAWED\n")

        # 1. Freeze processes for checkpoint
        controller.freeze_processes()
        assert controller.is_frozen() is True

        # 2. Take checkpoint (save state to disk)
        # ... checkpoint logic here ...

        # 3. Thaw processes to resume
        controller.thaw_processes()
        assert controller.is_frozen() is False

    def test_batch_job_scheduling(self, tmp_path):
        """Test freezer for batch job preemption."""
        node = MockNode(tmp_path, cgroup_version=2)
        controller = FreezerController(node)

        # Create freeze file
        freeze_file = tmp_path / "cgroup.freeze"
        freeze_file.write_text("0\n")

        # Background job running
        assert controller.is_frozen() is False

        # High priority job arrives - freeze background job
        controller.freeze_processes()
        assert controller.is_frozen() is True

        # High priority job completes - resume background job
        controller.thaw_processes()
        assert controller.is_frozen() is False
