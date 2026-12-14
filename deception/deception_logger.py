"""Phase 5: 기만 로거 (CL-08, 학습 데이터용)"""

import asyncio
import json
import time
from pathlib import Path
from typing import Optional, Dict, Any
from dataclasses import asdict

from .config import get_deception_config
from .models import DeceptionLogEntry, ThreatType, DeceptionPattern


class DeceptionLogger:
    """
    기만 실행 로그 기록기 (JSONL 형식)
    
    기능:
    - 기만 실행 시점 로그 기록
    - 로그 로테이션 (파일 크기/개수 제한)
    - 비동기 쓰기 (성능 영향 최소화)
    - 학습 데이터셋 생성용 포맷
    """
    
    def __init__(self, config = None):
        from .config import get_deception_config, DeceptionConfig
        self.config = config or get_deception_config()
        self.logger_config = self.config.deception.logger
        
        self.enabled = self.logger_config.enabled
        self.log_path = Path(self.logger_config.path)
        self.max_file_mb = self.logger_config.max_file_mb
        self.rotate_count = self.logger_config.rotate_count
        
        # 비동기 큐
        self.queue: asyncio.Queue = asyncio.Queue(maxsize=1000)
        self.writer_task: Optional[asyncio.Task] = None
        self.running = False
        
        # 현재 파일 핸들
        self._file_handle = None
        self._current_size = 0
        self._file_index = 0
        
        # 통계
        self.stats = {
            'total_entries': 0,
            'dropped_entries': 0,
            'file_rotations': 0,
            'write_errors': 0,
        }
    
    async def start(self):
        """로거 시작"""
        if not self.enabled:
            return
        if self.running:
            return
        
        self.running = True
        
        # 로그 디렉토리 생성
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        
        # 기존 파일 인덱스 확인
        self._find_latest_file()
        
        # 파일 열기
        self._open_current_file()
        
        # 쓰기 태스크 시작
        self.writer_task = asyncio.create_task(self._writer_loop())
    
    async def stop(self):
        """로거 정지"""
        self.running = False
        
        # 큐 비우기
        while not self.queue.empty():
            try:
                entry = self.queue.get_nowait()
                await self._write_entry(entry)
            except asyncio.QueueEmpty:
                break
        
        if self.writer_task:
            self.writer_task.cancel()
            try:
                await self.writer_task
            except asyncio.CancelledError:
                pass
        
        # 파일 닫기
        if self._file_handle:
            self._file_handle.close()
            self._file_handle = None
    
    def _find_latest_file(self):
        """최신 로그 파일 인덱스 찾기"""
        base = self.log_path.stem
        suffix = self.log_path.suffix
        parent = self.log_path.parent
        
        max_idx = -1
        for f in parent.glob(f"{base}*{suffix}"):
            try:
                if f == self.log_path:
                    idx = 0
                else:
                    idx = int(f.stem.split('.')[-1])
                max_idx = max(max_idx, idx)
            except ValueError:
                pass
        
        self._file_index = max_idx
    
    def _open_current_file(self):
        """현재 로그 파일 열기 (추가 모드)"""
        if self._file_index == 0:
            path = self.log_path
        else:
            path = self.log_path.parent / f"{self.log_path.stem}.{self._file_index}{self.log_path.suffix}"
        
        self._file_handle = open(path, 'a', encoding='utf-8')
        self._current_size = path.stat().st_size if path.exists() else 0
    
    def _rotate_file(self):
        """로그 파일 로테이션"""
        if self._file_handle:
            self._file_handle.close()
        
        self._file_index += 1
        if self._file_index >= self.rotate_count:
            # 가장 오래된 파일 삭제
            old_path = self.log_path.parent / f"{self.log_path.stem}.0{self.log_path.suffix}"
            if old_path.exists():
                old_path.unlink()
            # 인덱스 시프트
            for i in range(self.rotate_count - 1):
                src = self.log_path.parent / f"{self.log_path.stem}.{i+1}{self.log_path.suffix}"
                dst = self.log_path.parent / f"{self.log_path.stem}.{i}{self.log_path.suffix}"
                if src.exists():
                    src.rename(dst)
            self._file_index = self.rotate_count - 1
        
        self._open_current_file()
        self.stats['file_rotations'] += 1
    
    async def _writer_loop(self):
        """비동기 쓰기 루프"""
        while self.running:
            try:
                entry = await asyncio.wait_for(self.queue.get(), timeout=1.0)
                await self._write_entry(entry)
            except asyncio.TimeoutError:
                continue
            except Exception as e:
                self.stats['write_errors'] += 1
                print(f"DeceptionLogger write error: {e}")
    
    async def _write_entry(self, entry: DeceptionLogEntry):
        """단일 엔트리 쓰기"""
        if not self._file_handle:
            return
        
        try:
            line = entry.to_jsonl() + '\n'
            self._file_handle.write(line)
            self._file_handle.flush()
            self._current_size += len(line.encode('utf-8'))
            self.stats['total_entries'] += 1
            
            # 파일 크기 체크 → 로테이션
            if self._current_size >= self.max_file_mb * 1024 * 1024:
                self._rotate_file()
                
        except Exception as e:
            self.stats['write_errors'] += 1
            print(f"DeceptionLogger entry write error: {e}")
    
    def log(self, entry: DeceptionLogEntry) -> bool:
        """로그 엔트리 큐에 추가 (논블로킹)"""
        if not self.enabled:
            return True
        
        try:
            self.queue.put_nowait(entry)
            return True
        except asyncio.QueueFull:
            self.stats['dropped_entries'] += 1
            return False
    
    def log_sync(self, entry: DeceptionLogEntry):
        """동기 로그 (테스트/디버깅용)"""
        if not self.enabled:
            return
        if not self._file_handle:
            self._open_current_file()
        line = entry.to_jsonl() + '\n'
        self._file_handle.write(line)
        self._file_handle.flush()
        self.stats['total_entries'] += 1
    
    def get_stats(self) -> Dict[str, Any]:
        return self.stats.copy()


# 전역 로거 인스턴스
_logger: Optional[DeceptionLogger] = None


async def get_deception_logger(config = None) -> DeceptionLogger:
    """전역 로거 인스턴스 반환 (싱글톤)"""
    from .config import DeceptionConfig
    global _logger
    if _logger is None:
        _logger = DeceptionLogger(config or get_deception_config())
        await _logger.start()
    return _logger


async def close_deception_logger():
    """전역 로거 종료"""
    global _logger
    if _logger:
        await _logger.stop()
        _logger = None