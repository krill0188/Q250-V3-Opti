"""Phase 6: 안전 게이트 감사 로거 (CL-08, JSONL)"""

import asyncio
import json
import hashlib
import time
from pathlib import Path
from typing import Dict, Any, Optional
from dataclasses import asdict, is_dataclass

from .config import get_safety_config, SafetyGateConfig
from .models import (
    RiskAnalysis, MediationDecision, SafetyViolation, 
    SafetyGateStatus, EmergencyTriggerType
)


# 결정 유형 상수 (모듈 레벨에서 접근 가능)
DECISION_TYPES = [
    "RISK_ANALYSIS",
    "MEDIATION", 
    "LTL_CHECK",
    "EMERGENCY",
    "FALLBACK_SWITCH",
    "MANUAL_OVERRIDE",
]


class SafetyLogger:
    """
    안전 게이트 결정 구조화 로그 (JSONL)
    
    특징:
    - 비동기 쓰기 (성능 영향 최소화)
    - 입력 해시 기록 (재현성 검증)
    - 결정 유형별 필수 필드 강제
    - 로테이션 (파일 크기/개수 제한)
    """

    def __init__(self, config: SafetyGateConfig = None):
        self.config = config or get_safety_config()
        self.log_config = self.config.logging
        
        self.enabled = True
        self.log_path = Path(self.log_config.path)
        self.max_file_mb = self.log_config.max_file_mb
        self.rotate_count = self.log_config.rotate_count
        
        # 비동기 큐
        self.queue: asyncio.Queue = asyncio.Queue(maxsize=5000)
        self.writer_task: Optional[asyncio.Task] = None
        self.running = False
        
        # 현재 파일 핸들
        self._file_handle = None
        self._current_size = 0
        self._file_index = 0
        
        # 통계
        self.stats = {
            'total_entries': 0,
            'by_type': {t: 0 for t in DECISION_TYPES},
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
        
        # 디렉토리 생성
        path.parent.mkdir(parents=True, exist_ok=True)
        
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
                print(f"SafetyLogger write error: {e}")
    
    async def _write_entry(self, entry: Dict[str, Any]):
        """단일 엔트리 쓰기"""
        if not self._file_handle:
            return
        
        try:
            line = json.dumps(entry, ensure_ascii=False) + '\n'
            self._file_handle.write(line)
            self._file_handle.flush()
            self._current_size += len(line.encode('utf-8'))
            self.stats['total_entries'] += 1
            
            # 파일 크기 체크 → 로테이션
            if self._current_size >= self.max_file_mb * 1024 * 1024:
                self._rotate_file()
                
        except Exception as e:
            self.stats['write_errors'] += 1
            print(f"SafetyLogger entry write error: {e}")
    
    def _compute_input_hash(self, input_data: Dict[str, Any]) -> str:
        """입력 데이터 SHA-256 해시 계산 (재현성 검증용)"""
        # 결정론적 직렬화 (키 정렬)
        serialized = json.dumps(input_data, sort_keys=True, ensure_ascii=False)
        return hashlib.sha256(serialized.encode('utf-8')).hexdigest()[:16]
    
    def _build_base_entry(self, decision_type: str, input_data: Dict[str, Any], 
                          output_data: Dict[str, Any], latency_ms: float,
                          mission_id: str = "", fallback_used: bool = False,
                          extra: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """기본 로그 엔트리 구성"""
        if decision_type not in DECISION_TYPES:
            raise ValueError(f"Invalid decision_type: {decision_type}")
        
        entry = {
            'timestamp': time.time(),
            'mission_id': mission_id,
            'decision_type': decision_type,
            'input_hash': self._compute_input_hash(input_data),
            'output': output_data,
            'fallback_used': fallback_used,
            'latency_ms': latency_ms,
        }
        
        if extra:
            entry.update(extra)
        
        return entry
    
    # === 공개 로그 메서드 ===
    
    def log_risk_analysis(self, input_data: Dict[str, Any], 
                          analysis: RiskAnalysis, latency_ms: float,
                          mission_id: str = "", fallback_used: bool = False):
        """위험 분석 결과 로그"""
        output = analysis.to_dict()
        entry = self._build_base_entry(
            "RISK_ANALYSIS", input_data, output, latency_ms, 
            mission_id, fallback_used
        )
        self._enqueue(entry)
        self.stats['by_type']['RISK_ANALYSIS'] += 1
    
    def log_mediation(self, input_data: Dict[str, Any],
                      decision: MediationDecision, latency_ms: float,
                      mission_id: str = ""):
        """중재 결정 로그"""
        output = decision.to_dict()
        entry = self._build_base_entry(
            "MEDIATION", input_data, output, latency_ms, mission_id
        )
        self._enqueue(entry)
        self.stats['by_type']['MEDIATION'] += 1
    
    def log_ltl_check(self, input_data: Dict[str, Any],
                      violations: list, latency_ms: float,
                      mission_id: str = ""):
        """LTL 검증 결과 로그"""
        output = {
            'violations_count': len(violations),
            'violations': [v.to_dict() for v in violations],
        }
        entry = self._build_base_entry(
            "LTL_CHECK", input_data, output, latency_ms, mission_id
        )
        self._enqueue(entry)
        self.stats['by_type']['LTL_CHECK'] += 1
    
    def log_emergency(self, input_data: Dict[str, Any],
                      trigger: EmergencyTriggerType, latency_ms: float,
                      mission_id: str = ""):
        """비상 트리거 로그"""
        output = {
            'trigger': trigger.value,
            'emergency_active': True,
        }
        entry = self._build_base_entry(
            "EMERGENCY", input_data, output, latency_ms, mission_id
        )
        self._enqueue(entry)
        self.stats['by_type']['EMERGENCY'] += 1
    
    def log_fallback_switch(self, input_data: Dict[str, Any],
                            reason: str, latency_ms: float,
                            mission_id: str = ""):
        """폴백 모드 전환 로그"""
        output = {
            'reason': reason,
            'fallback_active': True,
        }
        entry = self._build_base_entry(
            "FALLBACK_SWITCH", input_data, output, latency_ms, mission_id, fallback_used=True
        )
        self._enqueue(entry)
        self.stats['by_type']['FALLBACK_SWITCH'] += 1
    
    def log_manual_override(self, input_data: Dict[str, Any],
                            override_type: str, latency_ms: float,
                            mission_id: str = ""):
        """수동 오버라이드 로그"""
        output = {
            'override_type': override_type,
        }
        entry = self._build_base_entry(
            "MANUAL_OVERRIDE", input_data, output, latency_ms, mission_id
        )
        self._enqueue(entry)
        self.stats['by_type']['MANUAL_OVERRIDE'] += 1
    
    def _enqueue(self, entry: Dict[str, Any]) -> bool:
        """큐에 추가 (논블로킹)"""
        try:
            self.queue.put_nowait(entry)
            return True
        except asyncio.QueueFull:
            self.stats['dropped_entries'] += 1
            return False
    
    def log_sync(self, entry: Dict[str, Any]):
        """동기 로그 (테스트/디버깅용)"""
        if not self._file_handle:
            self._open_current_file()
        line = json.dumps(entry, ensure_ascii=False) + '\n'
        self._file_handle.write(line)
        self._file_handle.flush()
        self.stats['total_entries'] += 1
    
    def get_stats(self) -> Dict[str, Any]:
        return self.stats.copy()


# 전역 로거 인스턴스
_logger: Optional[SafetyLogger] = None


async def get_safety_logger(config: SafetyGateConfig = None) -> SafetyLogger:
    """전역 로거 인스턴스 반환 (싱글톤)"""
    global _logger
    if _logger is None:
        _logger = SafetyLogger(config or get_safety_config())
        await _logger.start()
    return _logger


async def close_safety_logger():
    """전역 로거 종료"""
    global _logger
    if _logger:
        await _logger.stop()
        _logger = None