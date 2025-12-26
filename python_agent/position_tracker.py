from dataclasses import dataclass
from typing import Dict, Optional
import json
import logging
import os
import sys

logger = logging.getLogger(__name__)


@dataclass
class FilePosition:
    path: str
    offset: int
    inode: int
    is_line_based: bool = False
    
    def to_dict(self) -> dict:
        return {
            'offset': self.offset,
            'inode': self.inode,
            'is_line_based': self.is_line_based
        }
    
    @classmethod
    def from_dict(cls, path: str, data: dict) -> 'FilePosition':
        try:
            offset = int(data.get('offset', 0))
            inode = int(data.get('inode', 0))
            is_line_based = bool(data.get('is_line_based', False))
        except (TypeError, ValueError):
            offset = 0
            inode = 0
            is_line_based = False
        
        return cls(
            path=path,
            offset=offset,
            inode=inode,
            is_line_based=is_line_based
        )


class PositionTracker:    
    def __init__(self, state_path: str):
        self._positions: Dict[str, FilePosition] = {}
        self._state_path = state_path
        self._save_error_logged = False
    
    def set_position(self, path: str, offset: int, inode: int, is_line_based: bool = False) -> None:
        self._positions[path] = FilePosition(path=path, offset=offset, inode=inode, is_line_based=is_line_based)
    
    def get_position(self, path: str) -> Optional[FilePosition]:
        return self._positions.get(path)
    
    def has_position(self, path: str) -> bool:
        return path in self._positions
    
    @property
    def state_path(self) -> str:
        return self._state_path

    def save(self) -> bool:
        if not self._state_path:
            return False
        
        positions_dict = {}
        for path, pos in self._positions.items():
            positions_dict[path] = pos.to_dict()
        
        try:
            dir_path = os.path.dirname(self._state_path)
            if dir_path and not os.path.exists(dir_path):
                os.makedirs(dir_path, exist_ok=True)
            
            temp_path = self._state_path + '.tmp'
            with open(temp_path, 'w') as f:
                json.dump(positions_dict, f, indent=2)
            
            os.replace(temp_path, self._state_path)
            
            self._save_error_logged = False
            return True
            
        except (IOError, OSError, PermissionError) as e:
            if not self._save_error_logged:
                logger.warning(f"Cannot save positions to {self._state_path}: {e}")
                print(f"Warning: Cannot save positions to {self._state_path}: {e}", file=sys.stderr)
                self._save_error_logged = True
            
            temp_path = self._state_path + '.tmp'
            try:
                if os.path.exists(temp_path):
                    os.remove(temp_path)
            except OSError:
                pass
            
            return False
    
    def load(self) -> bool:
        if not self._state_path:
            return False
        
        if not os.path.exists(self._state_path):
            return False
        
        try:
            with open(self._state_path, 'r') as f:
                content = f.read()
            
            if not content.strip():
                logger.warning(f"Position file is empty: {self._state_path}")
                print(f"Warning: Position file is empty: {self._state_path}, starting fresh", file=sys.stderr)
                return False
            
            positions_dict = json.loads(content)
            
            if not isinstance(positions_dict, dict):
                logger.warning(f"Position file has invalid format (not a dict): {self._state_path}")
                print(f"Warning: Position file corrupted: {self._state_path}, starting fresh", file=sys.stderr)
                return False
            
            loaded_count = 0
            for path, pos_data in positions_dict.items():
                if not isinstance(path, str):
                    logger.warning(f"Skipping invalid path in position file: {path}")
                    continue
                    
                if isinstance(pos_data, dict):
                    try:
                        self._positions[path] = FilePosition.from_dict(path, pos_data)
                        loaded_count += 1
                    except Exception as e:
                        logger.warning(f"Skipping corrupted position entry for {path}: {e}")
                else:
                    logger.warning(f"Skipping invalid position data for {path}")
            
            logger.debug(f"Loaded {loaded_count} positions from {self._state_path}")
            return loaded_count > 0
            
        except json.JSONDecodeError as e:
            logger.warning(f"Position file corrupted (JSON error): {self._state_path}: {e}")
            print(f"Warning: Position file corrupted: {self._state_path}, starting fresh", file=sys.stderr)
            self._positions.clear()
            return False
            
        except (IOError, OSError, PermissionError) as e:
            logger.warning(f"Cannot read position file {self._state_path}: {e}")
            print(f"Warning: Cannot read position file {self._state_path}: {e}, starting fresh", file=sys.stderr)
            return False

    @staticmethod
    def get_current_inode(path: str) -> int:
        try:
            stat_info = os.stat(path)
            return stat_info.st_ino
        except (OSError, IOError) as e:
            logger.debug(f"Cannot get inode for {path}: {e}")
            return 0
    
    def check_inode_changed(self, path: str) -> bool:
        if not self.has_position(path):
            return False
        
        stored_pos = self.get_position(path)
        if stored_pos is None:
            return False
        
        current_inode = self.get_current_inode(path)
        
        if current_inode == 0:
            logger.debug(f"File temporarily unavailable, retaining position: {path}")
            return False
        
        if stored_pos.inode == 0:
            self.set_position(path, stored_pos.offset, current_inode, stored_pos.is_line_based)
            return False
        
        if stored_pos.inode != current_inode:
            logger.info(f"Inode changed for {path} (was {stored_pos.inode}, now {current_inode}), resetting position")
            if stored_pos.is_line_based:
                try:
                    with open(path, 'r', encoding='utf-8', errors='replace') as f:
                        line_count = sum(1 for _ in f)
                    self.set_position(path, line_count, current_inode, is_line_based=True)
                except (IOError, OSError) as e:
                    logger.warning(f"Error counting lines after inode change for {path}: {e}")
                    self.set_position(path, 0, current_inode, is_line_based=True)
            else:
                self.set_position(path, 0, current_inode, is_line_based=False)
            return True
        
        return False
    
    def clear(self) -> None:
        self._positions.clear()
    
    def get_all_paths(self) -> list:
        return list(self._positions.keys())
