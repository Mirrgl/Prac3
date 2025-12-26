import socket
import json
import time
from typing import List, Optional

from python_agent.security_event import SecurityEvent, get_current_timestamp
from python_agent.message_framing import MessageFraming


class Sender:
    MAX_RETRIES = 3
    INITIAL_BACKOFF_MS = 1000
    MAX_BACKOFF_MS = 60000
    SOCKET_TIMEOUT = 30.0
    
    def __init__(self, host: str, port: int, agent_id: str):
        self._host = host
        self._port = port
        self._agent_id = agent_id
        self._socket: Optional[socket.socket] = None
        self._connected = False
    
    def connect(self) -> bool:
        if self._connected and self._socket is not None:
            return True
        
        if self._port < 1 or self._port > 65535:
            return False
        
        if not self._host:
            return False
        
        try:
            self._socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            self._socket.settimeout(self.SOCKET_TIMEOUT)
            
            self._socket.setsockopt(socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1)
            
            self._socket.connect((self._host, self._port))
            self._connected = True
            return True
            
        except (socket.error, socket.timeout, OSError) as e:
            self._cleanup_socket()
            return False
    
    def disconnect(self) -> None:
        self._cleanup_socket()
    
    def _cleanup_socket(self) -> None:
        if self._socket is not None:
            try:
                self._socket.close()
            except Exception:
                pass
            self._socket = None
        self._connected = False
    
    def is_connected(self) -> bool:
        if not self._connected or self._socket is None:
            return False
        
        try:
            self._socket.setblocking(False)
            try:
                data = self._socket.recv(1, socket.MSG_PEEK)
                if data == b'':
                    self._cleanup_socket()
                    return False
            except BlockingIOError:
                pass
            except (socket.error, OSError):
                self._cleanup_socket()
                return False
            finally:
                if self._socket is not None:
                    self._socket.setblocking(True)
                    self._socket.settimeout(self.SOCKET_TIMEOUT)
            return True
        except Exception:
            self._cleanup_socket()
            return False
    
    def _calculate_backoff(self, attempt: int) -> int:
        backoff = self.INITIAL_BACKOFF_MS * (1 << attempt)
        return min(backoff, self.MAX_BACKOFF_MS)
    
    def _attempt_reconnect(self) -> bool:
        self._cleanup_socket()
        
        for attempt in range(self.MAX_RETRIES):
            if attempt > 0:
                backoff_ms = self._calculate_backoff(attempt - 1)
                time.sleep(backoff_ms / 1000.0)
            
            if self.connect():
                return True
        
        return False
    
    def _send_raw(self, data: bytes) -> bool:
        if not self._connected or self._socket is None:
            return False
        
        try:
            total_sent = 0
            while total_sent < len(data):
                sent = self._socket.send(data[total_sent:])
                if sent == 0:
                    self._cleanup_socket()
                    return False
                total_sent += sent
            return True
        except (socket.error, socket.timeout, OSError):
            self._cleanup_socket()
            return False
    
    def format_batch_message(self, events: List[SecurityEvent]) -> str:
        return json.dumps({
            "agent_id": self._agent_id,
            "timestamp": get_current_timestamp(),
            "events": [e.to_dict() for e in events]
        })
    
    def _send_with_retry(self, message: str, max_retries: int = None) -> bool:
        if max_retries is None:
            max_retries = self.MAX_RETRIES
        
        try:
            framed_message = MessageFraming.frame_message(message)
        except ValueError:
            return False
        
        for attempt in range(max_retries):
            if not self._connected:
                if not self._attempt_reconnect():
                    continue
            
            if self._send_raw(framed_message):
                return True
            
            if attempt < max_retries - 1:
                backoff_ms = self._calculate_backoff(attempt)
                time.sleep(backoff_ms / 1000.0)
        
        return False
    
    def send_batch(self, events: List[SecurityEvent]) -> bool:
        if not events:
            return True
        
        message = self.format_batch_message(events)
        return self._send_with_retry(message)
