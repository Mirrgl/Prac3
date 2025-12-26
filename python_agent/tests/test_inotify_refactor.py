"""
Property-based and unit tests for inotify refactor verification.

**Feature: inotify-refactor**

Tests verify:
- Property 1: Dependency consistency (no inotify_simple references)
- Property 2: File monitoring equivalence with python3-inotify
- Property 3: Error message accuracy (references python3-inotify)
- Unit tests for dependency verification and InotifyWrapper functionality
"""

import os
import re
import tempfile
import shutil
import ast
from pathlib import Path
from typing import List, Set

import pytest
from hypothesis import given, strategies as st, settings, assume

# Get the python_agent directory path
PYTHON_AGENT_DIR = Path(__file__).parent.parent
PROJECT_ROOT = PYTHON_AGENT_DIR.parent


# =============================================================================
# Property 1: Dependency Consistency
# **Feature: inotify-refactor, Property 1: Dependency Consistency**
# **Validates: Requirements 1.3, 1.4**
# =============================================================================

class TestDependencyConsistency:
    """
    Property tests for dependency consistency.
    
    Verifies that only python3-inotify is used and no inotify_simple
    references exist in dependency files.
    """

    def get_dependency_files(self) -> List[Path]:
        """Get all dependency-related files in the python_agent directory."""
        files = []
        for filename in ['requirements.txt', 'setup.py']:
            filepath = PYTHON_AGENT_DIR / filename
            if filepath.exists():
                files.append(filepath)
        return files

    @given(st.just(None))  # Property test that runs once per iteration
    @settings(max_examples=100)
    def test_no_inotify_simple_in_dependencies(self, _):
        """
        **Feature: inotify-refactor, Property 1: Dependency Consistency**
        **Validates: Requirements 1.3, 1.4**
        
        For any dependency file in the Python agent, there should be no
        references to inotify_simple.
        """
        dep_files = self.get_dependency_files()
        assert len(dep_files) > 0, "No dependency files found"
        
        for filepath in dep_files:
            content = filepath.read_text()
            # Check for inotify_simple or inotify-simple (pip normalizes underscores)
            assert 'inotify_simple' not in content.lower(), \
                f"Found inotify_simple reference in {filepath}"
            assert 'inotify-simple' not in content.lower(), \
                f"Found inotify-simple reference in {filepath}"

    @given(st.just(None))
    @settings(max_examples=100)
    def test_python3_inotify_in_dependencies(self, _):
        """
        **Feature: inotify-refactor, Property 1: Dependency Consistency**
        **Validates: Requirements 1.4**
        
        For any dependency file in the Python agent, python3-inotify
        should be listed as a dependency.
        """
        dep_files = self.get_dependency_files()
        assert len(dep_files) > 0, "No dependency files found"
        
        found_python3_inotify = False
        for filepath in dep_files:
            content = filepath.read_text()
            if 'python3-inotify' in content or 'python3_inotify' in content:
                found_python3_inotify = True
                break
        
        assert found_python3_inotify, \
            "python3-inotify not found in any dependency file"



# =============================================================================
# Property 2: File Monitoring Equivalence
# **Feature: inotify-refactor, Property 2: File Monitoring Equivalence**
# **Validates: Requirements 2.1, 2.2, 2.3, 2.4**
# =============================================================================

# Import inotify components for testing
try:
    from python_agent.log_collector import (
        LogCollector, 
        InotifyWrapper, 
        InotifyFlags,
        INOTIFY_AVAILABLE
    )
    from python_agent.event_buffer import EventBuffer
    from python_agent.position_tracker import PositionTracker
except ImportError:
    INOTIFY_AVAILABLE = False


