from dataclasses import dataclass, field
from typing import List, Tuple
import yaml

VALID_SOURCES = frozenset(['auditd', 'syslog', 'auth_log', 'bash_history'])

@dataclass
class ServerConfig:
    host: str = ""
    port: int = 0
    
    def __eq__(self, other: object) -> bool:
        if not isinstance(other, ServerConfig):
            return NotImplemented
        return self.host == other.host and self.port == other.port

@dataclass
class LoggingConfig:
    agent_id: str = ""
    sources: List[str] = field(default_factory=list)
    send_interval: int = 30
    batch_size: int = 100
    
    def __eq__(self, other: object) -> bool:
        if not isinstance(other, LoggingConfig):
            return NotImplemented
        return (
            self.agent_id == other.agent_id and
            self.sources == other.sources and
            self.send_interval == other.send_interval and
            self.batch_size == other.batch_size
        )

@dataclass
class AgentConfig:
    server: ServerConfig = field(default_factory=ServerConfig)
    logging: LoggingConfig = field(default_factory=LoggingConfig)
    
    def __eq__(self, other: object) -> bool:
        if not isinstance(other, AgentConfig):
            return NotImplemented
        return self.server == other.server and self.logging == other.logging


class ConfigManager:
    def __init__(self):
        self._config = AgentConfig()
        self._config_path = ""
        self._loaded = False
    
    def load_from_file(self, path: str) -> bool:
        try:
            with open(path, 'r', encoding='utf-8') as f:
                content = f.read()
            self._config_path = path
            return self.load_from_string(content)
        except (IOError, OSError):
            return False
    
    def load_from_string(self, content: str) -> bool:
        try:
            data = yaml.safe_load(content)
            if data is None:
                data = {}
            self._parse_config(data)
            self._loaded = True
            return True
        except yaml.YAMLError:
            return False
    
    def _parse_config(self, data: dict) -> None:
        self._config = AgentConfig()
        
        if not isinstance(data, dict):
            return
        
        server_data = data.get('server', {})
        if isinstance(server_data, dict):
            self._config.server.host = str(server_data.get('host', ''))
            port_val = server_data.get('port', 0)
            try:
                self._config.server.port = int(port_val)
            except (ValueError, TypeError):
                self._config.server.port = 0
        
        logging_data = data.get('logging', {})
        if isinstance(logging_data, dict):
            self._config.logging.agent_id = str(logging_data.get('agent_id', ''))
            
            sources = logging_data.get('sources', [])
            if isinstance(sources, list):
                self._config.logging.sources = [str(s) for s in sources]
            else:
                self._config.logging.sources = []
            
            try:
                self._config.logging.send_interval = int(logging_data.get('send_interval', 30))
            except (ValueError, TypeError):
                self._config.logging.send_interval = 30
            
            try:
                self._config.logging.batch_size = int(logging_data.get('batch_size', 100))
            except (ValueError, TypeError):
                self._config.logging.batch_size = 100
    
    @property
    def config(self) -> AgentConfig:
        return self._config
    
    @property
    def loaded(self) -> bool:
        return self._loaded
    
    def reload(self) -> bool:
        if not self._config_path:
            return False
        return self.load_from_file(self._config_path)
    
    def to_yaml(self) -> str:
        data = {
            'server': {
                'host': self._config.server.host,
                'port': self._config.server.port
            },
            'logging': {
                'agent_id': self._config.logging.agent_id,
                'sources': self._config.logging.sources,
                'send_interval': self._config.logging.send_interval,
                'batch_size': self._config.logging.batch_size
            }
        }
        return yaml.dump(data, default_flow_style=False, sort_keys=False)
    
    def validate(self) -> Tuple[bool, str]:
        if not self._config.server.host:
            return False, "Missing required field: server.host"
        
        if self._config.server.port <= 0 or self._config.server.port > 65535:
            return False, "Invalid port range: port must be between 1 and 65535"
        
        if not self._config.logging.agent_id:
            return False, "Missing required field: logging.agent_id"
        
        if not self._config.logging.sources:
            return False, "Missing required field: logging.sources (must have at least one source)"
        
        for source in self._config.logging.sources:
            if source not in VALID_SOURCES:
                return False, f"Invalid source: {source} (valid sources: auditd, syslog, auth_log, bash_history)"
        
        return True, ""
    
    def is_valid(self) -> bool:
        valid, _ = self.validate()
        return valid
