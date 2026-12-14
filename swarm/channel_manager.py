"""Phase 5: 채널 관리자 + 우선순위 메시지 큐 (FR-03, CL-04)"""

import asyncio
import time
from typing import Dict, List, Optional, Any, Tuple
from dataclasses import dataclass, field
from enum import Enum
import heapq

from ..deception.config import get_deception_config, DeceptionConfig
from ..deception.models import LinkQuality, MessagePriority


class ChannelState(Enum):
    """채널 상태"""
    UNKNOWN = "unknown"
    SCANNING = "scanning"
    AVAILABLE = "available"
    ACTIVE = "active"
    DEGRADED = "degraded"
    BLOCKED = "blocked"


@dataclass
class ChannelInfo:
    """채널 정보"""
    channel: int
    state: ChannelState = ChannelState.UNKNOWN
    snr_db: float = 0.0
    rssi_dbm: float = -100.0
    per_pct: float = 100.0
    last_scan: float = 0.0
    scan_count: int = 0
    consecutive_failures: int = 0


@dataclass
class QueuedMessage:
    """큐에 저장된 메시지"""
    priority: MessagePriority
    data: bytes
    timestamp: float = field(default_factory=time.time)
    sequence: int = 0
    retries: int = 0
    max_retries: int = 3
    
    def __lt__(self, other):
        # 힙 정렬용: 우선순위 낮을수록(값이 작을수록) 먼저
        if self.priority != other.priority:
            return self.priority.value < other.priority.value
        return self.timestamp < other.timestamp


