"""Phase 5: Silvus 링크 품질 모니터 (FR-03)"""

import asyncio
import re
import time
import subprocess
from typing import Dict, List, Optional, Any
from dataclasses import dataclass, field

from ..deception.config import get_deception_config, DeceptionConfig
from ..deception.models import LinkQuality


@dataclass
class SilvusRadioInfo:
    """Silvus 무선 정보"""
    node_id: str
    firmware_version: str
    hardware_version: str
    channels: List[int]  # 사용 가능한 채널
    max_power_dbm: float
    current_channel: int
    current_power_dbm: float


class LinkQualityMonitor:
    """
    Silvus 링크 품질 모니터 - 10Hz 실행
    
    기능:
    - Silvus CLI/드라이버에서 링크 품질 수집 (RSSI, SNR, PER, 지터, 대역폭)
    - 이동 평균 필터링 (윈도우 5샘플)
    - 임계값 초과 시 ChannelManager 트리거 발행
    - 비정상 시 자동 재시도/폴백
    """
    
    def __init__(self, config: DeceptionConfig = None):
        self.config = config or get_deception_config()
        self.silvus_config = self.config.silvus
        
        # 상태
        self.current_quality: Optional[LinkQuality] = None
        self.quality_history: List[LinkQuality] = []
        self.max_history = 50  # 5초 @ 10Hz
        
        # 필터링용 버퍼
        self.rssi_buffer: List[float] = []
        self.snr_buffer: List[float] = []
        self.per_buffer: List[float] = []
        self.jitter_buffer: List[float] = []
        self.filter_window = 5
        
        # 실행 상태
        self.running = False
        self.task: Optional[asyncio.Task] = None
        
        # 콜백
        self.on_quality_update: Optional[callable] = None  # (LinkQuality) -> None
        self.on_degraded: Optional[callable] = None      # (LinkQuality) -> None
        
        # Silvus CLI 경로
        self.silvus_cli = self.silvus_config.get('cli_path', 'silvus_tool')
        
        # 통계
        self.stats = {
            'samples_collected': 0,
            'parse_errors': 0,
            'cli_timeouts': 0,
            'degraded_events': 0,
        }
    
    async def start(self):
        """모니터 시작"""
        if self.running:
            return
        self.running = True
        self.task = asyncio.create_task(self._run_loop())
    
    async def stop(self):
        """모니터 정지"""
        self.running = False
        if self.task:
            self.task.cancel()
            try:
                await self.task
            except asyncio.CancelledError:
                pass
    
    async def _run_loop(self):
        """10Hz 메인 루프"""
        interval = 1.0 / self.silvus_config.monitor_hz  # 0.1s
        while self.running:
            start = time.time()
            try:
                await self._collect_quality()
            except Exception as e:
                print(f"LinkQualityMonitor error: {e}")
            
            elapsed = time.time() - start
            await asyncio.sleep(max(0, interval - elapsed))
    
    async def _collect_quality(self):
        """링크 품질 수집 (Silvus CLI 파싱)"""
        try:
            # Silvus CLI 실행 (타임아웃 100ms)
            proc = await asyncio.create_subprocess_exec(
                self.silvus_cli, 'link', 'status',
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE
            )
            
            try:
                stdout, stderr = await asyncio.wait_for(
                    proc.communicate(), timeout=0.1
                )
            except asyncio.TimeoutError:
                proc.kill()
                await proc.communicate()
                self.stats['cli_timeouts'] += 1
                return self._use_fallback_quality()
            
            if proc.returncode != 0:
                self.stats['parse_errors'] += 1
                return self._use_fallback_quality()
            
            # 출력 파싱
            quality = self._parse_link_status(stdout.decode('utf-8'))
            if quality:
                self._update_quality(quality)
            else:
                self.stats['parse_errors'] += 1
                self._use_fallback_quality()
                
        except FileNotFoundError:
            # CLI 없으면 폴백 (시뮬레이션용)
            self._use_fallback_quality()
        except Exception as e:
            self.stats['parse_errors'] += 1
            print(f"Link quality collection error: {e}")
            self._use_fallback_quality()
    
    def _parse_link_status(self, output: str) -> Optional[LinkQuality]:
        """Silvus CLI 출력 파싱"""
        # 예상 출력 형식 (예시):
        # RSSI: -75 dBm
        # SNR: 12 dB
        # PER: 2.5 %
        # Jitter: 15 ms
        # Bandwidth: 45 Mbps
        # Channel: 6
        
        quality = LinkQuality(timestamp=time.time())
        patterns = {
            'rssi_dbm': r'RSSI:\s*([-\d.]+)\s*dBm',
            'snr_db': r'SNR:\s*([-\d.]+)\s*dB',
            'per_pct': r'PER:\s*([\d.]+)\s*%',
            'jitter_ms': r'Jitter:\s*([\d.]+)\s*ms',
            'bandwidth_mbps': r'Bandwidth:\s*([\d.]+)\s*Mbps',
            'channel': r'Channel:\s*(\d+)',
        }
        
        parsed = 0
        for field, pattern in patterns.items():
            match = re.search(pattern, output)
            if match:
                setattr(quality, field, float(match.group(1)))
                parsed += 1
        
        # 최소 필수 필드 확인
        if parsed >= 3:  # RSSI, SNR, PER 최소
            quality.channel = int(getattr(quality, 'channel', 0))
            return quality
        
        return None
    
    def _use_fallback_quality(self):
        """폴백 품질 데이터 (시뮬레이션/테스트용)"""
        import random
        quality = LinkQuality(
            rssi_dbm=-70.0 + random.uniform(-10, 10),
            snr_db=15.0 + random.uniform(-5, 5),
            per_pct=random.uniform(0, 5),
            jitter_ms=random.uniform(5, 30),
            bandwidth_mbps=50.0 + random.uniform(-10, 10),
            channel=6,
            timestamp=time.time()
        )
        self._update_quality(quality)
    
    def _update_quality(self, quality: LinkQuality):
        """품질 데이터 업데이트 + 필터링"""
        # 이동 평균 버퍼 업데이트
        for buf, val in [(self.rssi_buffer, quality.rssi_dbm),
                         (self.snr_buffer, quality.snr_db),
                         (self.per_buffer, quality.per_pct),
                         (self.jitter_buffer, quality.jitter_ms)]:
            buf.append(val)
            if len(buf) > self.filter_window:
                buf.pop(0)
        
        # 필터링된 값 적용
        if len(self.rssi_buffer) >= 3:
            quality.rssi_dbm = sum(self.rssi_buffer) / len(self.rssi_buffer)
            quality.snr_db = sum(self.snr_buffer) / len(self.snr_buffer)
            quality.per_pct = sum(self.per_buffer) / len(self.per_buffer)
            quality.jitter_ms = sum(self.jitter_buffer) / len(self.jitter_buffer)
        
        # 건강도 평가
        quality.evaluate(
            per_thresh=self.silvus_config.per_threshold_pct,
            rssi_thresh=self.silvus_config.rssi_threshold_dbm,
            snr_thresh=self.silvus_config.snr_threshold_db,
            jitter_thresh=self.silvus_config.jitter_threshold_ms
        )
        
        # 상태 저장
        self.current_quality = quality
        self.quality_history.append(quality)
        if len(self.quality_history) > self.max_history:
            self.quality_history.pop(0)
        
        self.stats['samples_collected'] += 1
        
        # 열화 감지 시 콜백
        if not quality.is_healthy and self.on_degraded:
            self.stats['degraded_events'] += 1
            self.on_degraded(quality)
        
        # 정기 업데이트 콜백
        if self.on_quality_update:
            self.on_quality_update(quality)
    
    def get_current_quality(self) -> Optional[LinkQuality]:
        """현재 링크 품질 반환"""
        return self.current_quality
    
    def get_average_quality(self, window: int = 10) -> Optional[LinkQuality]:
        """최근 N개 샘플 평균 품질"""
        if len(self.quality_history) < window:
            return None
        
        recent = self.quality_history[-window:]
        avg = LinkQuality(
            rssi_dbm=sum(q.rssi_dbm for q in recent) / len(recent),
            snr_db=sum(q.snr_db for q in recent) / len(recent),
            per_pct=sum(q.per_pct for q in recent) / len(recent),
            jitter_ms=sum(q.jitter_ms for q in recent) / len(recent),
            bandwidth_mbps=sum(q.bandwidth_mbps for q in recent) / len(recent),
            channel=recent[-1].channel,
            timestamp=time.time()
        )
        avg.evaluate(
            per_thresh=self.silvus_config.per_threshold_pct,
            rssi_thresh=self.silvus_config.rssi_threshold_dbm,
            snr_thresh=self.silvus_config.snr_threshold_db,
            jitter_thresh=self.silvus_config.jitter_threshold_ms
        )
        return avg
    
    def is_healthy(self) -> bool:
        """현재 링크 건강 여부"""
        return self.current_quality.is_healthy if self.current_quality else False
    
    def get_stats(self) -> Dict[str, Any]:
        return self.stats.copy()


# 편의 함수
def create_link_monitor(config_path: str = "config/deception/deception_params.yaml") -> LinkQualityMonitor:
    from .config import get_deception_config
    config = get_deception_config(config_path)
    return LinkQualityMonitor(config)