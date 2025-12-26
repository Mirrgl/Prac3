import logging
import os
import sys
import threading
import time
import errno
from typing import Dict, Optional

logger = logging.getLogger(__name__)

import inotify.adapters

from python_agent.event_buffer import EventBuffer
from python_agent.position_tracker import PositionTracker
from python_agent.parsers import (LogParser, AuditdParser, SyslogParser, AuthLogParser, BashHistoryParser)

class InotifyFlags:
    MODIFY = 0x00000002
    CLOSE_WRITE = 0x00000008
    MOVE_SELF = 0x00000800
    DELETE_SELF = 0x00000400
    ATTRIB = 0x00000004

class InotifyWrapper:    
    def __init__(self):
        self._inotify = inotify.adapters.Inotify()
        self._wd_to_path = {}
        self._path_to_wd = {}
    
    def add_watch(self, path: str, mask: int) -> int:
        try:
            if path in self._path_to_wd:
                old_wd = self._path_to_wd[path]
                self.rm_watch(old_wd)
            
            wd = self._inotify.add_watch(path, mask)
            if wd is not None and wd >= 0:
                self._wd_to_path[wd] = path
                self._path_to_wd[path] = wd
                logger.debug(f"Successfully added inotify watch for {path}, wd={wd}")
                return wd
            else:
                logger.error(f"Failed to add inotify watch for {path}: invalid watch descriptor")
                return -1
        except Exception as e:
            logger.error(f"Failed to add inotify watch for {path}: {e}")
            return -1
    
    def rm_watch(self, wd: int) -> None:
        if wd in self._wd_to_path:
            path = self._wd_to_path[wd]
            try:
                self._inotify.remove_watch(path)
                logger.debug(f"Removed inotify watch for {path}, wd={wd}")
            except Exception as e:
                logger.warning(f"Error removing inotify watch for {path}: {e}")
            
            del self._wd_to_path[wd]
            if path in self._path_to_wd:
                del self._path_to_wd[path]
    
    def close(self) -> None:
        try:
            for wd in list(self._wd_to_path.keys()):
                self.rm_watch(wd)
            
            if hasattr(self._inotify, 'close'):
                self._inotify.close()
        except Exception as e:
            logger.warning(f"Error closing inotify: {e}")
    
    def read(self, timeout: int = 100) -> list:
        events = []
        try:
            for event in self._inotify.event_gen(timeout_s=timeout/1000.0, yield_nones=False):
                if event is not None:
                    (_, type_names, path, filename) = event
                    mask = 0
                    for name in type_names:
                        if name == 'IN_MODIFY':
                            mask |= InotifyFlags.MODIFY
                        elif name == 'IN_CLOSE_WRITE':
                            mask |= InotifyFlags.CLOSE_WRITE
                        elif name == 'IN_MOVE_SELF':
                            mask |= InotifyFlags.MOVE_SELF
                        elif name == 'IN_DELETE_SELF':
                            mask |= InotifyFlags.DELETE_SELF
                        elif name == 'IN_ATTRIB':
                            mask |= InotifyFlags.ATTRIB
                    
                    full_path = os.path.join(path, filename) if filename else path
                    wd = None
                    for w, p in self._wd_to_path.items():
                        if p == full_path or p == path:
                            wd = w
                            break
                    
                    if wd is not None:
                        events.append(SimpleEvent(wd, mask))
        except Exception:
            pass
        return events

class SimpleEvent:
    def __init__(self, wd: int, mask: int):
        self.wd = wd
        self.mask = mask