class ChannelManager:
    """
    채널 자동 전환 관리자 (CL-04)
    
    기능:
    - 채널 스캔 → 최적 선택 → 전환 명령
    - 최대 3회 재시도, 5초 간격
    - 채널 상태 추적 (UNKNOWN/SCANNING/AVAILABLE/ACTIVE/DEGRADED/BLOCKED)
    """
    
    def __init__(self, config: DeceptionConfig = None):
        self.config = config or get_deception_config()
        self.channel_config = self.config.silvus.channel_manager
        self.scan_list = self.config.silvus.channel_scan_list
        
        # 채널 상태 추적
        self.channels: Dict[int, ChannelInfo] = {
            ch: ChannelInfo(channel=ch) for ch in self.scan_list
        }
        self.current_channel: Optional[int] = None
        
        # 실행 상태
        self.scanning = False
        self.switching = False
        self._scan_task: Optional[asyncio.Task] = None
        
        # 콜백
        self.on_channel_switch: Optional[callable] = None  # (old_ch, new_ch) -> None
        self.on_scan_complete: Optional[callable] = None   # (channel_info_list) -> None
        
        # Silvus CLI
        self.silvus_cli = self.config.silvus.get('cli_path', 'silvus_tool')
        
        # 통계
        self.stats = {
            'total_scans': 0,
            'successful_scans': 0,
            'channel_switches': 0,
            'switch_failures': 0,
        }
    
    async def start(self, initial_channel: int = None):
        """매니저 시작"""
        if initial_channel and initial_channel in self.channels:
            self.current_channel = initial_channel
            self.channels[initial_channel].state = ChannelState.ACTIVE
        elif self.scan_list:
            self.current_channel = self.scan_list[0]
            self.channels[self.current_channel].state = ChannelState.ACTIVE
    
    async def stop(self):
        """매니저 정지"""
        if self._scan_task:
            self._scan_task.cancel()
            try:
                await self._scan_task
            except asyncio.CancelledError:
                pass
    
    async def trigger_scan(self) -> List[ChannelInfo]:
        """채널 스캔 트리거 (링크 품질 저하 시 호출)"""
        if self.scanning:
            return list(self.channels.values())
        
        self.scanning = True
        try:
            results = await self._scan_all_channels()
            if self.on_scan_complete:
                self.on_scan_complete(results)
            return results
        finally:
            self.scanning = False
    
    async def _scan_all_channels(self) -> List[ChannelInfo]:
        """모든 후보 채널 스캔"""
        self.stats['total_scans'] += 1
        results = []
        
        for channel in self.scan_list:
            info = await self._scan_channel(channel)
            results.append(info)
        
        self.stats['successful_scans'] += 1
        return results
    
    async def _scan_channel(self, channel: int) -> ChannelInfo:
        """단일 채널 스캔 (Silvus CLI)"""
        info = self.channels[channel]
        info.state = ChannelState.SCANNING
        info.last_scan = time.time()
        info.scan_count += 1
        
        try:
            # Silvus CLI로 채널 스캔
            proc = await asyncio.create_subprocess_exec(
                self.silvus_cli, 'channel', 'scan', str(channel),
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE
            )
            
            stdout, stderr = await asyncio.wait_for(
                proc.communicate(), timeout=self.config.silvus.scan_duration_s
            )
            
            if proc.returncode == 0:
                # 파싱: SNR: 15 dB, RSSI: -70 dBm 등
                output = stdout.decode('utf-8')
                info.snr_db = self._parse_value(output, 'SNR', 0.0)
                info.rssi_dbm = self._parse_value(output, 'RSSI', -100.0)
                info.per_pct = self._parse_value(output, 'PER', 100.0)
                info.state = ChannelState.AVAILABLE
                info.consecutive_failures = 0
            else:
                info.state = ChannelState.DEGRADED
                info.consecutive_failures += 1
                
        except asyncio.TimeoutError:
            info.state = ChannelState.DEGRADED
            info.consecutive_failures += 1
        except Exception as e:
            print(f"Channel scan error: {e}")
            info.state = ChannelState.DEGRADED
            info.consecutive_failures += 1
        
        return info
    
    def _parse_value(self, output: str, key: str, default: float) -> float:
        """출력에서 값 파싱"""
        import re
        patterns = {
            'SNR': r'SNR:\s*([-\d.]+)\s*dB',
            'RSSI': r'RSSI:\s*([-\d.]+)\s*dBm',
            'PER': r'PER:\s*([\d.]+)\s*%',
        }
        match = re.search(patterns.get(key, ''), output)
        return float(match.group(1)) if match else default
    
    def select_best_channel(self, exclude: List[int] = None) -> Optional[int]:
        """최적 채널 선택 (SNR 기준)"""
        exclude = exclude or []
        if self.current_channel:
            exclude.append(self.current_channel)
        
        candidates = [
            (info.snr_db, info.channel) 
            for ch, info in self.channels.items() 
            if ch not in exclude and info.state in [ChannelState.AVAILABLE, ChannelState.ACTIVE]
        ]
        
        if not candidates:
            # 가용 채널 없으면 DEGRADED 중 최고 SNR
            candidates = [
                (info.snr_db, info.channel) 
                for ch, info in self.channels.items() 
                if ch not in exclude and info.state == ChannelState.DEGRADED
            ]
        
        if not candidates:
            return None
        
        # SNR 내림차순 정렬
        candidates.sort(reverse=True)
        return candidates[0][1]
    
    async def switch_channel(self, new_channel: int = None) -> bool:
        """채널 전환"""
        if self.switching:
            return False
        
        if new_channel is None:
            new_channel = self.select_best_channel()
        
        if new_channel is None or new_channel == self.current_channel:
            return False
        
        if new_channel not in self.channels:
            return False
        
        self.switching = True
        old_channel = self.current_channel
        
        try:
            # Silvus CLI로 채널 전환
            proc = await asyncio.create_subprocess_exec(
                self.silvus_cli, 'channel', 'set', str(new_channel),
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE
            )
            
            stdout, stderr = await asyncio.wait_for(
                proc.communicate(), timeout=5.0
            )
            
            if proc.returncode == 0:
                # 상태 업데이트
                if old_channel:
                    self.channels[old_channel].state = ChannelState.AVAILABLE
                self.channels[new_channel].state = ChannelState.ACTIVE
                self.current_channel = new_channel
                self.stats['channel_switches'] += 1
                
                if self.on_channel_switch:
                    self.on_channel_switch(old_channel, new_channel)
                
                return True
            else:
                self.stats['switch_failures'] += 1
                return False
                
        except Exception as e:
            print(f"Channel switch error: {e}")
            self.stats['switch_failures'] += 1
            return False
        finally:
            self.switching = False
    
    async def auto_switch_on_degraded(self, quality: LinkQuality) -> bool:
        """링크 품질 저하 시 자동 전환"""
        if quality.is_healthy:
            return False
        
        # 현재 채널 상태 업데이트
        if self.current_channel:
            self.channels[self.current_channel].state = ChannelState.DEGRADED
        
        # 스캔 실행
        await self.trigger_scan()
        
        # 최적 채널 선택 후 전환
        best = self.select_best_channel()
        if best:
            return await self.switch_channel(best)
        
        return False
    
    def get_channel_status(self) -> Dict[str, Any]:
        """채널 상태 전체 반환"""
        return {
            'current_channel': self.current_channel,
            'channels': {
                ch: {
                    'state': info.state.value,
                    'snr_db': info.snr_db,
                    'rssi_dbm': info.rssi_dbm,
                    'per_pct': info.per_pct,
                    'last_scan': info.last_scan,
                    'scan_count': info.scan_count,
                    'failures': info.consecutive_failures,
                }
                for ch, info in self.channels.items()
            },
            'stats': self.stats.copy(),
        }


