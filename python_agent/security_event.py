from dataclasses import dataclass, asdict
from datetime import datetime, timezone
import socket
import json


@dataclass
class SecurityEvent:
    timestamp: str
    hostname: str
    source: str
    event_type: str
    severity: str
    user: str = ""
    process: str = ""
    command: str = ""
    raw_log: str = ""

    def to_dict(self) -> dict:
        return asdict(self)

    def to_json(self) -> str:
        return json.dumps(self.to_dict())

    @classmethod
    def from_dict(cls, data: dict) -> 'SecurityEvent':
        return cls(
            timestamp=data.get('timestamp', ''),
            hostname=data.get('hostname', ''),
            source=data.get('source', ''),
            event_type=data.get('event_type', ''),
            severity=data.get('severity', ''),
            user=data.get('user', ''),
            process=data.get('process', ''),
            command=data.get('command', ''),
            raw_log=data.get('raw_log', '')
        )

    @classmethod
    def from_json(cls, json_str: str) -> 'SecurityEvent':
        return cls.from_dict(json.loads(json_str))

def get_hostname() -> str:
    try:
        return socket.gethostname()
    except Exception:
        return "unknown"

def get_current_timestamp() -> str:
    return datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