class LogCollector: 
    POLL_INTERVAL = 5.0
    ROTATION_RETRY_COUNT = 10
    ROTATION_RETRY_DELAY = 0.5
    
    def __init__(self, buffer: EventBuffer, tracker: PositionTracker):   
        self._inotify: Optional[InotifyWrapper] = None
        self._watch_descriptors: Dict[int, str] = {}
        self._path_to_source: Dict[str, str] = {}
        self._parsers: Dict[str, LogParser] = {}
        self._buffer = buffer
        self._tracker = tracker
        self._running = False
        self._thread: Optional[threading.Thread] = None
        self._lock = threading.Lock()
    
    def add_source(self, source_name: str, path: str, username: str = "") -> bool:
        if not path or not isinstance(path, str):
            logger.warning(f"Invalid file path provided: {path}")
            print(f"Warning: Invalid file path provided: {path}", file=sys.stderr)
            return False
        
        try:
            normalized_path = os.path.normpath(path)
            if '\x00' in path:
                logger.warning(f"Invalid file path (contains null byte): {path}")
                print(f"Warning: Invalid file path (contains null byte): {path}", file=sys.stderr)
                return False
        except (TypeError, ValueError) as e:
            logger.warning(f"Invalid file path: {path} - {e}")
            print(f"Warning: Invalid file path: {path} - {e}", file=sys.stderr)
            return False
        
        if not os.path.exists(path):
            if source_name == "bash_history":
                logger.warning(f"bash_history file does not exist: {path} - continuing with other sources")
            else:
                logger.warning(f"File does not exist: {path}")
            print(f"Warning: File does not exist: {path}", file=sys.stderr)
            return False
        
        if not os.access(path, os.R_OK):
            if source_name == "bash_history":
                logger.warning(f"bash_history file is not readable (permission denied): {path} - continuing with other sources")
            else:
                logger.warning(f"File is not readable: {path}")
            print(f"Warning: File is not readable: {path}", file=sys.stderr)
            return False
        
        if self._inotify is None:
            try:
                self._inotify = InotifyWrapper()
            except Exception as e:
                logger.error(f"Failed to initialize inotify: {e}")
                print(f"Error: Failed to initialize inotify: {e}", file=sys.stderr)
                return False
        
        watch_flags = (
            InotifyFlags.MODIFY |
            InotifyFlags.CLOSE_WRITE |
            InotifyFlags.MOVE_SELF |
            InotifyFlags.DELETE_SELF |
            InotifyFlags.ATTRIB
        )
        
        try:
            wd = self._inotify.add_watch(path, watch_flags)
            if wd < 0:
                logger.error(f"Failed to add inotify watch for {path}: invalid watch descriptor")
                print(f"Error: Failed to add inotify watch for {path}", file=sys.stderr)
                return False
        except PermissionError as e:
            logger.warning(f"Permission denied adding watch for {path}: {e}")
            print(f"Warning: Permission denied adding watch for {path}: {e}", file=sys.stderr)
            return False
        except Exception as e:
            logger.error(f"Failed to add watch for {path}: {e}")
            print(f"Error: Failed to add watch for {path}: {e}", file=sys.stderr)
            return False
        
        with self._lock:
            self._watch_descriptors[wd] = path
            self._path_to_source[path] = source_name
            
            if source_name not in self._parsers:
                parser = self._create_parser(source_name, username, file_path=path)
                if parser:
                    self._parsers[source_name] = parser
                else:
                    logger.warning(f"Unknown source type: {source_name}")
                    print(f"Warning: Unknown source type: {source_name}", file=sys.stderr)
                    self._inotify.rm_watch(wd)
                    return False
        
        try:
            current_inode = PositionTracker.get_current_inode(path)
            
            if source_name == "bash_history":
                line_count = self._count_lines(path)
                self._tracker.set_position(path, line_count, current_inode, is_line_based=True)
                self._tracker.save()
                logger.info(f"Started bash_history monitoring: path={path}, initial_position=line {line_count}, inode={current_inode}")
                logger.debug(f"bash_history monitoring details: path={path}, line_count={line_count}, inode={current_inode}, is_line_based=True")
            elif not self._tracker.has_position(path):
                try:
                    file_size = os.path.getsize(path)
                except OSError as e:
                    logger.warning(f"Cannot get file size for {path}: {e}, using 0")
                    file_size = 0
                self._tracker.set_position(path, file_size, current_inode, is_line_based=False)
                self._tracker.save()
                logger.info(f"Added source {source_name} for {path} with initial position at byte {file_size}")
                logger.debug(f"Source monitoring details: source={source_name}, path={path}, offset={file_size}, inode={current_inode}")
            else:
                self._tracker.check_inode_changed(path)
                existing_pos = self._tracker.get_position(path)
                logger.info(f"Added source {source_name} for {path} with existing position")
                if existing_pos:
                    logger.debug(f"Existing position details: source={source_name}, path={path}, offset={existing_pos.offset}, inode={existing_pos.inode}")
        except Exception as e:
            logger.warning(f"Error initializing position for {path}: {e}")
            logger.debug(f"Position initialization error details: source={source_name}, path={path}, error_type={type(e).__name__}, error={e}")
            print(f"Warning: Error initializing position for {path}: {e}", file=sys.stderr)
        
        logger.info(f"Successfully added source {source_name} for {path}")
        return True
    
    def start(self) -> None:
        if self._running:
            return
        
        if self._inotify is None:
            print("Warning: No sources added, cannot start monitoring", file=sys.stderr)
            return
        
        self._running = True
        self._thread = threading.Thread(target=self._monitor_loop, daemon=True)
        self._thread.start()
    
    def stop(self) -> None:
        if not self._running:
            return
        
        self._running = False
        
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=2.0)
            self._thread = None
    
    def is_running(self) -> bool:
        return self._running
    
    def get_source_count(self) -> int:
        with self._lock:
            return len(self._path_to_source)
    
    def _monitor_loop(self) -> None:
        last_poll_time = time.monotonic()
        consecutive_errors = 0
        max_backoff = 5.0
        
        while self._running:
            try:
                events = self._inotify.read(timeout=100)
                
                consecutive_errors = 0
                
                for event in events:
                    with self._lock:
                        path = self._watch_descriptors.get(event.wd)
                    
                    if path is None:
                        continue
                    
                    if event.mask & (InotifyFlags.MODIFY | InotifyFlags.CLOSE_WRITE):
                        self._handle_file_modified(path)
                    
                    if event.mask & (InotifyFlags.MOVE_SELF | InotifyFlags.DELETE_SELF):
                        self._handle_file_rotated(event.wd, path)
                    
                    if event.mask & InotifyFlags.ATTRIB:
                        self._handle_attrib_change(path)
                
                current_time = time.monotonic()
                if current_time - last_poll_time >= self.POLL_INTERVAL:
                    self._poll_all_files()
                    last_poll_time = current_time
                    
            except Exception as e:
                consecutive_errors += 1
                backoff = min(0.1 * (2 ** consecutive_errors), max_backoff)
                
                logger.warning(f"Error in monitor loop (attempt {consecutive_errors}): {e}")
                logger.debug(f"Monitor loop error details: attempt={consecutive_errors}, error_type={type(e).__name__}, error={e}, backoff={backoff}s")
                print(f"Warning: Error in monitor loop: {e}", file=sys.stderr)
                
                time.sleep(backoff)
    
    def _handle_file_modified(self, path: str) -> None:
        with self._lock:
            source_name = self._path_to_source.get(path)
        
        if source_name is None:
            return
        
        is_bash_history = source_name == "bash_history"
        
        if is_bash_history:
            self._read_bash_history_new_lines(path)
            return
        
        pos = self._tracker.get_position(path)
        current_inode = PositionTracker.get_current_inode(path)
        
        if current_inode == 0:
            logger.debug(f"File temporarily unavailable, retaining position: {path}")
            return
        
        if pos is not None and pos.inode != 0 and current_inode != 0:
            if pos.inode != current_inode:
                logger.info(f"Inode changed for {path}, handling rotation")
                self._readd_watch(path)
                self._tracker.set_position(path, 0, current_inode, is_line_based=False)
                self._tracker.save()
        
        self._read_new_content(path)
    
    def _handle_file_rotated(self, wd: int, path: str) -> None:
        if self._inotify is not None:
            self._inotify.rm_watch(wd)
        
        with self._lock:
            if wd in self._watch_descriptors:
                del self._watch_descriptors[wd]
            source_name = self._path_to_source.get(path)
        
        is_bash_history = source_name == "bash_history"
        
        logger.info(f"File rotated: {path}, waiting for new file")
        
        time.sleep(0.1)
        
        for retry in range(self.ROTATION_RETRY_COUNT):
            if not self._running:
                return
            
            if os.path.exists(path):
                new_wd = self._readd_watch(path)
                if new_wd >= 0:
                    current_inode = PositionTracker.get_current_inode(path)
                    
                    if is_bash_history:
                        line_count = self._count_lines(path)
                        self._tracker.set_position(path, line_count, current_inode, is_line_based=True)
                        logger.info(f"bash_history rotated, set position to line {line_count}")
                    else:
                        self._tracker.set_position(path, 0, current_inode, is_line_based=False)
                        logger.info(f"File rotated, reset position to 0: {path}")
                    
                    self._tracker.save()
                    return
            
            time.sleep(self.ROTATION_RETRY_DELAY)
        
        logger.warning(f"Could not re-add watch for rotated file after {self.ROTATION_RETRY_COUNT} retries: {path}")
        print(f"Warning: Could not re-add watch for rotated file: {path}", file=sys.stderr)
    
    def _handle_attrib_change(self, path: str) -> None:
        with self._lock:
            source_name = self._path_to_source.get(path)
        
        if source_name is None or source_name == "bash_history":
            return
        
        try:
            file_size = os.path.getsize(path)
        except OSError:
            return
        
        pos = self._tracker.get_position(path)
        if pos is not None and file_size < pos.offset:
            self._tracker.set_position(path, 0, pos.inode, is_line_based=False)
            self._tracker.save()
    
    def _read_new_content(self, path: str) -> None:
        pos = self._tracker.get_position(path)
        if pos is None:
            return
        
        try:
            with open(path, 'rb') as f:
                f.seek(0, 2)
                file_size = f.tell()
                
                if file_size <= pos.offset:
                    return
                
                f.seek(pos.offset)
                content = f.read()
                new_offset = f.tell()
        except FileNotFoundError:
            logger.debug(f"File not found, retaining position: {path}")
            return
        except PermissionError as e:
            logger.warning(f"Permission denied reading file {path}: {e}")
            return
        except (IOError, OSError) as e:
            logger.warning(f"Error reading file {path}: {e}")
            print(f"Warning: Error reading file {path}: {e}", file=sys.stderr)
            return
        
        content_str = content.decode('utf-8')
        
        with self._lock:
            source_name = self._path_to_source.get(path)
            if source_name is None:
                return
            parser = self._parsers.get(source_name)
        
        if parser is None:
            logger.warning(f"No parser for source: {source_name}")
            print(f"Warning: No parser for source: {source_name}", file=sys.stderr)
            return

        try:
            events = parser.parse(content_str)
            for event in events:
                self._buffer.push(event)
        except Exception as e:
            logger.warning(f"Error parsing content from {path}: {e}")
            print(f"Warning: Error parsing content from {path}: {e}", file=sys.stderr)
        
        current_inode = PositionTracker.get_current_inode(path)
        self._tracker.set_position(path, new_offset, current_inode, is_line_based=False)
        self._tracker.save()
    
    def _read_bash_history_new_lines(self, path: str) -> None:
        try:
            with open(path, 'r', encoding='utf-8', errors='replace') as f:
                all_lines = f.readlines()
        except FileNotFoundError:
            logger.warning(f"bash_history file not found: {path} - retaining position for retry")
            return
        except PermissionError as e:
            logger.warning(f"Permission denied reading bash_history {path}: {e} - continuing with other sources")
            print(f"Warning: Permission denied reading bash_history {path}: {e}", file=sys.stderr)
            return
        except IsADirectoryError:
            logger.warning(f"bash_history path is a directory, not a file: {path}")
            print(f"Warning: bash_history path is a directory: {path}", file=sys.stderr)
            return
        except OSError as e:
            if e.errno == errno.ENOENT:
                logger.warning(f"bash_history file not found: {path} - retaining position for retry")
                return
            elif e.errno == errno.EACCES:
                logger.warning(f"Permission denied reading bash_history {path}: {e}")
                print(f"Warning: Permission denied reading bash_history {path}: {e}", file=sys.stderr)
                return
            elif e.errno in (errno.EIO, errno.EBUSY, errno.EAGAIN, errno.EWOULDBLOCK):
                logger.warning(f"Temporary I/O error reading bash_history {path}: {e} - will retry")
                return
            else:
                logger.warning(f"I/O error reading bash_history {path}: {e} - attempting to re-establish monitoring")
                print(f"Warning: I/O error reading bash_history {path}: {e}", file=sys.stderr)
                return
        except (IOError, UnicodeDecodeError) as e:
            logger.warning(f"Error reading bash_history {path}: {e}")
            print(f"Warning: Error reading bash_history {path}: {e}", file=sys.stderr)
            return
        
        pos = self._tracker.get_position(path)
        current_inode = PositionTracker.get_current_inode(path)
        current_line_count = len(all_lines)
        
        if pos is not None and pos.inode != 0 and current_inode != 0:
            if pos.inode != current_inode:
                logger.info(f"bash_history inode changed for {path}, setting position to line {current_line_count}")
                self._tracker.set_position(path, current_line_count, current_inode, is_line_based=True)
                self._tracker.save()
                return
        
        last_line_count = pos.offset if pos else 0
        
        if current_line_count <= last_line_count:
            if current_line_count < last_line_count:
                logger.info(f"bash_history truncated for {path}, updating position from {last_line_count} to {current_line_count}")
                self._tracker.set_position(path, current_line_count, current_inode, is_line_based=True)
                self._tracker.save()
            return
        
        new_lines = all_lines[last_line_count:current_line_count]
        new_content = ''.join(new_lines)
        
        logger.info(f"bash_history modified: {path} - detected {len(new_lines)} new lines (position {last_line_count} -> {current_line_count})")
        logger.debug(f"bash_history modification details: path={path}, previous_lines={last_line_count}, current_lines={current_line_count}, new_lines={len(new_lines)}")
        
        with self._lock:
            parser = self._parsers.get("bash_history")
        
        if parser is None:
            logger.warning("No parser for bash_history")
            print("Warning: No parser for bash_history", file=sys.stderr)
            return
        
        try:
            events = parser.parse(new_content)
            for event in events:
                self._buffer.push(event)
            logger.debug(f"Processed {len(events)} events from bash_history {path}")
        except Exception as e:
            logger.warning(f"Error parsing bash_history content from {path}: {e}")
            print(f"Warning: Error parsing bash_history content from {path}: {e}", file=sys.stderr)
        
        self._tracker.set_position(path, current_line_count, current_inode, is_line_based=True)
        self._tracker.save()
    
    def _poll_all_files(self) -> None:
        with self._lock:
            paths = list(self._watch_descriptors.values())
            path_to_source = dict(self._path_to_source)
        
        for path in paths:
            source_name = path_to_source.get(path)
            if source_name is None:
                continue
            
            is_bash_history = source_name == "bash_history"
            
            if is_bash_history:
                self._read_bash_history_new_lines(path)
                continue
            
            try:
                stat_info = os.stat(path)
            except FileNotFoundError:
                logger.debug(f"File not found during poll, retaining position: {path}")
                continue
            except PermissionError:
                logger.debug(f"Permission denied during poll, retaining position: {path}")
                continue
            except OSError as e:
                logger.debug(f"Cannot stat file during poll {path}: {e}")
                continue
            
            pos = self._tracker.get_position(path)
            if pos is None:
                continue
            
            if pos.inode != 0 and stat_info.st_ino != pos.inode:
                logger.info(f"Inode changed during poll for {path}, resetting position")
                if is_bash_history:
                    line_count = self._count_lines(path)
                    self._tracker.set_position(path, line_count, stat_info.st_ino, is_line_based=True)
                else:
                    self._tracker.set_position(path, 0, stat_info.st_ino, is_line_based=False)
                self._tracker.save()
                if stat_info.st_size > 0:
                    if is_bash_history:
                        self._read_bash_history_new_lines(path)
                    else:
                        self._read_new_content(path)
                self._readd_watch(path)
                continue
            
            if stat_info.st_size > pos.offset:
                self._read_new_content(path)
    
    def _readd_watch(self, path: str) -> int:
        if self._inotify is None:
            return -1
        
        watch_flags = (
            InotifyFlags.MODIFY |
            InotifyFlags.CLOSE_WRITE |
            InotifyFlags.MOVE_SELF |
            InotifyFlags.DELETE_SELF |
            InotifyFlags.ATTRIB
        )
        
        try:
            wd = self._inotify.add_watch(path, watch_flags)
            with self._lock:
                self._watch_descriptors[wd] = path
            logger.debug(f"Re-added watch for {path}, wd={wd}")
            return wd
        except PermissionError as e:
            logger.warning(f"Permission denied re-adding watch for {path}: {e}")
            print(f"Warning: Permission denied re-adding watch for {path}: {e}", file=sys.stderr)
            return -1
        except Exception as e:
            logger.warning(f"Failed to re-add watch for {path}: {e}")
            print(f"Warning: Failed to re-add watch for {path}: {e}", file=sys.stderr)
            return -1
    
    def _create_parser(self, source_name: str, username: str = "", file_path: str = "") -> Optional[LogParser]:
        if source_name == "auditd":
            return AuditdParser()
        elif source_name == "syslog":
            return SyslogParser()
        elif source_name == "auth_log":
            return AuthLogParser()
        elif source_name == "bash_history":
            return BashHistoryParser(username if username else "", file_path if file_path else None)
        
        return None
    
    def _count_lines(self, path: str) -> int:
        try:
            with open(path, 'r', encoding='utf-8', errors='replace') as f:
                return sum(1 for _ in f)
        except FileNotFoundError:
            logger.debug(f"File not found for line count: {path}")
            return 0
        except PermissionError as e:
            logger.warning(f"Permission denied counting lines in {path}: {e}")
            return 0
        except IsADirectoryError:
            logger.warning(f"Cannot count lines - path is a directory: {path}")
            return 0
        except OSError as e:
            if e.errno == errno.ENOENT:
                logger.debug(f"File not found for line count: {path}")
            elif e.errno == errno.EACCES:
                logger.warning(f"Permission denied counting lines in {path}: {e}")
            elif e.errno in (errno.EIO, errno.EBUSY, errno.EAGAIN, errno.EWOULDBLOCK):
                logger.warning(f"Temporary I/O error counting lines in {path}: {e} - will retry")
            else:
                logger.warning(f"I/O error counting lines in {path}: {e}")
            return 0
        except (IOError, UnicodeDecodeError) as e:
            logger.warning(f"Error counting lines in {path}: {e}")
            return 0
    
    def __del__(self):
        self.stop()
        if self._inotify is not None:
            self._inotify.close()