class PriorityMessageQueue:
    """
    우선순위 메시지 큐 (P0/P1/P2 3단계)
    
    기능:
    - P0(긴급) > P1(기만) > P2(텔레메트리) 우선순위
    - 최대 크기 제한 + 드롭 정책 (P2 우선 드롭)
    - 재시도 로직 (최대 3회)
    """
    
    def __init__(self, config: DeceptionConfig = None):
        self.config = config or get_deception_config()
        self.queue_config = self.config.silvus.message_queue
        
        # 우선순위별 큐 (힙)
        self.queues: Dict[MessagePriority, List[QueuedMessage]] = {
            MessagePriority.P0_EMERGENCY: [],
            MessagePriority.P1_DECEPTION: [],
            MessagePriority.P2_TELEMETRY: [],
        }
        
        # 시퀀스 번호
        self.sequence_counter = 0
        
        # 통계
        self.stats = {
            'enqueued': {p.name: 0 for p in MessagePriority},
            'dequeued': {p.name: 0 for p in MessagePriority},
            'dropped': {p.name: 0 for p in MessagePriority},
            'retried': {p.name: 0 for p in MessagePriority},
            'current_sizes': {p.name: 0 for p in MessagePriority},
        }
    
    def enqueue(self, priority: MessagePriority, data: bytes, 
                max_retries: int = 3) -> bool:
        """메시지 큐에 추가"""
        # 용량 체크
        total_size = sum(len(q) for q in self.queues.values())
        if total_size >= self.queue_config.max_size:
            return self._handle_overflow(priority, data)
        
        self.sequence_counter += 1
        msg = QueuedMessage(
            priority=priority,
            data=data,
            sequence=self.sequence_counter,
            max_retries=max_retries
        )
        
        heapq.heappush(self.queues[priority], msg)
        self.stats['enqueued'][priority.name] += 1
        self.stats['current_sizes'][priority.name] = len(self.queues[priority])
        return True
    
    def _handle_overflow(self, priority: MessagePriority, data: bytes) -> bool:
        """큐 오버플로 처리 (드롭 정책)"""
        policy = self.queue_config.drop_policy
        
        if policy == "p2_first":
            # P2부터 드롭
            for p in [MessagePriority.P2_TELEMETRY, MessagePriority.P1_DECEPTION]:
                if self.queues[p]:
                    dropped = heapq.heappop(self.queues[p])
                    self.stats['dropped'][p.name] += 1
                    self.stats['current_sizes'][p.name] = len(self.queues[p])
                    # 드롭된 자리에 새 메시지 삽입
                    return self.enqueue(priority, data)
        
        elif policy == "p1_then_p2":
            # P1 먼저 드롭, 없으면 P2
            for p in [MessagePriority.P1_DECEPTION, MessagePriority.P2_TELEMETRY]:
                if self.queues[p]:
                    dropped = heapq.heappop(self.queues[p])
                    self.stats['dropped'][p.name] += 1
                    self.stats['current_sizes'][p.name] = len(self.queues[p])
                    return self.enqueue(priority, data)
        
        elif policy == "oldest":
            # 전체에서 가장 오래된 것 드롭
            all_msgs = []
            for p, q in self.queues.items():
                for msg in q:
                    all_msgs.append((msg.timestamp, p, msg))
            if all_msgs:
                all_msgs.sort()
                _, p, msg = all_msgs[0]
                self.queues[p].remove(msg)
                heapq.heapify(self.queues[p])
                self.stats['dropped'][p.name] += 1
                self.stats['current_sizes'][p.name] = len(self.queues[p])
                return self.enqueue(priority, data)
        
        return False  # 드롭 불가
    
    def dequeue(self) -> Optional[Tuple[MessagePriority, bytes]]:
        """최고 우선순위 메시지 꺼내기"""
        for priority in [MessagePriority.P0_EMERGENCY, 
                        MessagePriority.P1_DECEPTION, 
                        MessagePriority.P2_TELEMETRY]:
            if self.queues[priority]:
                msg = heapq.heappop(self.queues[priority])
                self.stats['dequeued'][priority.name] += 1
                self.stats['current_sizes'][priority.name] = len(self.queues[priority])
                return priority, msg.data
        return None
    
    def requeue(self, priority: MessagePriority, data: bytes, retries: int) -> bool:
        """재시도 메시지 다시 큐에 넣기"""
        if retries >= 3:
            return False
        
        self.sequence_counter += 1
        msg = QueuedMessage(
            priority=priority,
            data=data,
            sequence=self.sequence_counter,
            retries=retries + 1
        )
        
        heapq.heappush(self.queues[priority], msg)
        self.stats['retried'][priority.name] += 1
        self.stats['current_sizes'][priority.name] = len(self.queues[priority])
        return True
    
    def peek(self) -> Optional[Tuple[MessagePriority, bytes]]:
        """큐 확인 (꺼내지 않음)"""
        for priority in [MessagePriority.P0_EMERGENCY, 
                        MessagePriority.P1_DECEPTION, 
                        MessagePriority.P2_TELEMETRY]:
            if self.queues[priority]:
                msg = self.queues[priority][0]
                return priority, msg.data
        return None
    
    def get_stats(self) -> Dict[str, Any]:
        return {
            **self.stats,
            'total_queued': sum(self.stats['current_sizes'].values()),
        }
    
    def clear(self):
        """큐 비우기"""
        for q in self.queues.values():
            q.clear()
        for p in self.stats['current_sizes']:
            self.stats['current_sizes'][p] = 0


# 편의 함수
def create_channel_manager(config_path: str = "config/deception/deception_params.yaml") -> ChannelManager:
    from .config import get_deception_config
    config = get_deception_config(config_path)
    return ChannelManager(config)


def create_message_queue(config_path: str = "config/deception/deception_params.yaml") -> PriorityMessageQueue:
    from .config import get_deception_config
    config = get_deception_config(config_path)
    return PriorityMessageQueue(config)