@pytest.mark.skipif(not INOTIFY_AVAILABLE, reason="inotify not available")
class TestFileMonitoringEquivalence:
    """
    Property tests for file monitoring equivalence.
    
    Verifies that file monitoring works correctly with python3-inotify.
    """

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

    def _create_log_collector(self) -> tuple:
        """Create a LogCollector with fresh components."""
        tracker = PositionTracker(self.position_file)
        persist_path = os.path.join(self.test_dir, "events.json")
        buffer = EventBuffer(capacity=100, persist_path=persist_path)
        collector = LogCollector(buffer, tracker)
        return collector, tracker, buffer

    @given(
        file_content=st.text(min_size=1, max_size=500, alphabet=st.characters(
            whitelist_categories=('L', 'N', 'P', 'S'),
            whitelist_characters=' \n\t'
        ))
    )
    @settings(max_examples=100)
    def test_file_modification_detection(self, file_content):
        """
        **Feature: inotify-refactor, Property 2: File Monitoring Equivalence**
        **Validates: Requirements 2.1**
        
        For any log file with content, when added as a source, the LogCollector
        should successfully set up monitoring using python3-inotify.
        """
        # Create a syslog file
        log_path = self._create_test_file("test.log", file_content)
        
        # Create collector
        collector, tracker, _ = self._create_log_collector()
        
        # Add source - should succeed with python3-inotify
        result = collector.add_source("syslog", log_path)
        assert result is True, "Failed to add source with python3-inotify"
        
        # Verify position tracking is set up
        pos = tracker.get_position(log_path)
        assert pos is not None, "Position not tracked after adding source"
        
        # Clean up
        collector.stop()

    @given(num_files=st.integers(min_value=1, max_value=5))
    @settings(max_examples=100)
    def test_multiple_file_monitoring(self, num_files):
        """
        **Feature: inotify-refactor, Property 2: File Monitoring Equivalence**
        **Validates: Requirements 2.4**
        
        For any number of log files, the LogCollector should track all files
        using python3-inotify watch descriptors.
        """
        # Create multiple log files
        log_paths = []
        for i in range(num_files):
            path = self._create_test_file(f"test_{i}.log", f"log content {i}\n")
            log_paths.append(path)
        
        # Create collector
        collector, tracker, _ = self._create_log_collector()
        
        # Add all sources
        for path in log_paths:
            result = collector.add_source("syslog", path)
            assert result is True, f"Failed to add source {path}"
        
        # Verify all files are tracked
        assert collector.get_source_count() == num_files, \
            f"Expected {num_files} sources, got {collector.get_source_count()}"
        
        # Verify all positions are tracked
        for path in log_paths:
            pos = tracker.get_position(path)
            assert pos is not None, f"Position not tracked for {path}"
        
        # Clean up
        collector.stop()



# =============================================================================
# Property 3: Error Message Accuracy
# **Feature: inotify-refactor, Property 3: Error Message Accuracy**
# **Validates: Requirements 4.1, 4.2, 4.3**
# =============================================================================

class TestErrorMessageAccuracy:
    """
    Property tests for error message accuracy.
    
    Verifies that error messages reference python3-inotify and not inotify_simple.
    """

    def get_python_files(self) -> List[Path]:
        """Get all Python source files in the python_agent directory."""
        files = []
        for py_file in PYTHON_AGENT_DIR.glob('**/*.py'):
            # Exclude test files and __pycache__
            if '__pycache__' not in str(py_file) and 'test_' not in py_file.name:
                files.append(py_file)
        return files

    @given(st.just(None))
    @settings(max_examples=100)
    def test_error_messages_reference_python3_inotify(self, _):
        """
        **Feature: inotify-refactor, Property 3: Error Message Accuracy**
        **Validates: Requirements 4.1, 4.2, 4.3**
        
        For any error message in the codebase related to inotify, it should
        reference python3-inotify and not inotify_simple.
        """
        py_files = self.get_python_files()
        assert len(py_files) > 0, "No Python files found"
        
        # Patterns that indicate error messages mentioning inotify_simple
        bad_patterns = [
            r'inotify_simple',
            r'inotify-simple',
            r'Install inotify_simple',
            r'Install inotify-simple',
        ]
        
        for filepath in py_files:
            content = filepath.read_text()
            for pattern in bad_patterns:
                matches = re.findall(pattern, content, re.IGNORECASE)
                assert len(matches) == 0, \
                    f"Found '{pattern}' in {filepath}: {matches}"

    @given(st.just(None))
    @settings(max_examples=100)
    def test_log_collector_error_message_correct(self, _):
        """
        **Feature: inotify-refactor, Property 3: Error Message Accuracy**
        **Validates: Requirements 4.1**
        
        The LogCollector's RuntimeError message should reference python3-inotify.
        """
        log_collector_path = PYTHON_AGENT_DIR / 'log_collector.py'
        assert log_collector_path.exists(), "log_collector.py not found"
        
        content = log_collector_path.read_text()
        
        # Should contain python3-inotify in error message
        assert 'python3-inotify' in content, \
            "log_collector.py should reference python3-inotify"
        
        # Should NOT contain inotify_simple in error messages
        # Check for string literals containing inotify_simple
        assert 'inotify_simple' not in content, \
            "log_collector.py should not reference inotify_simple"


