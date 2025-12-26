import os
import pwd
from typing import List, Optional

from .base import LogParser
from ..security_event import SecurityEvent, get_hostname, get_current_timestamp


class BashHistoryParser(LogParser):    
    def __init__(self, username: str = "", file_path: Optional[str] = None):
        self._explicit_username = username
        self._file_path = file_path
        self._cached_username: Optional[str] = None
    
    @property
    def username(self) -> str:
        if self._explicit_username:
            return self._explicit_username
        
        if self._cached_username is not None:
            return self._cached_username
        
        if self._file_path:
            self._cached_username = self._get_file_owner(self._file_path)
            return self._cached_username
        
        return "unknown"
    
    def set_file_path(self, file_path: str) -> None:
        self._file_path = file_path
        self._cached_username = None
    
    @staticmethod
    def _get_file_owner(file_path: str) -> str:
        try:
            stat_info = os.stat(file_path)
            uid = stat_info.st_uid
            try:
                pw_entry = pwd.getpwuid(uid)
                return pw_entry.pw_name
            except KeyError:
                return f"uid:{uid}"
        except (OSError, IOError):
            return "unknown"

    def parse(self, content: str) -> List[SecurityEvent]:
        events = []
        for line in content.splitlines():
            if self._should_skip_line(line):
                continue
            event = self._parse_history_line(line)
            events.append(event)
        return events

    def get_source_name(self) -> str:
        return "bash_history"

    def _parse_history_line(self, line: str) -> SecurityEvent:
        command = line.strip()
        
        return SecurityEvent(
            timestamp=get_current_timestamp(),
            hostname=get_hostname(),
            source=self.get_source_name(),
            event_type=self._determine_event_type(command),
            severity=self._determine_severity(command),
            user=self.username,
            command=command,
            raw_log=line
        )

    def _should_skip_line(self, line: str) -> bool:
        trimmed = line.strip()
        
        if not trimmed:
            return True
        
        if trimmed.startswith('#'):
            return True
        
        return False

    def _determine_severity(self, command: str) -> str:
        lower = command.lower()
        
        if any(pattern in lower for pattern in ["rm -rf", "mkfs", "dd if=", "> /dev/", "chmod 777"]):
            return "critical"
        
        if "passwd" in lower and "root" in lower:
            return "critical"
        
        if any(pattern in lower for pattern in ["sudo", "chmod", "chown", "useradd", "userdel", "usermod", "visudo", "iptables", "systemctl"]):
            return "high"
        
        if lower == "su" or " su " in f" {lower} " or lower.endswith(" su"):
            return "high"
        
        if any(pattern in lower for pattern in ["ssh", "scp", "rsync", "wget", "curl", "nc ", "netcat", "rm ", "mv ", "cp "]):
            return "medium"
        
        return "low"

    def _determine_event_type(self, command: str) -> str:
        lower = command.lower()
        
        space_pos = lower.find(' ')
        first_word = lower[:space_pos] if space_pos != -1 else lower
        
        if first_word in ("sudo", "su"):
            return "privilege_escalation"
        
        if first_word in ("useradd", "userdel", "usermod", "passwd", "groupadd", "groupdel"):
            return "user_management"
        
        if first_word in ("rm", "mv", "cp", "mkdir", "rmdir", "touch"):
            return "file_operation"
        
        if first_word in ("chmod", "chown", "chgrp"):
            return "permission_change"
        
        if first_word in ("ssh", "scp", "rsync", "wget", "curl", "nc", "netcat", "ping", "traceroute"):
            return "network_operation"
        
        if first_word in ("systemctl", "service", "start", "stop", "restart"):
            return "service_management"
        
        if first_word in ("apt", "apt-get", "yum", "dnf", "pacman", "pip", "npm", "gem"):
            return "package_management"
        
        return "command_execution"
