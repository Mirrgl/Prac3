from abc import ABC, abstractmethod
from typing import List, TYPE_CHECKING

if TYPE_CHECKING:
    from ..security_event import SecurityEvent


class LogParser(ABC):
    @abstractmethod
    def parse(self, content: str) -> List["SecurityEvent"]:
        pass

    @abstractmethod
    def get_source_name(self) -> str:
       pass
