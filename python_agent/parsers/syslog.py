from datetime import datetime
from typing import List

from .base import LogParser
from ..security_event import SecurityEvent, get_hostname, get_current_timestamp


class SyslogParser(LogParser):
    MONTHS = {"Jan": 1, "Feb": 2, "Mar": 3, "Apr": 4, "May": 5, "Jun": 6, "Jul": 7, "Aug": 8, "Sep": 9, "Oct": 10, "Nov": 11, "Dec": 12}

    def parse(self, content: str) -> List[SecurityEvent]:
        events = []
        for line in content.splitlines():
            if not line.strip():
                continue
            event = self._parse_syslog_line(line)
            events.append(event)
        return events


    def get_source_name(self) -> str:
        return "syslog"


    def _parse_syslog_line(self, line: str) -> SecurityEvent:
        timestamp_end = line.find(' ')
        if timestamp_end == -1 or timestamp_end < 19:
            return self._create_parse_error_event(line)
        
        timestamp = line[:timestamp_end]
        if len(timestamp) >= 19:
            timestamp = timestamp[:19] + "Z"
        else:
            timestamp = get_current_timestamp()
        
        hostname_start = timestamp_end + 1
        hostname_end = line.find(' ', hostname_start)
        if hostname_end == -1:
            return self._create_parse_error_event(line)
        hostname = line[hostname_start:hostname_end]
        
        process_start = hostname_end + 1
        colon_pos = line.find(':', process_start)
        if colon_pos == -1:
            return self._create_parse_error_event(line)
        
        process_field = line[process_start:colon_pos]
        
        bracket_pos = process_field.find('[')
        if bracket_pos != -1:
            process = process_field[:bracket_pos]
        else:
            process = process_field
        
        message = ""
        if colon_pos + 2 < len(line):
            message = line[colon_pos + 2:]
        
        event_type = self._determine_event_type(process, message)
        severity = self._determine_severity(line)
        
        user = self._extract_user(message)
        
        return SecurityEvent(
            timestamp=timestamp,
            hostname=hostname,
            source=self.get_source_name(),
            event_type=event_type,
            severity=severity,
            user=user,
            process=process,
            raw_log=line
        )


    def _determine_severity(self, line: str) -> str:
        lower = line.lower()
        
        if any(word in lower for word in ["critical", "emergency", "alert", "fatal"]):
            return "critical"
        
        if any(word in lower for word in ["error", "failed", "failure", "denied", "invalid"]):
            return "high"
        
        if any(word in lower for word in ["warning", "accepted", "session opened", "session closed"]):
            return "medium"
        
        return "low"

    def _determine_event_type(self, process: str, message: str) -> str:
        lower_process = process.lower()
        lower_message = message.lower()
        
        if lower_process == "sshd":
            if "accepted" in lower_message:
                return "ssh_login_success"
            if "failed" in lower_message:
                return "ssh_login_failure"
            if "disconnect" in lower_message:
                return "ssh_disconnect"
            return "ssh_event"
        
        if lower_process == "sudo":
            return "sudo_command"
        
        if "pam" in lower_process:
            if "session opened" in lower_message:
                return "session_start"
            if "session closed" in lower_message:
                return "session_end"
            return "pam_event"
        
        if lower_process in ("cron", "crond"):
            return "cron_event"
        
        if lower_process == "kernel":
            return "kernel_event"
        
        if "systemd" in lower_process:
            return "systemd_event"
        
        return f"syslog_{lower_process}"

    def _extract_user(self, message: str) -> str:
        user_pos = message.find("for ")
        if user_pos != -1:
            user_start = user_pos + 4
            user_end = len(message)
            for i, char in enumerate(message[user_start:], user_start):
                if char in " \t\n":
                    user_end = i
                    break
            return message[user_start:user_end]
        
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
