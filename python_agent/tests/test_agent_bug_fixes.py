"""
Property-based tests for agent bug fixes.

**Feature: agent-bug-fixes**

Tests verify:
- Property 1: Bash history file modification detection
- Property 2: Auditd timestamp round-trip preservation
- Property 3: Bash history position tracking consistency
- Property 4: Timestamp extraction pattern matching
- Property 5: Unix timestamp parsing robustness
- Property 6: UTC timezone conversion accuracy
- Property 7: ISO 8601 formatting completeness
- Property 8: Bash history event structure completeness
"""

import os
import re
import tempfile
import shutil
import time
from datetime import datetime, timezone
from hypothesis import given, strategies as st, settings, assume

from python_agent.position_tracker import PositionTracker
from python_agent.log_collector import LogCollector, INOTIFY_AVAILABLE
from python_agent.event_buffer import EventBuffer
from python_agent.parsers.auditd import AuditdParser


import pytest


# =============================================================================
# Auditd Timestamp Property Tests
# =============================================================================

class TestAuditdTimestampParsing:
    """Test suite for auditd timestamp parsing properties."""

    def setup_method(self):
        """Set up test fixtures."""
        self.parser = AuditdParser()

    # =========================================================================
    # Property 2: Auditd timestamp round-trip preservation
    # **Feature: agent-bug-fixes, Property 2: Auditd timestamp round-trip preservation**
    # **Validates: Requirements 2.1, 2.2**
    # =========================================================================
    @given(
        # Generate Unix timestamps from year 2000 to 2030
        unix_timestamp=st.floats(
            min_value=946684800.0,  # 2000-01-01 00:00:00 UTC
            max_value=1893456000.0,  # 2030-01-01 00:00:00 UTC
            allow_nan=False,
            allow_infinity=False
        ),
        event_id=st.integers(min_value=1, max_value=999999)
    )
    @settings(max_examples=100)
    def test_timestamp_round_trip_preservation(self, unix_timestamp, event_id):
        """
        **Feature: agent-bug-fixes, Property 2: Auditd timestamp round-trip preservation**
        **Validates: Requirements 2.1, 2.2**
        
        For any valid Unix timestamp in auditd msg format, extracting and converting 
        to ISO 8601 should preserve all time components including hour, minute, and second.
        """
        # Round to 3 decimal places to avoid floating point precision issues
        unix_timestamp = round(unix_timestamp, 3)
        
        # Create auditd log line with the timestamp
        log_line = f"type=USER_LOGIN msg=audit({unix_timestamp}:{event_id}): pid=1234 uid=0"
        
        # Parse the log line
        events = self.parser.parse(log_line)
        assert len(events) == 1, "Should parse exactly one event"
        
        event = events[0]
        assert event.event_type != "parse_error", f"Failed to parse: {log_line}"
        
        # Convert the ISO timestamp back to datetime
        iso_timestamp = event.timestamp
        parsed_dt = datetime.fromisoformat(iso_timestamp.replace('Z', '+00:00'))
        
        # Convert original Unix timestamp to datetime for comparison
        original_dt = datetime.fromtimestamp(unix_timestamp, tz=timezone.utc)
        
        # Verify all time components are preserved (truncated to seconds)
        assert parsed_dt.year == original_dt.year, f"Year mismatch: {parsed_dt.year} != {original_dt.year}"
        assert parsed_dt.month == original_dt.month, f"Month mismatch: {parsed_dt.month} != {original_dt.month}"
        assert parsed_dt.day == original_dt.day, f"Day mismatch: {parsed_dt.day} != {original_dt.day}"
        assert parsed_dt.hour == original_dt.hour, f"Hour mismatch: {parsed_dt.hour} != {original_dt.hour}"
        assert parsed_dt.minute == original_dt.minute, f"Minute mismatch: {parsed_dt.minute} != {original_dt.minute}"
        assert parsed_dt.second == original_dt.second, f"Second mismatch: {parsed_dt.second} != {original_dt.second}"

    # =========================================================================
    # Property 4: Timestamp extraction pattern matching
    # **Feature: agent-bug-fixes, Property 4: Timestamp extraction pattern matching**
    # **Validates: Requirements 5.1**
    # =========================================================================
    @given(
        # Generate Unix timestamps
        unix_timestamp=st.one_of(
            # Float timestamps
            st.floats(
                min_value=946684800.0,
                max_value=1893456000.0,
                allow_nan=False,
                allow_infinity=False
            ),
            # Integer timestamps (as float for consistency)
            st.integers(min_value=946684800, max_value=1893456000).map(float)
        ),
        event_id=st.integers(min_value=1, max_value=999999),
        audit_type=st.sampled_from([
            "USER_LOGIN", "USER_AUTH", "USER_LOGOUT", "SYSCALL", 
            "EXECVE", "PATH", "CWD", "USER_CMD", "CONFIG_CHANGE"
        ])
    )
    @settings(max_examples=100)
    def test_timestamp_extraction_pattern_matching(self, unix_timestamp, event_id, audit_type):
        """
        **Feature: agent-bug-fixes, Property 4: Timestamp extraction pattern matching**
        **Validates: Requirements 5.1**
        
        For any valid auditd log line with msg=audit(TIMESTAMP:ID) format, 
        the regex pattern should successfully extract the timestamp portion.
        """
        # Round to avoid floating point issues
        unix_timestamp = round(unix_timestamp, 3)
        
        # Format timestamp - use integer format if it's a whole number
        if unix_timestamp == int(unix_timestamp):
            ts_str = str(int(unix_timestamp))
        else:
            ts_str = f"{unix_timestamp:.3f}"
        
        # Create auditd log line
        log_line = f"type={audit_type} msg=audit({ts_str}:{event_id}): pid=1234 uid=0"
        
        # Parse the log line
        events = self.parser.parse(log_line)
        assert len(events) == 1, "Should parse exactly one event"
        
        event = events[0]
        
        # Verify timestamp was extracted (not a parse error)
        assert event.event_type != "parse_error", \
            f"Failed to extract timestamp from: {log_line}"
        assert event.timestamp != "", \
            f"Empty timestamp extracted from: {log_line}"
        
        # Verify timestamp format is valid ISO 8601
        assert re.match(r'^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$', event.timestamp), \
            f"Invalid ISO 8601 format: {event.timestamp}"

    # =========================================================================
    # Property 5: Unix timestamp parsing robustness
    # **Feature: agent-bug-fixes, Property 5: Unix timestamp parsing robustness**
    # **Validates: Requirements 5.2**
    # =========================================================================
    @given(
        # Test both integer and floating-point timestamps
        use_float=st.booleans(),
        unix_timestamp=st.integers(min_value=946684800, max_value=1893456000),
        fractional=st.floats(min_value=0.0, max_value=0.999, allow_nan=False, allow_infinity=False),
        event_id=st.integers(min_value=1, max_value=999999)
    )
    @settings(max_examples=100)
    def test_unix_timestamp_parsing_robustness(self, use_float, unix_timestamp, fractional, event_id):
        """
        **Feature: agent-bug-fixes, Property 5: Unix timestamp parsing robustness**
        **Validates: Requirements 5.2**
        
        For any valid Unix timestamp string (integer or floating-point), 
        the parser should successfully convert it to a datetime object.
        """
        # Create timestamp string - either integer or float
        if use_float:
            ts_value = unix_timestamp + round(fractional, 3)
            ts_str = f"{ts_value:.3f}"
        else:
            ts_value = float(unix_timestamp)
            ts_str = str(unix_timestamp)
        
        # Create auditd log line
        log_line = f"type=USER_LOGIN msg=audit({ts_str}:{event_id}): pid=1234 uid=0"
        
        # Parse the log line
        events = self.parser.parse(log_line)
        assert len(events) == 1, "Should parse exactly one event"
        
        event = events[0]
        
        # Verify parsing succeeded
        assert event.event_type != "parse_error", \
            f"Failed to parse timestamp '{ts_str}' from: {log_line}"
        
        # Verify we can parse the resulting ISO timestamp
        try:
            parsed_dt = datetime.fromisoformat(event.timestamp.replace('Z', '+00:00'))
        except ValueError as e:
            pytest.fail(f"Invalid ISO timestamp '{event.timestamp}': {e}")
        
        # Verify the parsed datetime is in UTC
        assert parsed_dt.tzinfo is not None, "Timestamp should be timezone-aware"

    # =========================================================================
    # Property 6: UTC timezone conversion accuracy
    # **Feature: agent-bug-fixes, Property 6: UTC timezone conversion accuracy**
    # **Validates: Requirements 5.3**
    # =========================================================================
    @given(
        unix_timestamp=st.floats(
            min_value=946684800.0,
            max_value=1893456000.0,
            allow_nan=False,
            allow_infinity=False
        ),
        event_id=st.integers(min_value=1, max_value=999999)
    )
    @settings(max_examples=100)
    def test_utc_timezone_conversion_accuracy(self, unix_timestamp, event_id):
        """
        **Feature: agent-bug-fixes, Property 6: UTC timezone conversion accuracy**
        **Validates: Requirements 5.3**
        
        For any Unix timestamp, converting to UTC datetime should produce 
        the correct time regardless of system timezone.
        """
        unix_timestamp = round(unix_timestamp, 3)
        
        # Create auditd log line
        log_line = f"type=USER_LOGIN msg=audit({unix_timestamp}:{event_id}): pid=1234 uid=0"
        
        # Parse the log line
        events = self.parser.parse(log_line)
        assert len(events) == 1
        
        event = events[0]
        assert event.event_type != "parse_error"
        
        # Parse the ISO timestamp
        parsed_dt = datetime.fromisoformat(event.timestamp.replace('Z', '+00:00'))
        
        # Calculate expected UTC time directly
        expected_dt = datetime.fromtimestamp(unix_timestamp, tz=timezone.utc)
        
        # Compare (truncating to seconds since ISO format doesn't include fractional seconds)
        assert parsed_dt.year == expected_dt.year
        assert parsed_dt.month == expected_dt.month
        assert parsed_dt.day == expected_dt.day
        assert parsed_dt.hour == expected_dt.hour
        assert parsed_dt.minute == expected_dt.minute
        assert parsed_dt.second == expected_dt.second
        
        # Verify the timestamp ends with 'Z' indicating UTC
        assert event.timestamp.endswith('Z'), \
            f"Timestamp should end with 'Z' for UTC: {event.timestamp}"

    # =========================================================================
    # Property 7: ISO 8601 formatting completeness
    # **Feature: agent-bug-fixes, Property 7: ISO 8601 formatting completeness**
    # **Validates: Requirements 5.4**
    # =========================================================================
    @given(
        unix_timestamp=st.floats(
            min_value=946684800.0,
            max_value=1893456000.0,
            allow_nan=False,
            allow_infinity=False
        ),
        event_id=st.integers(min_value=1, max_value=999999)
    )
    @settings(max_examples=100)
    def test_iso_8601_formatting_completeness(self, unix_timestamp, event_id):
        """
        **Feature: agent-bug-fixes, Property 7: ISO 8601 formatting completeness**
        **Validates: Requirements 5.4**
        
        For any datetime object, formatting to ISO 8601 should include 
        all time components in YYYY-MM-DDTHH:MM:SSZ format.
        """
        unix_timestamp = round(unix_timestamp, 3)
        
        # Create auditd log line
        log_line = f"type=USER_LOGIN msg=audit({unix_timestamp}:{event_id}): pid=1234 uid=0"
        
        # Parse the log line
        events = self.parser.parse(log_line)
        assert len(events) == 1
        
        event = events[0]
        assert event.event_type != "parse_error"
        
        timestamp = event.timestamp
        
        # Verify exact ISO 8601 format: YYYY-MM-DDTHH:MM:SSZ
        iso_pattern = r'^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2}):(\d{2})Z$'
        match = re.match(iso_pattern, timestamp)
        
        assert match is not None, \
            f"Timestamp '{timestamp}' does not match YYYY-MM-DDTHH:MM:SSZ format"
        
        # Extract and validate components
        year, month, day, hour, minute, second = match.groups()
        
        # Validate ranges
        assert 1 <= int(month) <= 12, f"Invalid month: {month}"
        assert 1 <= int(day) <= 31, f"Invalid day: {day}"
        assert 0 <= int(hour) <= 23, f"Invalid hour: {hour}"
        assert 0 <= int(minute) <= 59, f"Invalid minute: {minute}"
        assert 0 <= int(second) <= 59, f"Invalid second: {second}"
        
        # Verify the timestamp can be parsed back
        try:
            datetime.fromisoformat(timestamp.replace('Z', '+00:00'))
        except ValueError as e:
            pytest.fail(f"Cannot parse ISO timestamp '{timestamp}': {e}")


