import os
import sys
import signal
import threading
import time
from typing import Optional

from python_agent.config_manager import ConfigManager
from python_agent.event_buffer import EventBuffer
from python_agent.position_tracker import PositionTracker
from python_agent.log_collector import LogCollector
from python_agent.sender import Sender


class SIEMAgent:
    DEFAULT_BUFFER_CAPACITY = 10000
    DEFAULT_STATE_DIR = "/var/lib/siem-agent"
    DEFAULT_LOG_FILE = "/var/log/siem-agent.log"
    
    _instance: Optional['SIEMAgent'] = None
    
    def __init__(self, config_path: str):
        self._config_path = config_path
        self._config_manager = ConfigManager()
        self._buffer: Optional[EventBuffer] = None
        self._tracker: Optional[PositionTracker] = None
        self._collector: Optional[LogCollector] = None
        self._sender: Optional[Sender] = None
        self._running = False
        self._reload_requested = False
        self._sender_thread: Optional[threading.Thread] = None
        self._lock = threading.Lock()
        
        SIEMAgent._instance = self
    
    def initialize(self) -> bool:
        if not self._config_manager.load_from_file(self._config_path):
            print(f"SIEMAgent: Failed to load configuration from {self._config_path}", 
                  file=sys.stderr)
            return False
        
        is_valid, error_msg = self._config_manager.validate()
        if not is_valid:
            print(f"SIEMAgent: Configuration validation failed: {error_msg}", 
                  file=sys.stderr)
            return False
        
        cfg = self._config_manager.config
        
        state_dir = self._get_state_dir()
        buffer_path = os.path.join(state_dir, "events.json")
        position_path = os.path.join(state_dir, "positions.json")
        
        try:
            self._buffer = EventBuffer(self.DEFAULT_BUFFER_CAPACITY, buffer_path)
            self._buffer.load_from_disk()
        except Exception as e:
            print(f"SIEMAgent: Failed to initialize EventBuffer: {e}", file=sys.stderr)
            return False
        
        try:
            self._tracker = PositionTracker(position_path)
            self._tracker.load()
        except Exception as e:
            print(f"SIEMAgent: Failed to initialize PositionTracker: {e}", file=sys.stderr)
            return False

        try:
            self._collector = LogCollector(self._buffer, self._tracker)
        except Exception as e:
            print(f"SIEMAgent: Failed to initialize LogCollector: {e}", file=sys.stderr)
            return False
        
        for source in cfg.logging.sources:
            path = self._get_source_path(source)
            username = self._get_username() if source == "bash_history" else ""
            
            if not self._collector.add_source(source, path, username):
                print(f"SIEMAgent: Warning - failed to add source {source} at {path}", 
                      file=sys.stderr)
        
        try:
            self._sender = Sender(
                cfg.server.host, 
                cfg.server.port, 
                cfg.logging.agent_id
            )
        except Exception as e:
            print(f"SIEMAgent: Failed to initialize Sender: {e}", file=sys.stderr)
            return False
        
        print("SIEMAgent: Initialized successfully")
        print(f"  Agent ID: {cfg.logging.agent_id}")
        print(f"  Server: {cfg.server.host}:{cfg.server.port}")
        print(f"  Send interval: {cfg.logging.send_interval}s")
        print(f"  Batch size: {cfg.logging.batch_size}")
        
        return True
    
    def run(self) -> None:
        if self._running:
            print("SIEMAgent: Already running", file=sys.stderr)
            return
        
        self._running = True
        
        if self._collector:
            self._collector.start()
        
        self._sender_thread = threading.Thread(target=self._sender_loop, daemon=True)
        self._sender_thread.start()
        
        print("SIEMAgent: Running...")
        
        while self._running:
            if self._reload_requested:
                self._reload_requested = False
                self.reload_config()
            time.sleep(0.1)
        
        print("SIEMAgent: Shutting down...")
    
    def stop(self) -> None:
        if not self._running:
            return
        
        self._running = False
        
        if self._collector:
            self._collector.stop()
        
        if self._sender_thread and self._sender_thread.is_alive():
            self._sender_thread.join(timeout=5.0)
        
        self._flush_events()
        
        if self._buffer:
            self._buffer.persist_to_disk()
        if self._tracker:
            self._tracker.save()
        
        if self._sender:
            self._sender.disconnect()
        
        print("SIEMAgent: Stopped")
    
    def get_preserved_file_descriptors(self) -> list:
        fds = []
        
        if self._collector is not None:
            inotify_wrapper = getattr(self._collector, '_inotify', None)
            if inotify_wrapper is not None:
                inotify_obj = getattr(inotify_wrapper, '_inotify', None)
                if inotify_obj is not None:
                    if hasattr(inotify_obj, '_inotify_fd'):
                        fds.append(inotify_obj._inotify_fd)
                    elif hasattr(inotify_obj, 'fileno'):
                        fds.append(inotify_obj)
        
        if self._sender is not None:
            sock = getattr(self._sender, '_socket', None)
            if sock is not None:
                fds.append(sock)
        
        return fds

    def reload_config(self) -> None:
        print("SIEMAgent: Reloading configuration...")
        
        if not self._config_manager.reload():
            print("SIEMAgent: Failed to reload configuration", file=sys.stderr)
            return
        
        is_valid, error_msg = self._config_manager.validate()
        if not is_valid:
            print(f"SIEMAgent: Configuration validation failed: {error_msg}", 
                  file=sys.stderr)
            return
        
        cfg = self._config_manager.config
        
        if self._sender:
            self._sender.disconnect()
            self._sender = Sender(
                cfg.server.host,
                cfg.server.port,
                cfg.logging.agent_id
            )
        
        print("SIEMAgent: Configuration reloaded")

    def _sender_loop(self) -> None:
        cfg = self._config_manager.config
        send_interval_s = cfg.logging.send_interval
        batch_size = cfg.logging.batch_size
        
        initial_reconnect_interval_s = 5
        max_reconnect_interval_s = 60
        current_reconnect_interval_s = initial_reconnect_interval_s
        
        if self._sender and not self._sender.connect():
            print("SIEMAgent: Initial connection failed, will retry...", file=sys.stderr)
        else:
            current_reconnect_interval_s = initial_reconnect_interval_s
        
        last_send_time = time.monotonic()
        last_reconnect_time = time.monotonic()
        
        while self._running:
            now = time.monotonic()
            
            if self._sender and not self._sender.is_connected():
                if now - last_reconnect_time >= current_reconnect_interval_s:
                    print("SIEMAgent: Attempting to reconnect to server...")
                    
                    if self._sender.connect():
                        print("SIEMAgent: Reconnected to server successfully")
                        current_reconnect_interval_s = initial_reconnect_interval_s
                    else:
                        current_reconnect_interval_s = min(
                            current_reconnect_interval_s * 2,
                            max_reconnect_interval_s
                        )
                        print(f"SIEMAgent: Reconnection failed, next attempt in "
                              f"{current_reconnect_interval_s}s", file=sys.stderr)
                    
                    last_reconnect_time = now
            
            if now - last_send_time >= send_interval_s:
                if self._buffer and not self._buffer.empty():
                    events = self._buffer.pop(batch_size)
                    
                    if events:
                        if self._sender and self._sender.send_batch(events):
                            print(f"SIEMAgent: Sent batch of {len(events)} events")
                            current_reconnect_interval_s = initial_reconnect_interval_s
                        else:
                            print(f"SIEMAgent: Batch send failed, retaining "
                                  f"{len(events)} events for retry", file=sys.stderr)
                            for event in events:
                                self._buffer.push(event)
                
                last_send_time = now
            
            time.sleep(0.1)
    
    def _flush_events(self) -> None:
        if not self._buffer or not self._sender:
            return
        
        cfg = self._config_manager.config
        batch_size = cfg.logging.batch_size
        
        while not self._buffer.empty():
            events = self._buffer.pop(batch_size)
            
            if events:
                if not self._sender.send_batch(events):
                    for event in events:
                        self._buffer.push(event)
                    print(f"SIEMAgent: Failed to flush events, {self._buffer.size()} events will be persisted", file=sys.stderr)
                    break
    
    def _get_state_dir(self) -> str:
        state_dir = self.DEFAULT_STATE_DIR
        
        if os.path.exists(state_dir):
            if os.access(state_dir, os.W_OK):
                return state_dir
        else:
            try:
                os.makedirs(state_dir, mode=0o755, exist_ok=True)
                return state_dir
            except (OSError, PermissionError):
                pass
        
        print("SIEMAgent: Warning - using current directory for state files", file=sys.stderr)
        return "."
    
    def _get_source_path(self, source_name: str) -> str:
        if source_name == "auditd":
            return "/var/log/audit/audit.log"
        elif source_name == "syslog":
            return "/var/log/syslog"
        elif source_name == "auth_log":
            return "/var/log/auth.log"
        elif source_name == "bash_history":
            sudo_user = os.environ.get("SUDO_USER")
            if sudo_user:
                return f"/home/{sudo_user}/.bash_history"
            
            home = os.environ.get("HOME")
            if home:
                return os.path.join(home, ".bash_history")
            
            return "/root/.bash_history"
        
        return ""
    
    def _get_username(self) -> str:
        sudo_user = os.environ.get("SUDO_USER")
        if sudo_user:
            return sudo_user
        
        user = os.environ.get("USER")
        if user:
            return user
        
        return "root"

    def setup_signal_handlers(self) -> None:
        signal.signal(signal.SIGTERM, self._handle_sigterm)
        signal.signal(signal.SIGHUP, self._handle_sighup)
        signal.signal(signal.SIGPIPE, signal.SIG_IGN)
    
    @staticmethod
    def _handle_sigterm(signum: int, frame) -> None:
        sys.exit(0)
    
    @staticmethod
    def _handle_sighup(signum: int, frame) -> None:
        if SIEMAgent._instance:
            SIEMAgent._instance._reload_requested = True
    
    @property
    def is_running(self) -> bool:
        return self._running
    
    @classmethod
    def get_instance(cls) -> Optional['SIEMAgent']:
        return cls._instance