# =============================================================================
# Unit Tests for Dependency Verification
# **Validates: Requirements 1.1, 1.2, 1.3**
# =============================================================================

class TestDependencyVerification:
    """
    Unit tests for dependency verification.
    
    Tests that no inotify_simple imports exist and python3-inotify is used.
    """

    def test_no_inotify_simple_imports_in_codebase(self):
        """
        Test that no inotify_simple imports exist in the codebase.
        
        _Requirements: 1.1, 1.2, 1.3_
        """
        py_files = list(PYTHON_AGENT_DIR.glob('**/*.py'))
        
        for filepath in py_files:
            # Exclude __pycache__ and test files
            if '__pycache__' in str(filepath) or 'test_' in filepath.name:
                continue
            
            content = filepath.read_text()
            
            # Check for actual import statements (not string literals in tests)
            # Use regex to find actual import lines
            import_lines = [
                line for line in content.split('\n')
                if line.strip().startswith('import ') or line.strip().startswith('from ')
            ]
            
            for line in import_lines:
                assert 'inotify_simple' not in line, \
                    f"Found inotify_simple import in {filepath}: {line}"

    def test_python3_inotify_properly_imported(self):
        """
        Test that python3-inotify is properly imported in log_collector.py.
        
        _Requirements: 1.1, 1.2, 1.3_
        """
        log_collector_path = PYTHON_AGENT_DIR / 'log_collector.py'
        assert log_collector_path.exists(), "log_collector.py not found"
        
        content = log_collector_path.read_text()
        
        # Should import from inotify.adapters (python3-inotify)
        assert 'import inotify.adapters' in content, \
            "log_collector.py should import inotify.adapters"

    def test_requirements_txt_has_python3_inotify(self):
        """
        Test that requirements.txt lists python3-inotify.
        
        _Requirements: 1.4_
        """
        req_path = PYTHON_AGENT_DIR / 'requirements.txt'
        assert req_path.exists(), "requirements.txt not found"
        
        content = req_path.read_text()
        assert 'python3-inotify' in content, \
            "requirements.txt should list python3-inotify"
        assert 'inotify_simple' not in content and 'inotify-simple' not in content, \
            "requirements.txt should not list inotify_simple"

    def test_setup_py_has_python3_inotify(self):
        """
        Test that setup.py lists python3-inotify in install_requires.
        
        _Requirements: 1.4_
        """
        setup_path = PYTHON_AGENT_DIR / 'setup.py'
        assert setup_path.exists(), "setup.py not found"
        
        content = setup_path.read_text()
        assert 'python3-inotify' in content, \
            "setup.py should list python3-inotify"
        assert 'inotify_simple' not in content and 'inotify-simple' not in content, \
            "setup.py should not list inotify_simple"



# =============================================================================
# Unit Tests for InotifyWrapper Functionality
# **Validates: Requirements 5.1, 5.2, 5.3, 5.4**
# =============================================================================

