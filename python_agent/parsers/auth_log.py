import re

from .syslog import SyslogParser
from ..security_event import SecurityEvent, get_hostname, get_current_timestamp


class AuthLogParser(SyslogParser):
    def get_source_name(self) -> str:
        return "auth_log"

    def _parse_syslog_line(self, line: str) -> SecurityEvent:
        event = super()._parse_syslog_line(line)
        
        user = self._extract_auth_user(line)
        
        event = SecurityEvent(
            timestamp=event.timestamp,
            hostname=event.hostname,
            source=self.get_source_name(),
            event_type=event.event_type,
            severity=event.severity,
            user=user,
            process=event.process,
            command=event.command,
            raw_log=event.raw_log
        )
        
        return event

    def _extract_auth_user(self, line: str) -> str:
        match = re.search(r'session opened for user (\S+)', line)
        if match:
            return match.group(1)
        
        match = re.search(r'session closed for user (\S+)', line)
        if match:
            return match.group(1)
        
        match = re.search(r'for user (\S+)', line)
        if match:
            return match.group(1)
        
        match = re.search(r'for (\S+) from', line)
        if match:
            return match.group(1)
        
        match = re.search(r'user=(\S+)', line)
        if match:
            return match.group(1)
        
        match = re.search(r'USER=(\S+)', line)
        if match:
            return match.group(1)
        
        match = re.search(r'^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}[^\s]*\s+\S+\s+\S+\[\d+\]:\s+(\S+)\s+:', line)
        if match:
            return match.group(1)
        
        match = re.search(r'Accepted \S+ for (\S+)', line)
        if match:
            return match.group(1)
        
        match = re.search(r'Failed \S+ for (\S+)', line)
        if match:
            user = match.group(1)
            if user == "invalid":
                match = re.search(r'Failed \S+ for invalid user (\S+)', line)
                if match:
                    return match.group(1)
            return user
        
        return ""

    def _create_parse_error_event(self, line: str) -> SecurityEvent:
        return SecurityEvent(
            timestamp=get_current_timestamp(),
            hostname=get_hostname(),
            source=self.get_source_name(),
            event_type="parse_error",
            severity="low",
            raw_log=line
        )
