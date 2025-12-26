import logging
import re
from datetime import datetime, timezone
from typing import List

from .base import LogParser
from ..security_event import SecurityEvent, get_hostname, get_current_timestamp

logger = logging.getLogger(__name__)


class AuditdParser(LogParser):

    EVENT_TYPE_MAP = {
        "USER_LOGIN": "user_login",
        "USER_AUTH": "user_login",
        "USER_LOGOUT": "user_logout",
        "USER_END": "user_logout",
        "USER_START": "user_session",
        "USER_ACCT": "user_session",
        "SYSCALL": "syscall",
        "EXECVE": "command_execution",
        "PATH": "file_access",
        "CWD": "directory_change",
        "PROCTITLE": "process_title",
        "USER_CMD": "user_command",
        "CRED_ACQ": "credential_change",
        "CRED_DISP": "credential_change",
        "CRED_REFR": "credential_change",
        "ADD_USER": "user_management",
        "DEL_USER": "user_management",
        "ADD_GROUP": "group_management",
        "DEL_GROUP": "group_management",
        "ANOM_PROMISCUOUS": "network_anomaly",
        "AVC": "selinux_denial",
        "CONFIG_CHANGE": "config_change",
    }

    CRITICAL_TYPES = {"AVC", "ANOM_PROMISCUOUS", "ANOM_ABEND", "ANOM_LINK", "ANOM_EXEC"}

    HIGH_TYPES = {"USER_LOGIN", "USER_AUTH", "ADD_USER", "DEL_USER", "USER_MGMT", "USER_CHAUTHTOK", "CONFIG_CHANGE"}

    MEDIUM_TYPES = {"EXECVE", "USER_CMD", "CRED_ACQ", "CRED_DISP", "USER_START", "USER_END"}

    def parse(self, content: str) -> List[SecurityEvent]:
        events = []
        for line in content.splitlines():
            if not line.strip():
                continue
            event = self._parse_audit_line(line)
            events.append(event)
        return events

    def get_source_name(self) -> str:
        return "auditd"

    def _parse_audit_line(self, line: str) -> SecurityEvent:
        audit_type = self._extract_field(line, "type")
        if not audit_type:
            return self._create_parse_error_event(line, "Missing 'type' field")

        timestamp = self._extract_timestamp(line)
        if not timestamp:
            return self._create_parse_error_event(line, "Failed to extract or parse timestamp")

        event_type = self._determine_event_type(audit_type)
        severity = self._determine_severity(audit_type)

        user = self._extract_user(line)

        process = self._extract_process(line)

        command = self._extract_command(line)

        return SecurityEvent(
            timestamp=timestamp,
            hostname=get_hostname(),
            source=self.get_source_name(),
            event_type=event_type,
            severity=severity,
            user=user,
            process=process,
            command=command,
            raw_log=line
        )

    def _extract_field(self, line: str, field: str) -> str:
        pattern = f"{field}="
        pos = line.find(pattern)
        if pos == -1:
            return ""

        pos += len(pattern)
        if pos >= len(line):
            return ""

        if line[pos] == '"':
            end_quote = line.find('"', pos + 1)
            if end_quote != -1:
                return line[pos:end_quote + 1]

        end_pos = line.find(' ', pos)
        if end_pos == -1:
            end_pos = len(line)

        return line[pos:end_pos]

    def _extract_timestamp(self, line: str) -> str:
        match = re.search(r'msg=audit\((\d+(?:\.\d+)?):\d+\)', line)
        if not match:
            logger.debug(f"Failed to extract timestamp from auditd line - no msg=audit() pattern found: {line[:100]}...")
            return ""

        timestamp_str = match.group(1)
        try:
            unix_time = float(timestamp_str)
            
            if unix_time < 0 or unix_time > 4102444800:
                logger.warning(f"Timestamp out of valid range: {timestamp_str} in line: {line[:100]}...")
                return ""
            
            dt = datetime.fromtimestamp(unix_time, tz=timezone.utc)
            iso_timestamp = dt.strftime('%Y-%m-%dT%H:%M:%SZ')
            logger.debug(f"Successfully parsed timestamp {timestamp_str} -> {iso_timestamp}")
            return iso_timestamp
        except ValueError as e:
            logger.warning(f"Failed to parse timestamp value '{timestamp_str}': {e} - raw log: {line[:100]}...")
            return ""
        except OSError as e:
            logger.warning(f"OS error converting timestamp '{timestamp_str}': {e} - raw log: {line[:100]}...")
            return ""
        except OverflowError as e:
            logger.warning(f"Timestamp overflow for '{timestamp_str}': {e} - raw log: {line[:100]}...")
            return ""

    def _determine_event_type(self, audit_type: str) -> str:
        if audit_type in self.EVENT_TYPE_MAP:
            return self.EVENT_TYPE_MAP[audit_type]
        return audit_type.lower()

    def _determine_severity(self, audit_type: str) -> str:
        if audit_type in self.CRITICAL_TYPES:
            return "critical"
        if audit_type in self.HIGH_TYPES:
            return "high"
        if audit_type in self.MEDIUM_TYPES:
            return "medium"
        return "low"

    def _extract_user(self, line: str) -> str:
        acct = self._extract_field(line, "acct")
        if acct:
            return self._strip_quotes(acct)

        auid = self._extract_field(line, "auid")
        if auid and auid != "4294967295":
            return auid

        uid = self._extract_field(line, "uid")
        if uid:
            return uid

        return ""

    def _extract_process(self, line: str) -> str:
        exe = self._extract_field(line, "exe")
        if exe:
            return self._strip_quotes(exe)

        comm = self._extract_field(line, "comm")
        if comm:
            return self._strip_quotes(comm)

        return ""

    def _extract_command(self, line: str) -> str:
        cmd = self._extract_field(line, "cmd")
        if cmd:
            return self._strip_quotes(cmd)

        proctitle = self._extract_field(line, "proctitle")
        if proctitle:
            return proctitle

        return ""

    def _strip_quotes(self, value: str) -> str:
        if len(value) >= 2 and value[0] == '"' and value[-1] == '"':
            return value[1:-1]
        return value

    def _create_parse_error_event(self, line: str, error_reason: str = "") -> SecurityEvent:
        if error_reason:
            logger.warning(f"Creating parse_error event: {error_reason} - raw log: {line[:200]}...")
        else:
            logger.warning(f"Creating parse_error event for malformed auditd line: {line[:200]}...")
        
        return SecurityEvent(
            timestamp=get_current_timestamp(), 
            hostname=get_hostname(),
            source=self.get_source_name(),
            event_type="parse_error",
            severity="low",
            raw_log=line
        )