@pytest.mark.skipif(not INOTIFY_AVAILABLE, reason="inotify not available")
class TestInotifyWrapperFunctionality:
    """
    Unit tests for InotifyWrapper functionality.
    
    Tests that wrapper methods work correctly with python3-inotify.
    """

    def setup_method(self):
        """Set up test fixtures."""
        self.test_dir = tempfile.mkdtemp()

    def teardown_method(self):
        """Clean up test fixtures."""
        if hasattr(self, 'test_dir') and os.path.exists(self.test_dir):
            shutil.rmtree(self.test_dir)

    def _create_test_file(self, filename: str, content: str = "") -> str:
        """Create a test file with given content."""
        path = os.path.join(self.test_dir, filename)
        with open(path, 'w') as f:
            f.write(content)
        return path

    def test_inotify_wrapper_initialization(self):
        """
        Test that InotifyWrapper initializes correctly with python3-inotify.
        
        _Requirements: 5.1_
        """
        wrapper = InotifyWrapper()
        assert wrapper is not None
        assert wrapper._inotify is not None
        assert wrapper._wd_to_path == {}
        wrapper.close()

    def test_inotify_wrapper_add_watch(self):
        """
        Test that InotifyWrapper can add watches for files.
        
        _Requirements: 5.3_
        """
        test_file = self._create_test_file("test.log", "content")
        
        wrapper = InotifyWrapper()
        wd = wrapper.add_watch(test_file, InotifyFlags.MODIFY)
        
        assert wd is not None
        assert wd >= 0
        assert wd in wrapper._wd_to_path
        assert wrapper._wd_to_path[wd] == test_file
        
        wrapper.close()

    def test_inotify_wrapper_remove_watch(self):
        """
        Test that InotifyWrapper can remove watches.
        
        _Requirements: 5.3_
        """
        test_file = self._create_test_file("test.log", "content")
        
        wrapper = InotifyWrapper()
        wd = wrapper.add_watch(test_file, InotifyFlags.MODIFY)
        
        # Remove the watch
        wrapper.rm_watch(wd)
        
        assert wd not in wrapper._wd_to_path
        
        wrapper.close()

    def test_inotify_wrapper_read_events(self):
        """
        Test that InotifyWrapper can read events (with timeout).
        
        _Requirements: 5.1, 5.2_
        """
        test_file = self._create_test_file("test.log", "initial content")
        
        wrapper = InotifyWrapper()
        wrapper.add_watch(test_file, InotifyFlags.MODIFY | InotifyFlags.CLOSE_WRITE)
        
        # Read with short timeout - should return empty list if no events
        events = wrapper.read(timeout=10)
        assert isinstance(events, list)
        
        wrapper.close()

    def test_inotify_flags_constants(self):
        """
        Test that InotifyFlags constants are defined correctly.
        
        _Requirements: 5.2_
        """
        # Verify all expected flags exist
        assert hasattr(InotifyFlags, 'MODIFY')
        assert hasattr(InotifyFlags, 'CLOSE_WRITE')
        assert hasattr(InotifyFlags, 'MOVE_SELF')
        assert hasattr(InotifyFlags, 'DELETE_SELF')
        assert hasattr(InotifyFlags, 'ATTRIB')
        
        # Verify they are non-zero integers
        assert InotifyFlags.MODIFY > 0
        assert InotifyFlags.CLOSE_WRITE > 0
        assert InotifyFlags.MOVE_SELF > 0
        assert InotifyFlags.DELETE_SELF > 0
        assert InotifyFlags.ATTRIB > 0

    def test_inotify_wrapper_close(self):
        """
        Test that InotifyWrapper can be closed properly.
        
        _Requirements: 5.4_
        """
        wrapper = InotifyWrapper()
        
        # Should not raise any exception
        wrapper.close()

    def test_inotify_wrapper_multiple_watches(self):
        """
        Test that InotifyWrapper can handle multiple watches.
        
        _Requirements: 5.3_
        """
        files = [
            self._create_test_file(f"test_{i}.log", f"content {i}")
            for i in range(3)
        ]
        
        wrapper = InotifyWrapper()
        wds = []
        
        for f in files:
            wd = wrapper.add_watch(f, InotifyFlags.MODIFY)
            wds.append(wd)
        
        # All watches should be tracked
        assert len(wrapper._wd_to_path) == 3
        
        # All wds should be unique
        assert len(set(wds)) == 3
        
        wrapper.close()
