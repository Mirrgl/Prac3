"""
Property-based tests for LogCollector position initialization.

**Feature: log-collector-fix**

Tests verify correct position initialization behavior for:
- Cold start (no position file)
- Warm start (existing position file)
- bash_history special handling
"""

import os
import tempfile
import shutil
from hypothesis import given, strategies as st, settings, assume

from python_agent.position_tracker import PositionTracker
from python_agent.log_collector import LogCollector, INOTIFY_AVAILABLE
from python_agent.event_buffer import EventBuffer


# Skip all tests if inotify is not available
import pytest
if not INOTIFY_AVAILABLE:
    pytest.skip("inotify not available", allow_module_level=True)


class TestLogCollectorPositionInit:
    """Test suite for LogCollector position initialization."""

    def setup_method(self):
        """Set up test fixtures."""
        self.test_dir = tempfile.mkdtemp()
        self.position_file = os.path.join(self.test_dir, ".positions")

    def teardown_method(self):
        """Clean up test fixtures."""
        if hasattr(self, 'test_dir') and os.path.exists(self.test_dir):
            shutil.rmtree(self.test_dir)

    def _create_test_file(self, filename: str, content: str) -> str:
        """Create a test file with given content."""
        path = os.path.join(self.test_dir, filename)
        with open(path, 'w') as f:
            f.write(content)
        return path

    def _create_log_collector(self, load_positions: bool = False) -> tuple:
        """Create a LogCollector with fresh or loaded positions."""
        tracker = PositionTracker(self.position_file)
        if load_positions:
            tracker.load()
        persist_path = os.path.join(self.test_dir, "events.json")
        buffer = EventBuffer(capacity=100, persist_path=persist_path)
        collector = LogCollector(buffer, tracker)
        return collector, tracker, buffer

    # =========================================================================
    # Property 1: Cold start initialization
    # **Feature: log-collector-fix, Property 1: Cold start initialization**
    # **Validates: Requirements 1.1, 1.3, 1.4**
    # =========================================================================
    @given(
        file_content=st.text(min_size=0, max_size=1000),
        num_lines=st.integers(min_value=0, max_value=100)
    )
    @settings(max_examples=100)
    def test_cold_start_regular_log_initializes_to_file_size(self, file_content, num_lines):
        """
        **Feature: log-collector-fix, Property 1: Cold start initialization**
        **Validates: Requirements 1.1, 1.4**
        
        For any regular log file with existing content, when the agent starts
        with no position file, the position should be set to the file size.
        """
        # Ensure clean state - remove any existing position file
        if os.path.exists(self.position_file):
            os.remove(self.position_file)
        
        # Create a syslog file with content
        content = file_content if file_content else "test log line\n"
        log_path = self._create_test_file("syslog.log", content)
        expected_size = os.path.getsize(log_path)
        
        # Create collector without loading positions (cold start)
        collector, tracker, _ = self._create_log_collector(load_positions=False)
        
        # Add source
        result = collector.add_source("syslog", log_path)
        assert result is True
        
        # Verify position is set to file size
        pos = tracker.get_position(log_path)
        assert pos is not None
        assert pos.offset == expected_size, f"Expected offset {expected_size}, got {pos.offset}"
        
        # Clean up
        collector.stop()

    @given(num_lines=st.integers(min_value=0, max_value=100))
    @settings(max_examples=100)
    def test_cold_start_bash_history_initializes_to_line_count(self, num_lines):
        """
        **Feature: log-collector-fix, Property 1: Cold start initialization**
        **Validates: Requirements 1.1, 1.3**
        
        For any bash_history file with existing content, when the agent starts
        with no position file, the position should be set to the line count.
        """
        # Ensure clean state - remove any existing position file
        if os.path.exists(self.position_file):
            os.remove(self.position_file)
        
        # Create bash_history with specified number of lines
        lines = [f"command_{i}\n" for i in range(num_lines)]
        content = "".join(lines)
        history_path = self._create_test_file(".bash_history", content)
        
        # Create collector without loading positions (cold start)
        collector, tracker, _ = self._create_log_collector(load_positions=False)
        
        # Add source
        result = collector.add_source("bash_history", history_path, username="testuser")
        assert result is True
        
        # Verify position is set to line count
        pos = tracker.get_position(history_path)
        assert pos is not None
        assert pos.offset == num_lines, f"Expected line count {num_lines}, got {pos.offset}"
        
        # Clean up
        collector.stop()


    # =========================================================================
    # Property 2: Warm start position loading
    # **Feature: log-collector-fix, Property 2: Warm start position loading**
    # **Validates: Requirements 2.1, 2.2, 2.4**
    # =========================================================================
    @given(
        saved_offset=st.integers(min_value=0, max_value=10000),
        file_content=st.text(min_size=1, max_size=1000)
    )
    @settings(max_examples=100)
    def test_warm_start_regular_log_uses_saved_position(self, saved_offset, file_content):
        """
        **Feature: log-collector-fix, Property 2: Warm start position loading**
        **Validates: Requirements 2.1, 2.2, 2.4**
        
        For any saved position file, when the agent starts, regular log files
        should resume from the saved byte offset.
        """
        # Create a syslog file
        content = file_content if file_content else "test log line\n"
        log_path = self._create_test_file("syslog.log", content)
        current_inode = PositionTracker.get_current_inode(log_path)
        
        # Ensure saved offset doesn't exceed file size for valid test
        file_size = os.path.getsize(log_path)
        saved_offset = min(saved_offset, file_size)
        
        # Create and save a position file (simulating previous run)
        pre_tracker = PositionTracker(self.position_file)
        pre_tracker.set_position(log_path, saved_offset, current_inode)
        pre_tracker.save()
        
        # Verify position file exists
        assert os.path.exists(self.position_file)
        
        # Create new collector and load positions (warm start)
        collector, tracker, _ = self._create_log_collector(load_positions=True)
        
        # Add source - should use saved position
        result = collector.add_source("syslog", log_path)
        assert result is True
        
        # Verify position is the saved offset (not reset to file size)
        pos = tracker.get_position(log_path)
        assert pos is not None
        assert pos.offset == saved_offset, f"Expected saved offset {saved_offset}, got {pos.offset}"
        
        # Clean up
        collector.stop()

    # =========================================================================
    # Property 3: bash_history always starts from end
    # **Feature: log-collector-fix, Property 3: bash_history always starts from end**
    # **Validates: Requirements 3.1, 3.2**
    # =========================================================================
    @given(
        saved_line_count=st.integers(min_value=0, max_value=50),
        current_line_count=st.integers(min_value=0, max_value=100)
    )
    @settings(max_examples=100)
    def test_bash_history_always_starts_from_current_line_count(self, saved_line_count, current_line_count):
        """
        **Feature: log-collector-fix, Property 3: bash_history always starts from end**
        **Validates: Requirements 3.1, 3.2**
        
        For any bash_history file, regardless of saved positions, the agent
        should always set the position to the current line count.
        """
        # Create bash_history with current number of lines
        lines = [f"command_{i}\n" for i in range(current_line_count)]
        content = "".join(lines)
        history_path = self._create_test_file(".bash_history", content)
        current_inode = PositionTracker.get_current_inode(history_path)
        
        # Create and save a position file with different line count (simulating previous run)
        pre_tracker = PositionTracker(self.position_file)
        pre_tracker.set_position(history_path, saved_line_count, current_inode)
        pre_tracker.save()
        
        # Verify position file exists
        assert os.path.exists(self.position_file)
        
        # Create new collector and load positions (warm start)
        collector, tracker, _ = self._create_log_collector(load_positions=True)
        
        # Add source - should ALWAYS use current line count, not saved
        result = collector.add_source("bash_history", history_path, username="testuser")
        assert result is True
        
        # Verify position is current line count (not saved line count)
        pos = tracker.get_position(history_path)
        assert pos is not None
        assert pos.offset == current_line_count, \
            f"Expected current line count {current_line_count}, got {pos.offset}"
        
        # Clean up
        collector.stop()

    @given(num_lines=st.integers(min_value=1, max_value=100))
    @settings(max_examples=100)
    def test_bash_history_skips_existing_commands_on_restart(self, num_lines):
        """
        **Feature: log-collector-fix, Property 3: bash_history always starts from end**
        **Validates: Requirements 3.1, 3.2**
        
        For any bash_history file, when the agent restarts, it should skip
        all existing commands by setting position to current line count.
        """
        # Create bash_history with commands
        lines = [f"ls -la /path{i}\n" for i in range(num_lines)]
        content = "".join(lines)
        history_path = self._create_test_file(".bash_history", content)
        
        # First run - cold start
        collector1, tracker1, _ = self._create_log_collector(load_positions=False)
        collector1.add_source("bash_history", history_path, username="testuser")
        pos1 = tracker1.get_position(history_path)
        collector1.stop()
        
        # Verify first run set position to line count
        assert pos1 is not None
        assert pos1.offset == num_lines
        
        # Second run - warm start (simulating restart)
        collector2, tracker2, _ = self._create_log_collector(load_positions=True)
        collector2.add_source("bash_history", history_path, username="testuser")
        pos2 = tracker2.get_position(history_path)
        collector2.stop()
        
        # Verify second run also set position to current line count
        assert pos2 is not None
        assert pos2.offset == num_lines, \
            f"Expected line count {num_lines} on restart, got {pos2.offset}"
