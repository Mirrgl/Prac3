__version__ = "1.0.0"

from .security_event import SecurityEvent, get_hostname, get_current_timestamp
from .config_manager import (
    ServerConfig,
    LoggingConfig,
    AgentConfig,
    ConfigManager,
    VALID_SOURCES
)

__all__ = [
    'SecurityEvent',
    'get_hostname',
    'get_current_timestamp',
    'ServerConfig',
    'LoggingConfig',
    'AgentConfig',
    'ConfigManager',
    'VALID_SOURCES',
]