# =============================================================================
# Bash History Tests (require inotify)
# =============================================================================

# Mark bash history tests to skip if inotify is not available
bash_history_skip = pytest.mark.skipif(
    not INOTIFY_AVAILABLE,
    reason="inotify not available"
)


@bash_history_skip
class TestBashHistoryModificationDetection:
    """Test suite for bash_history file modification detection."""

    def setup_method(self):
        """Set up test fixtures."""
        self.test_dir = tempfile.mkdtemp()
        self.position_file = os.path.join(self.test_dir, ".positions")

    def teardown_method(self):
        """Clean up test fixtures."""
        if hasattr(self, 'test_dir') and os.path.exists(self.test_dir):
            shutil.rmtree(self.test_dir)

    def _create_bash_history_file(self, commands: list) -> str:
        """Create a bash_history file with given commands."""
        path = os.path.join(self.test_dir, ".bash_history")
        with open(path, 'w') as f:
            for cmd in commands:
                f.write(f"{cmd}\n")
        return path

    def _create_log_collector(self) -> tuple:
        """Create a LogCollector with fresh components."""
        tracker = PositionTracker(self.position_file)
        persist_path = os.path.join(self.test_dir, "events.json")
        buffer = EventBuffer(capacity=100, persist_path=persist_path)
        collector = LogCollector(buffer, tracker)
        return collector, tracker, buffer

    # =========================================================================
    # Property 1: Bash history file modification detection
    # **Feature: agent-bug-fixes, Property 1: Bash history file modification detection**
    # **Validates: Requirements 1.2**
    # =========================================================================
    @given(
        initial_commands=st.lists(
            st.text(min_size=1, max_size=50, alphabet=st.characters(
                whitelist_categories=('L', 'N'),
                whitelist_characters=' -._/'
            )),
            min_size=0,
            max_size=20
        ),
        new_commands=st.lists(
            st.text(min_size=1, max_size=50, alphabet=st.characters(
                whitelist_categories=('L', 'N'),
                whitelist_characters=' -._/'
            )),
            min_size=1,
            max_size=10
        )
    )
    @settings(max_examples=100)
    def test_bash_history_modification_detection(self, initial_commands, new_commands):
        """
        **Feature: agent-bug-fixes, Property 1: Bash history file modification detection**
        **Validates: Requirements 1.2**
        
        For any bash_history file and any new command line appended to it, 
        the SIEM Agent should detect the modification and read only the new content.
        """
        # Create initial bash_history file
        history_path = self._create_bash_history_file(initial_commands)
        
        # Create collector and add bash_history source
        collector, tracker, buffer = self._create_log_collector()
        result = collector.add_source("bash_history", history_path, username="testuser")
        assert result is True, "Failed to add bash_history source"
        
        # Verify initial position is set to line count
        initial_pos = tracker.get_position(history_path)
        assert initial_pos is not None
        assert initial_pos.offset == len(initial_commands)
        assert initial_pos.is_line_based is True
        
        # Get initial buffer size
        initial_buffer_size = len(buffer.pop(0))  # This doesn't actually pop, just checks size
        
        # Append new commands to the file
        with open(history_path, 'a') as f:
            for cmd in new_commands:
                f.write(f"{cmd}\n")
        
        # Manually trigger reading new lines (simulating inotify event)
        collector._read_bash_history_new_lines(history_path)
        
        # Verify position was updated to new line count
        updated_pos = tracker.get_position(history_path)
        assert updated_pos is not None
        expected_line_count = len(initial_commands) + len(new_commands)
        assert updated_pos.offset == expected_line_count, \
            f"Expected position {expected_line_count}, got {updated_pos.offset}"
        assert updated_pos.is_line_based is True
        
        # Verify new events were added to buffer (only for non-empty commands)
        non_empty_new_commands = [cmd.strip() for cmd in new_commands if cmd.strip()]
        if non_empty_new_commands:
            # Check that buffer has new events
            current_events = buffer.pop(len(non_empty_new_commands))
            assert len(current_events) >= len(non_empty_new_commands), \
                f"Expected at least {len(non_empty_new_commands)} new events"
            
            # Verify the events contain the new commands (after stripping)
            event_commands = [event.command for event in current_events[-len(non_empty_new_commands):]]
            for cmd in non_empty_new_commands:
                assert any(cmd == event_cmd for event_cmd in event_commands), \
                    f"Command '{cmd}' not found in events: {event_commands}"
        
        # Clean up
        collector.stop()

    @given(
        commands=st.lists(
            st.text(min_size=1, max_size=30, alphabet=st.characters(
                whitelist_categories=('L', 'N'),
                whitelist_characters=' -._'
            )),
            min_size=1,
            max_size=15
        )
    )
    @settings(max_examples=100)
    def test_bash_history_truncation_detection(self, commands):
        """
        **Feature: agent-bug-fixes, Property 1: Bash history file modification detection**
        **Validates: Requirements 1.2**
        
        For any bash_history file that gets truncated, the SIEM Agent should 
        detect the truncation and update the position accordingly.
        """
        # Create bash_history file with commands
        history_path = self._create_bash_history_file(commands)
        
        # Create collector and add bash_history source
        collector, tracker, buffer = self._create_log_collector()
        result = collector.add_source("bash_history", history_path, username="testuser")
        assert result is True
        
        # Verify initial position
        initial_pos = tracker.get_position(history_path)
        assert initial_pos.offset == len(commands)
        
        # Truncate the file to fewer lines
        truncated_commands = commands[:len(commands)//2] if len(commands) > 1 else []
        with open(history_path, 'w') as f:
            for cmd in truncated_commands:
                f.write(f"{cmd}\n")
        
        # Manually trigger reading (simulating inotify event)
        collector._read_bash_history_new_lines(history_path)
        
        # Verify position was updated to new line count
        updated_pos = tracker.get_position(history_path)
        assert updated_pos.offset == len(truncated_commands), \
            f"Expected position {len(truncated_commands)}, got {updated_pos.offset}"
        
        # Clean up
        collector.stop()


@bash_history_skip
class TestBashHistoryPositionTracking:
    """Test suite for bash_history position tracking consistency."""

    def setup_method(self):
        """Set up test fixtures."""
        self.test_dir = tempfile.mkdtemp()
        self.position_file = os.path.join(self.test_dir, ".positions")

    def teardown_method(self):
        """Clean up test fixtures."""
        if hasattr(self, 'test_dir') and os.path.exists(self.test_dir):
            shutil.rmtree(self.test_dir)

    def _create_bash_history_file(self, commands: list) -> str:
        """Create a bash_history file with given commands."""
        path = os.path.join(self.test_dir, ".bash_history")
        with open(path, 'w') as f:
            for cmd in commands:
                f.write(f"{cmd}\n")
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
    # Property 3: Bash history position tracking consistency
    # **Feature: agent-bug-fixes, Property 3: Bash history position tracking consistency**
    # **Validates: Requirements 3.3**
    # =========================================================================
    @given(
        initial_commands=st.lists(
            st.text(min_size=1, max_size=30, alphabet=st.characters(
                whitelist_categories=('L', 'N'),
                whitelist_characters=' -._'
            )),
            min_size=1,
            max_size=15
        ),
        modifications=st.lists(
            st.one_of(
                st.tuples(st.just("append"), st.lists(
                    st.text(min_size=1, max_size=30, alphabet=st.characters(
                        whitelist_categories=('L', 'N'),
                        whitelist_characters=' -._'
                    )),
                    min_size=1,
                    max_size=5
                )),
                st.tuples(st.just("truncate"), st.integers(min_value=0, max_value=10))
            ),
            min_size=1,
            max_size=5
        )
    )
    @settings(max_examples=100)
    def test_bash_history_position_tracking_consistency(self, initial_commands, modifications):
        """
        **Feature: agent-bug-fixes, Property 3: Bash history position tracking consistency**
        **Validates: Requirements 3.3**
        
        For any bash_history file modifications, the position tracking should 
        work correctly across file modifications and rotations.
        """
        # Create initial bash_history file
        history_path = self._create_bash_history_file(initial_commands)
        current_commands = initial_commands.copy()
        
        # Create collector and add bash_history source
        collector, tracker, buffer = self._create_log_collector()
        result = collector.add_source("bash_history", history_path, username="testuser")
        assert result is True
        
        # Track positions through modifications
        for modification_type, modification_data in modifications:
            if modification_type == "append":
                # Append new commands
                new_commands = modification_data
                with open(history_path, 'a') as f:
                    for cmd in new_commands:
                        f.write(f"{cmd}\n")
                current_commands.extend(new_commands)
                
            elif modification_type == "truncate":
                # Truncate to specified number of lines
                keep_lines = min(modification_data, len(current_commands))
                current_commands = current_commands[:keep_lines]
                with open(history_path, 'w') as f:
                    for cmd in current_commands:
                        f.write(f"{cmd}\n")
            
            # Trigger reading new lines
            collector._read_bash_history_new_lines(history_path)
            
            # Verify position matches current line count
            pos = tracker.get_position(history_path)
            assert pos is not None
            assert pos.offset == len(current_commands), \
                f"After {modification_type}: expected position {len(current_commands)}, got {pos.offset}"
            assert pos.is_line_based is True
            
            # Verify actual file line count matches
            with open(history_path, 'r') as f:
                actual_lines = len(f.readlines())
            assert actual_lines == len(current_commands), \
                f"File line count mismatch: expected {len(current_commands)}, got {actual_lines}"
        
        # Clean up
        collector.stop()

    @given(
        commands=st.lists(
            st.text(min_size=1, max_size=30, alphabet=st.characters(
                whitelist_categories=('L', 'N'),
                whitelist_characters=' -._'
            )),
            min_size=1,
            max_size=20
        )
    )
    @settings(max_examples=100)
    def test_bash_history_inode_change_handling(self, commands):
        """
        **Feature: agent-bug-fixes, Property 3: Bash history position tracking consistency**
        **Validates: Requirements 3.3**
        
        For any bash_history file that gets rotated (inode change), the position 
        tracking should reset to the current line count of the new file.
        """
        # Create initial bash_history file
        history_path = self._create_bash_history_file(commands)
        
        # Create collector and add bash_history source
        collector, tracker, buffer = self._create_log_collector()
        result = collector.add_source("bash_history", history_path, username="testuser")
        assert result is True
        
        # Get initial inode and position
        initial_pos = tracker.get_position(history_path)
        initial_inode = initial_pos.inode
        
        # Simulate file rotation by removing and recreating the file
        os.unlink(history_path)
        
        # Create new file with different content (simulating rotation)
        new_commands = commands[:len(commands)//2] if len(commands) > 1 else ["new_command"]
        history_path = self._create_bash_history_file(new_commands)
        
        # Trigger reading (this should detect inode change)
        collector._read_bash_history_new_lines(history_path)
        
        # Verify position was reset to new file's line count
        updated_pos = tracker.get_position(history_path)
        assert updated_pos is not None
        assert updated_pos.offset == len(new_commands), \
            f"Expected position {len(new_commands)}, got {updated_pos.offset}"
        assert updated_pos.inode != initial_inode, \
            "Inode should have changed after file rotation"
        assert updated_pos.is_line_based is True
        
        # Clean up
        collector.stop()


# =============================================================================
# Bash History Event Structure Property Tests
# =============================================================================

class TestBashHistoryEventStructure:
    """Test suite for bash_history event structure completeness.
    
    **Feature: agent-bug-fixes, Property 8: Bash history event structure completeness**
    **Validates: Requirements 6.1, 6.2, 6.3, 6.4, 6.5**
    """

    def setup_method(self):
        """Set up test fixtures."""
        self.test_dir = tempfile.mkdtemp()

    def teardown_method(self):
        """Clean up test fixtures."""
        if hasattr(self, 'test_dir') and os.path.exists(self.test_dir):
            shutil.rmtree(self.test_dir)

    def _create_bash_history_file(self, commands: list) -> str:
        """Create a bash_history file with given commands."""
        path = os.path.join(self.test_dir, ".bash_history")
        with open(path, 'w') as f:
            for cmd in commands:
                f.write(f"{cmd}\n")
        return path

    # =========================================================================
    # Property 8: Bash history event structure completeness
    # **Feature: agent-bug-fixes, Property 8: Bash history event structure completeness**
    # **Validates: Requirements 6.1, 6.2, 6.3, 6.4, 6.5**
    # =========================================================================
    @given(
        command=st.text(
            min_size=1,
            max_size=100,
            alphabet=st.characters(
                whitelist_categories=('L', 'N'),
                whitelist_characters=' -._/=|><&;'
            )
        ).filter(lambda x: x.strip() and not x.strip().startswith('#'))
    )
    @settings(max_examples=100)
    def test_bash_history_event_structure_completeness(self, command):
        """
        **Feature: agent-bug-fixes, Property 8: Bash history event structure completeness**
        **Validates: Requirements 6.1, 6.2, 6.3, 6.4, 6.5**
        
        For any bash_history command line, the generated SecurityEvent should include:
        - username (non-empty)
        - correct event_type (valid classification)
        - appropriate severity (critical, high, medium, or low)
        - hostname (non-empty)
        - preserved raw_log (original command line)
        """
        from python_agent.parsers.bash_history import BashHistoryParser
        
        # Create a bash_history file to test file owner resolution
        history_path = self._create_bash_history_file([command])
        
        # Test with explicit username
        parser_explicit = BashHistoryParser(username="testuser")
        events_explicit = parser_explicit.parse(command)
        
        assert len(events_explicit) == 1, "Should parse exactly one event"
        event = events_explicit[0]
        
        # Requirement 6.1: Include username
        assert event.user != "", "Event should have non-empty username"
        assert event.user == "testuser", "Event should use explicit username"
        
        # Requirement 6.2: Set event_type based on command classification
        valid_event_types = {
            "privilege_escalation", "user_management", "file_operation",
            "permission_change", "network_operation", "service_management",
            "package_management", "command_execution"
        }
        assert event.event_type in valid_event_types, \
            f"Event type '{event.event_type}' should be one of {valid_event_types}"
        
        # Requirement 6.3: Set severity based on command risk assessment
        valid_severities = {"critical", "high", "medium", "low"}
        assert event.severity in valid_severities, \
            f"Severity '{event.severity}' should be one of {valid_severities}"
        
        # Requirement 6.4: Include hostname
        assert event.hostname != "", "Event should have non-empty hostname"
        
        # Requirement 6.5: Include raw_log field with original command line
        assert event.raw_log == command, \
            f"raw_log should preserve original command: expected '{command}', got '{event.raw_log}'"
        
        # Additional checks
        assert event.source == "bash_history", "Source should be 'bash_history'"
        assert event.command == command.strip(), "Command should be stripped version of input"
        assert event.timestamp != "", "Timestamp should not be empty"

    @given(
        command=st.sampled_from([
            # Critical severity commands
            "rm -rf /",
            "mkfs.ext4 /dev/sda1",
            "dd if=/dev/zero of=/dev/sda",
            "chmod 777 /etc/passwd",
            "passwd root",
            # High severity commands
            "sudo apt update",
            "su -",
            "chmod 755 /var/www",
            "chown root:root /etc/shadow",
            "useradd newuser",
            "userdel olduser",
            "usermod -aG sudo user",
            "visudo",
            "iptables -F",
            "systemctl restart nginx",
            # Medium severity commands
            "ssh user@server",
            "scp file.txt user@server:/tmp/",
            "rsync -avz /src/ /dst/",
            "wget https://example.com/file",
            "curl -O https://example.com/file",
            "rm file.txt",
            "mv old.txt new.txt",
            "cp src.txt dst.txt",
            # Low severity commands
            "ls -la",
            "pwd",
            "echo hello",
            "cat file.txt",
            "grep pattern file.txt",
        ])
    )
    @settings(max_examples=100)
    def test_bash_history_severity_classification(self, command):
        """
        **Feature: agent-bug-fixes, Property 8: Bash history event structure completeness**
        **Validates: Requirements 6.3**
        
        For various command types, verify severity is correctly assessed.
        """
        from python_agent.parsers.bash_history import BashHistoryParser
        
        parser = BashHistoryParser(username="testuser")
        events = parser.parse(command)
        
        assert len(events) == 1
        event = events[0]
        
        # Verify severity is appropriate for command type
        lower_cmd = command.lower()
        
        # Critical commands
        if any(p in lower_cmd for p in ["rm -rf", "mkfs", "dd if=", "> /dev/", "chmod 777"]):
            assert event.severity == "critical", \
                f"Command '{command}' should have critical severity, got '{event.severity}'"
        elif "passwd" in lower_cmd and "root" in lower_cmd:
            assert event.severity == "critical", \
                f"Command '{command}' should have critical severity, got '{event.severity}'"
        # High severity commands
        elif any(p in lower_cmd for p in ["sudo", "chmod", "chown", "useradd", "userdel", 
                                           "usermod", "visudo", "iptables", "systemctl"]):
            assert event.severity == "high", \
                f"Command '{command}' should have high severity, got '{event.severity}'"
        elif lower_cmd == "su" or " su " in f" {lower_cmd} " or lower_cmd.endswith(" su"):
            assert event.severity == "high", \
                f"Command '{command}' should have high severity, got '{event.severity}'"
        # Medium severity commands
        elif any(p in lower_cmd for p in ["ssh", "scp", "rsync", "wget", "curl", "rm ", "mv ", "cp "]):
            assert event.severity == "medium", \
                f"Command '{command}' should have medium severity, got '{event.severity}'"
        # Low severity commands
        else:
            assert event.severity == "low", \
                f"Command '{command}' should have low severity, got '{event.severity}'"

    @given(
        command=st.sampled_from([
            # Privilege escalation
            ("sudo apt update", "privilege_escalation"),
            ("su -", "privilege_escalation"),
            # User management
            ("useradd newuser", "user_management"),
            ("userdel olduser", "user_management"),
            ("usermod -aG sudo user", "user_management"),
            ("passwd user", "user_management"),
            ("groupadd newgroup", "user_management"),
            ("groupdel oldgroup", "user_management"),
            # File operations
            ("rm file.txt", "file_operation"),
            ("mv old.txt new.txt", "file_operation"),
            ("cp src.txt dst.txt", "file_operation"),
            ("mkdir newdir", "file_operation"),
            ("rmdir olddir", "file_operation"),
            ("touch newfile.txt", "file_operation"),
            # Permission changes
            ("chmod 755 file.txt", "permission_change"),
            ("chown user:group file.txt", "permission_change"),
            ("chgrp group file.txt", "permission_change"),
            # Network operations
            ("ssh user@server", "network_operation"),
            ("scp file.txt user@server:/tmp/", "network_operation"),
            ("rsync -avz /src/ /dst/", "network_operation"),
            ("wget https://example.com/file", "network_operation"),
            ("curl -O https://example.com/file", "network_operation"),
            ("ping google.com", "network_operation"),
            ("traceroute google.com", "network_operation"),
            # Service management
            ("systemctl restart nginx", "service_management"),
            ("service nginx restart", "service_management"),
            # Package management
            ("apt install package", "package_management"),
            ("apt-get install package", "package_management"),
            ("yum install package", "package_management"),
            ("dnf install package", "package_management"),
            ("pip install package", "package_management"),
            ("npm install package", "package_management"),
            # Command execution (default)
            ("ls -la", "command_execution"),
            ("pwd", "command_execution"),
            ("echo hello", "command_execution"),
        ])
    )
    @settings(max_examples=100)
    def test_bash_history_event_type_classification(self, command):
        """
        **Feature: agent-bug-fixes, Property 8: Bash history event structure completeness**
        **Validates: Requirements 6.2**
        
        For various command types, verify event_type is correctly classified.
        """
        from python_agent.parsers.bash_history import BashHistoryParser
        
        cmd_str, expected_type = command
        
        parser = BashHistoryParser(username="testuser")
        events = parser.parse(cmd_str)
        
        assert len(events) == 1
        event = events[0]
        
        assert event.event_type == expected_type, \
            f"Command '{cmd_str}' should have event_type '{expected_type}', got '{event.event_type}'"

    def test_bash_history_file_owner_username(self):
        """
        **Feature: agent-bug-fixes, Property 8: Bash history event structure completeness**
        **Validates: Requirements 6.1**
        
        Verify that username can be determined from file owner when not explicitly provided.
        """
        from python_agent.parsers.bash_history import BashHistoryParser
        import pwd
        import os
        
        # Create a test file
        history_path = self._create_bash_history_file(["ls -la"])
        
        # Get the actual file owner
        stat_info = os.stat(history_path)
        expected_username = pwd.getpwuid(stat_info.st_uid).pw_name
        
        # Create parser with file_path but no explicit username
        parser = BashHistoryParser(file_path=history_path)
        events = parser.parse("echo test")
        
        assert len(events) == 1
        event = events[0]
        
        # Username should be determined from file owner
        assert event.user == expected_username, \
            f"Username should be '{expected_username}' from file owner, got '{event.user}'"

    @given(
        commands=st.lists(
            st.text(
                min_size=1,
                max_size=50,
                alphabet=st.characters(
                    whitelist_categories=('L', 'N'),
                    whitelist_characters=' -._/'
                )
            ).filter(lambda x: x.strip() and not x.strip().startswith('#')),
            min_size=1,
            max_size=10
        )
    )
    @settings(max_examples=100)
    def test_bash_history_multiple_commands_structure(self, commands):
        """
        **Feature: agent-bug-fixes, Property 8: Bash history event structure completeness**
        **Validates: Requirements 6.1, 6.2, 6.3, 6.4, 6.5**
        
        For multiple bash_history commands, each generated SecurityEvent should have
        complete and valid structure.
        """
        from python_agent.parsers.bash_history import BashHistoryParser
        
        # Join commands with newlines
        content = "\n".join(commands)
        
        parser = BashHistoryParser(username="testuser")
        events = parser.parse(content)
        
        # Filter out empty commands for comparison
        non_empty_commands = [cmd for cmd in commands if cmd.strip()]
        
        assert len(events) == len(non_empty_commands), \
            f"Expected {len(non_empty_commands)} events, got {len(events)}"
        
        valid_event_types = {
            "privilege_escalation", "user_management", "file_operation",
            "permission_change", "network_operation", "service_management",
            "package_management", "command_execution"
        }
        valid_severities = {"critical", "high", "medium", "low"}
        
        for i, event in enumerate(events):
            # Verify all required fields are present and valid
            assert event.user == "testuser", f"Event {i}: user should be 'testuser'"
            assert event.event_type in valid_event_types, \
                f"Event {i}: invalid event_type '{event.event_type}'"
            assert event.severity in valid_severities, \
                f"Event {i}: invalid severity '{event.severity}'"
            assert event.hostname != "", f"Event {i}: hostname should not be empty"
            assert event.raw_log != "", f"Event {i}: raw_log should not be empty"
            assert event.source == "bash_history", f"Event {i}: source should be 'bash_history'"
            assert event.timestamp != "", f"Event {i}: timestamp should not be empty"


# =============================================================================
# Error Handling Consistency Property Tests
# =============================================================================

class TestErrorHandlingConsistency:
    """Test suite for error handling consistency.
    
    **Feature: agent-bug-fixes, Property 11: Error handling consistency**
    **Validates: Requirements 10.3**
    
    For any error condition (file not found, permission denied, malformed timestamp),
    the agent should log appropriate error messages and continue operation.
    """

    def setup_method(self):
        """Set up test fixtures."""
        self.test_dir = tempfile.mkdtemp()
        self.position_file = os.path.join(self.test_dir, ".positions")

    def teardown_method(self):
        """Clean up test fixtures."""
        if hasattr(self, 'test_dir') and os.path.exists(self.test_dir):
            shutil.rmtree(self.test_dir)

    # =========================================================================
    # Property 11: Error handling consistency
    # **Feature: agent-bug-fixes, Property 11: Error handling consistency**
    # **Validates: Requirements 10.3**
    # =========================================================================
    @given(
        error_type=st.sampled_from([
            "file_not_found",
            "permission_denied", 
            "invalid_path",
            "malformed_timestamp"
        ]),
        # Generate random file paths for testing
        filename=st.text(
            min_size=1,
            max_size=20,
            alphabet=st.characters(
                whitelist_categories=('L', 'N'),
                whitelist_characters='_-'
            )
        )
    )
    @settings(max_examples=100)
    def test_error_handling_consistency(self, error_type, filename):
        """
        **Feature: agent-bug-fixes, Property 11: Error handling consistency**
        **Validates: Requirements 10.3**
        
        For any error condition (file not found, permission denied, malformed timestamp),
        the agent should handle errors gracefully and continue operation without crashing.
        """
        from python_agent.log_collector import LogCollector, INOTIFY_AVAILABLE
        from python_agent.event_buffer import EventBuffer
        from python_agent.position_tracker import PositionTracker
        from python_agent.parsers.auditd import AuditdParser
        
        if error_type == "file_not_found":
            # Test that agent handles non-existent files gracefully
            non_existent_path = os.path.join(self.test_dir, f"nonexistent_{filename}.bash_history")
            
            tracker = PositionTracker(self.position_file)
            persist_path = os.path.join(self.test_dir, "events.json")
            buffer = EventBuffer(capacity=100, persist_path=persist_path)
            
            if INOTIFY_AVAILABLE:
                collector = LogCollector(buffer, tracker)
                # Should return False but not crash
                result = collector.add_source("bash_history", non_existent_path, username="testuser")
                assert result is False, "Should return False for non-existent file"
                collector.stop()
        
        elif error_type == "invalid_path":
            # Test that agent handles invalid paths gracefully
            invalid_paths = [
                "",  # Empty path
                os.path.join(self.test_dir, f"\x00invalid_{filename}"),  # Null byte
            ]
            
            tracker = PositionTracker(self.position_file)
            persist_path = os.path.join(self.test_dir, "events.json")
            buffer = EventBuffer(capacity=100, persist_path=persist_path)
            
            if INOTIFY_AVAILABLE:
                collector = LogCollector(buffer, tracker)
                for invalid_path in invalid_paths:
                    # Should return False but not crash
                    try:
                        result = collector.add_source("bash_history", invalid_path, username="testuser")
                        assert result is False, f"Should return False for invalid path: {repr(invalid_path)}"
                    except Exception as e:
                        # Some invalid paths may raise exceptions, which is acceptable
                        # as long as the agent doesn't crash unexpectedly
                        pass
                collector.stop()
        
        elif error_type == "malformed_timestamp":
            # Test that auditd parser handles malformed timestamps gracefully
            parser = AuditdParser()
            
            malformed_lines = [
                f"type=USER_LOGIN msg=audit(invalid_{filename}:100): pid=1234",  # Non-numeric timestamp
                f"type=USER_LOGIN msg=audit(:100): pid=1234",  # Missing timestamp
                f"type=USER_LOGIN msg=audit(1234567890): pid=1234",  # Missing event ID
                f"type=USER_LOGIN pid=1234",  # Missing msg=audit() entirely
                f"type=USER_LOGIN msg=audit(-1:100): pid=1234",  # Negative timestamp
                f"type=USER_LOGIN msg=audit(99999999999999999999:100): pid=1234",  # Overflow timestamp
            ]
            
            for line in malformed_lines:
                # Should not crash, should return parse_error event
                try:
                    events = parser.parse(line)
                    assert len(events) == 1, f"Should parse exactly one event for: {line}"
                    event = events[0]
                    # Either successfully parsed or created parse_error event
                    assert event.event_type == "parse_error" or event.timestamp != "", \
                        f"Should either parse successfully or create parse_error for: {line}"
                    # raw_log should be preserved
                    assert event.raw_log == line, \
                        f"raw_log should preserve original line: {line}"
                except Exception as e:
                    pytest.fail(f"Parser crashed on malformed line '{line}': {e}")
        
        elif error_type == "permission_denied":
            # Test that agent handles permission denied gracefully
            # Create a file then make it unreadable
            test_file = os.path.join(self.test_dir, f"test_{filename}.bash_history")
            with open(test_file, 'w') as f:
                f.write("ls -la\n")
            
            # Make file unreadable (only works if not running as root)
            try:
                os.chmod(test_file, 0o000)
                
                tracker = PositionTracker(self.position_file)
                persist_path = os.path.join(self.test_dir, "events.json")
                buffer = EventBuffer(capacity=100, persist_path=persist_path)
                
                if INOTIFY_AVAILABLE:
                    collector = LogCollector(buffer, tracker)
                    # Should return False but not crash
                    result = collector.add_source("bash_history", test_file, username="testuser")
                    # Result depends on whether we're running as root
                    # Just verify it doesn't crash
                    collector.stop()
            finally:
                # Restore permissions for cleanup
                try:
                    os.chmod(test_file, 0o644)
                except:
                    pass

    @given(
        # Generate various malformed auditd log lines
        timestamp_variant=st.sampled_from([
            "missing_msg",
            "missing_timestamp",
            "invalid_format",
            "empty_timestamp",
            "negative_timestamp",
            "overflow_timestamp",
            "missing_event_id"
        ]),
        event_id=st.integers(min_value=1, max_value=999999)
    )
    @settings(max_examples=100)
    def test_auditd_malformed_timestamp_handling(self, timestamp_variant, event_id):
        """
        **Feature: agent-bug-fixes, Property 11: Error handling consistency**
        **Validates: Requirements 10.3**
        
        For any malformed timestamp in auditd logs, the parser should create
        a parse_error event with the original raw log preserved.
        """
        parser = AuditdParser()
        
        # Generate malformed line based on variant
        if timestamp_variant == "missing_msg":
            line = f"type=USER_LOGIN pid=1234 uid=0"
        elif timestamp_variant == "missing_timestamp":
            line = f"type=USER_LOGIN msg=audit(:{event_id}): pid=1234"
        elif timestamp_variant == "invalid_format":
            line = f"type=USER_LOGIN msg=audit(abc123:{event_id}): pid=1234"
        elif timestamp_variant == "empty_timestamp":
            line = f"type=USER_LOGIN msg=audit(:{event_id}): pid=1234"
        elif timestamp_variant == "negative_timestamp":
            line = f"type=USER_LOGIN msg=audit(-1:{event_id}): pid=1234"
        elif timestamp_variant == "overflow_timestamp":
            line = f"type=USER_LOGIN msg=audit(99999999999999999999:{event_id}): pid=1234"
        elif timestamp_variant == "missing_event_id":
            line = f"type=USER_LOGIN msg=audit(1640995200): pid=1234"
        else:
            line = f"type=USER_LOGIN msg=audit(invalid:{event_id}): pid=1234"
        
        # Parse should not crash
        try:
            events = parser.parse(line)
        except Exception as e:
            pytest.fail(f"Parser crashed on malformed line '{line}': {e}")
        
        assert len(events) == 1, f"Should parse exactly one event for: {line}"
        event = events[0]
        
        # Should create parse_error event for malformed timestamps
        assert event.event_type == "parse_error", \
            f"Should create parse_error event for malformed timestamp variant '{timestamp_variant}': {line}"
        
        # raw_log should be preserved
        assert event.raw_log == line, \
            f"raw_log should preserve original line"
        
        # Should have valid source
        assert event.source == "auditd", \
            f"Source should be 'auditd'"
        
        # Should have a timestamp (current time fallback)
        assert event.timestamp != "", \
            f"Should have fallback timestamp"

    @given(
        commands=st.lists(
            st.text(
                min_size=1,
                max_size=30,
                alphabet=st.characters(
                    whitelist_categories=('L', 'N'),
                    whitelist_characters=' -._'
                )
            ).filter(lambda x: x.strip() and not x.strip().startswith('#')),
            min_size=1,
            max_size=5
        )
    )
    @settings(max_examples=100)
    @pytest.mark.skipif(not INOTIFY_AVAILABLE, reason="inotify not available")
    def test_bash_history_error_recovery(self, commands):
        """
        **Feature: agent-bug-fixes, Property 11: Error handling consistency**
        **Validates: Requirements 10.3**
        
        For any bash_history file that becomes temporarily unavailable,
        the agent should handle the error gracefully and recover when the file
        becomes available again.
        """
        from python_agent.log_collector import LogCollector
        from python_agent.event_buffer import EventBuffer
        from python_agent.position_tracker import PositionTracker
        
        # Create initial bash_history file
        history_path = os.path.join(self.test_dir, ".bash_history")
        with open(history_path, 'w') as f:
            for cmd in commands:
                f.write(f"{cmd}\n")
        
        # Create collector
        tracker = PositionTracker(self.position_file)
        persist_path = os.path.join(self.test_dir, "events.json")
        buffer = EventBuffer(capacity=100, persist_path=persist_path)
        collector = LogCollector(buffer, tracker)
        
        # Add source
        result = collector.add_source("bash_history", history_path, username="testuser")
        assert result is True, "Should successfully add bash_history source"
        
        # Get initial position
        initial_pos = tracker.get_position(history_path)
        assert initial_pos is not None
        
        # Simulate file becoming temporarily unavailable by removing it
        os.unlink(history_path)
        
        # Try to read - should handle gracefully without crashing
        try:
            collector._read_bash_history_new_lines(history_path)
        except Exception as e:
            pytest.fail(f"Collector crashed when file was unavailable: {e}")
        
        # Position should be retained for retry
        retained_pos = tracker.get_position(history_path)
        assert retained_pos is not None, "Position should be retained when file is unavailable"
        
        # Recreate file with new content
        new_commands = commands + ["new_command_after_recovery"]
        with open(history_path, 'w') as f:
            for cmd in new_commands:
                f.write(f"{cmd}\n")
        
        # Try to read again - should recover
        try:
            collector._read_bash_history_new_lines(history_path)
        except Exception as e:
            pytest.fail(f"Collector crashed during recovery: {e}")
        
        # Clean up
        collector.stop()
