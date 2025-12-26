from collections import deque
from threading import Lock
from typing import List
import json
import os

from python_agent.security_event import SecurityEvent


class EventBuffer:
    def __init__(self, capacity: int, persist_path: str):
        self._buffer: deque = deque(maxlen=capacity)
        self._capacity = capacity
        self._persist_path = persist_path
        self._spill_path = persist_path + ".spill"
        self._lock = Lock()
    
    def push(self, event: SecurityEvent) -> None:
        with self._lock:
            if len(self._buffer) >= self._capacity:
                oldest = self._buffer.popleft()
                self._spill_to_disk(oldest)
            self._buffer.append(event)
    
    def pop(self, count: int) -> List[SecurityEvent]:
        with self._lock:
            result = []
            for _ in range(min(count, len(self._buffer))):
                result.append(self._buffer.popleft())
            return result
    
    def size(self) -> int:
        with self._lock:
            return len(self._buffer)
    
    def empty(self) -> bool:
        with self._lock:
            return len(self._buffer) == 0
    
    @property
    def capacity(self) -> int:
        return self._capacity
    
    def persist_to_disk(self) -> None:
        with self._lock:
            events_data = [event.to_dict() for event in self._buffer]
            with open(self._persist_path, 'w') as f:
                json.dump(events_data, f)
    
    def load_from_disk(self) -> None:
        with self._lock:
            self._buffer.clear()
            if os.path.exists(self._spill_path):
                try:
                    with open(self._spill_path, 'r') as f:
                        for line in f:
                            line = line.strip()
                            if line:
                                event_data = json.loads(line)
                                event = SecurityEvent.from_dict(event_data)
                                if len(self._buffer) < self._capacity:
                                    self._buffer.append(event)
                    os.remove(self._spill_path)
                except (json.JSONDecodeError, IOError):
                    pass
            
            if os.path.exists(self._persist_path):
                try:
                    with open(self._persist_path, 'r') as f:
                        events_data = json.load(f)
                    for event_data in events_data:
                        event = SecurityEvent.from_dict(event_data)
                        if len(self._buffer) < self._capacity:
                            self._buffer.append(event)
                except (json.JSONDecodeError, IOError):
                    pass
    
    def _spill_to_disk(self, event: SecurityEvent) -> None:
        with open(self._spill_path, 'a') as f:
            f.write(event.to_json() + '\n')
