"""Phase 5: Silvus 통합 매니저 + MAVLink 브릿지 (FR-03, FR-04)"""

import asyncio
import time
from typing import Dict, List, Optional, Any, Callable
from dataclasses import dataclass

from ..deception.config import get_deception_config, DeceptionConfig
from ..deception.models import (
    LinkQuality, MessagePriority, ThreatAssessment, DeceptionCommand,
    MavlinkCustomMsg
)
from ..deception.deception_logger import DeceptionLogEntry
from .link_quality_monitor import LinkQualityMonitor
from .channel_manager import ChannelManager, PriorityMessageQueue, ChannelInfo, ChannelState


class SilvusManager:
    """
    Silvus 통신 통합 매니저
    
    구성요소 통합:
    - LinkQualityMonitor: 링크 품질 모니터링 (10Hz)
    - ChannelManager: 채널 자동 전환
    - PriorityMessageQueue: 우선순위 메시지 큐
    - MAVLink 브릿지: 커스텀 메시지 송수신
    """
    
    def __init__(self, config: DeceptionConfig = None):
        self.config = config or get_deception_config()
        self.silvus_config = self.config.silvus
        
        # 서브 컴포넌트
        self.link_monitor = LinkQualityMonitor(self.config)
        self.channel_manager = ChannelManager(self.config)
        self.message_queue = PriorityMessageQueue(self.config)
        
        # MAVLink 브릿지
        self.mavlink_bridge = MavlinkBridge(self.config)
        
        # 상태
        self.running = False
        self.main_task: Optional[asyncio.Task] = None
        self.tx_task: Optional[asyncio.Task] = None  # 전송 태스크
        
        # 콜백 연결
        self.link_monitor.on_degraded = self._on_link_degraded
        self.link_monitor.on_quality_update = self._on_quality_update
        self.channel_manager.on_channel_switch = self._on_channel_switch
        
        # 외부 콜백
        self.on_threat_assessment_tx: Optional[Callable] = None      # ThreatAssessment 송신
        self.on_deception_command_tx: Optional[Callable] = None      # DeceptionCommand 송신
        self.on_link_quality_tx: Optional[Callable] = None           # LinkQuality 송신
        self.on_deception_log_tx: Optional[Callable] = None          # DeceptionLogEntry 송신
        
        # 수신 콜백
        self.on_threat_assessment_rx: Optional[Callable] = None      # ThreatAssessment 수신
        self.on_deception_command_rx: Optional[Callable] = None      # DeceptionCommand 수신
        self.on_channel_switch_cmd_rx: Optional[Callable] = None     # 채널 전환 명령 수신
        
        # 통계
        self.stats = {
            'messages_sent': 0,
            'messages_received': 0,
            'tx_errors': 0,
            'rx_errors': 0,
        }
    
    async def start(self, initial_channel: int = None):
        """매니저 시작"""
        if self.running:
            return
        
        self.running = True
        
        # 서브 컴포넌트 시작
        await self.link_monitor.start()
        await self.channel_manager.start(initial_channel)
        await self.mavlink_bridge.start()
        
        # 메인 루프 시작
        self.main_task = asyncio.create_task(self._run_main_loop())
        self.tx_task = asyncio.create_task(self._run_tx_loop())
    
    async def stop(self):
        """매니저 정지"""
        self.running = False
        
        if self.main_task:
            self.main_task.cancel()
            try:
                await self.main_task
            except asyncio.CancelledError:
                pass
        
        if self.tx_task:
            self.tx_task.cancel()
            try:
                await self.tx_task
            except asyncio.CancelledError:
                pass
        
        await self.link_monitor.stop()
        await self.channel_manager.stop()
        await self.mavlink_bridge.stop()
    
    async def _run_main_loop(self):
        """메인 루프 (1Hz 하트비트/상태 발행)"""
        while self.running:
            start = time.time()
            try:
                # 링크 상태 주기 발행
                quality = self.link_monitor.get_current_quality()
                if quality and self.on_link_quality_tx:
                    self.on_link_quality_tx(quality)
                    self.stats['messages_sent'] += 1
                
                # 하트비트 발행
                await self.mavlink_bridge.send_heartbeat()
                
            except Exception as e:
                print(f"SilvusManager main loop error: {e}")
            
            await asyncio.sleep(1.0 / self.silvus_config.mavlink.heartbeat_hz)
    
    async def _run_tx_loop(self):
        """전송 루프 (큐에서 메시지 꺼내서 전송)"""
        while self.running:
            try:
                item = self.message_queue.dequeue()
                if item:
                    priority, data = item
                    success = await self.mavlink_bridge.send_raw(data, priority)
                    if not success:
                        # 재시도 큐에 재삽입
                        self.message_queue.requeue(priority, data, 0)
                    else:
                        self.stats['messages_sent'] += 1
                else:
                    # 큐 비어있으면 짧은 대기
                    await asyncio.sleep(0.01)
            except Exception as e:
                self.stats['tx_errors'] += 1
                print(f"TX loop error: {e}")
                await asyncio.sleep(0.1)
    
    # === 링크 모니터 콜백 ===
    
    def _on_link_degraded(self, quality: LinkQuality):
        """링크 품질 저하 감지 시"""
        # 자동 채널 전환 시도
        asyncio.create_task(self.channel_manager.auto_switch_on_degraded(quality))
    
    def _on_quality_update(self, quality: LinkQuality):
        """링크 품질 업데이트 (로깅/모니터링용)"""
        pass
    
    def _on_channel_switch(self, old_ch: int, new_ch: int):
        """채널 전환 완료 시"""
        # 채널 전환 알림 메시지 발행
        if self.on_link_quality_tx:
            quality = self.link_monitor.get_current_quality()
            if quality:
                quality.channel = new_ch
                self.on_link_quality_tx(quality)
    
    # === 외부 송신 인터페이스 ===
    
    def send_threat_assessment(self, assessment: ThreatAssessment):
        """위협 평가 송신 (P1)"""
        data = self.mavlink_bridge.encode_threat_assessment(assessment)
        self.message_queue.enqueue(MessagePriority.P1_DECEPTION, data)
    
    def send_deception_command(self, command: DeceptionCommand):
        """기만 명령 송신 (P1)"""
        data = self.mavlink_bridge.encode_deception_command(command)
        self.message_queue.enqueue(MessagePriority.P1_DECEPTION, data)
    
    def send_deception_log(self, log_entry: DeceptionLogEntry):
        """기만 로그 송신 (P2 - 배치 전송용)"""
        data = self.mavlink_bridge.encode_deception_log(log_entry)
        self.message_queue.enqueue(MessagePriority.P2_TELEMETRY, data)
    
    def send_emergency_stop(self, reason: str = ""):
        """긴급 정지 송신 (P0)"""
        data = self.mavlink_bridge.encode_emergency_stop(reason)
        self.message_queue.enqueue(MessagePriority.P0_EMERGENCY, data)
    
    # === MAVLink 수신 핸들러 (MAVROS2에서 호출) ===
    
    def handle_mavlink_message(self, msg_id: int, payload: bytes):
        """MAVLink 커스텀 메시지 수신 처리"""
        self.stats['messages_received'] += 1
        
        try:
            if msg_id == MavlinkCustomMsg.THREAT_ASSESSMENT:
                assessment = self.mavlink_bridge.decode_threat_assessment(payload)
                if self.on_threat_assessment_rx:
                    self.on_threat_assessment_rx(assessment)
                    
            elif msg_id == MavlinkCustomMsg.DECEPTION_COMMAND:
                command = self.mavlink_bridge.decode_deception_command(payload)
                if self.on_deception_command_rx:
                    self.on_deception_command_rx(command)
                    
            elif msg_id == MavlinkCustomMsg.CHANNEL_SWITCH_CMD:
                channel = self.mavlink_bridge.decode_channel_switch(payload)
                if self.on_channel_switch_cmd_rx:
                    self.on_channel_switch_cmd_rx(channel)
                    
        except Exception as e:
            self.stats['rx_errors'] += 1
            print(f"MAVLink decode error: {e}")
    
    def get_status(self) -> Dict[str, Any]:
        """전체 상태 반환"""
        return {
            'running': self.running,
            'link_monitor': self.link_monitor.get_stats(),
            'channel_manager': self.channel_manager.get_channel_status(),
            'message_queue': self.message_queue.get_stats(),
            'mavlink_bridge': self.mavlink_bridge.get_stats(),
            'stats': self.stats.copy(),
        }


class MavlinkBridge:
    """
    MAVLink 커스텀 메시지 브릿지 (CL-05: CBOR 직렬화)
    
    메시지 ID: 30000~30099
    """
    
    def __init__(self, config: DeceptionConfig = None):
        self.config = config or get_deception_config()
        self.mavlink_config = self.config.silvus.mavlink
        self.base_id = self.mavlink_config.custom_msg_base_id
        
        # CBOR 인코더
        self._cbor_available = False
        try:
            import cbor2
            self._cbor = cbor2
            self._cbor_available = True
        except ImportError:
            import json
            self._cbor = json  # 폴백
            self._cbor_available = False
        
        # 통계
        self.stats = {
            'encoded': 0,
            'decoded': 0,
            'encode_errors': 0,
            'decode_errors': 0,
        }
    
    async def start(self):
        """브릿지 시작 (MAVROS2 연결 등)"""
        pass
    
    async def stop(self):
        """브릿지 정지"""
        pass
    
    def _encode(self, obj: Any) -> bytes:
        """객체 직렬화"""
        try:
            if hasattr(obj, 'to_dict'):
                data = obj.to_dict()
            else:
                data = obj
            
            if self._cbor_available:
                return self._cbor.dumps(data)
            else:
                return json.dumps(data).encode('utf-8')
        except Exception as e:
            self.stats['encode_errors'] += 1
            raise
    
    def _decode(self, data: bytes, cls) -> Any:
        """직렬화된 데이터 역직렬화"""
        try:
            if self._cbor_available:
                obj = self._cbor.loads(data)
            else:
                import json
                obj = json.loads(data.decode('utf-8'))
            
            if hasattr(cls, 'from_dict'):
                return cls.from_dict(obj)
            return obj
        except Exception as e:
            self.stats['decode_errors'] += 1
            raise
    
    # === 인코딩 메서드 ===
    
    def encode_threat_assessment(self, assessment: ThreatAssessment) -> bytes:
        """ThreatAssessment → MAVLink 페이로드 (ID: 30001)"""
        self.stats['encoded'] += 1
        payload = self._encode(assessment)
        return self._wrap_payload(self.base_id + 1, payload)
    
    def encode_deception_command(self, command: DeceptionCommand) -> bytes:
        """DeceptionCommand → MAVLink 페이로드 (ID: 30002)"""
        self.stats['encoded'] += 1
        payload = self._encode(command)
        return self._wrap_payload(self.base_id + 2, payload)
    
    def encode_link_quality(self, quality: LinkQuality) -> bytes:
        """LinkQuality → MAVLink 페이로드 (ID: 30003)"""
        self.stats['encoded'] += 1
        payload = self._encode(quality)
        return self._wrap_payload(self.base_id + 3, payload)
    
    def encode_channel_switch(self, channel: int) -> bytes:
        """채널 전환 명령 → MAVLink 페이로드 (ID: 30004)"""
        self.stats['encoded'] += 1
        payload = self._encode({'channel': channel, 'timestamp': time.time()})
        return self._wrap_payload(self.base_id + 4, payload)
    
    def encode_deception_log(self, log_entry: DeceptionLogEntry) -> bytes:
        """DeceptionLogEntry → MAVLink 페이로드 (ID: 30005)"""
        self.stats['encoded'] += 1
        payload = self._encode(log_entry)
        return self._wrap_payload(self.base_id + 5, payload)
    
    def encode_emergency_stop(self, reason: str) -> bytes:
        """긴급 정지 → MAVLink 페이로드 (ID: 30007)"""
        self.stats['encoded'] += 1
        payload = self._encode({'reason': reason, 'timestamp': time.time()})
        return self._wrap_payload(self.base_id + 7, payload)
    
    def encode_heartbeat(self) -> bytes:
        """하트비트 → MAVLink 페이로드"""
        payload = self._encode({'timestamp': time.time(), 'status': 'OK'})
        return self._wrap_payload(self.base_id + 10, payload)
    
    async def send_heartbeat(self):
        """하트비트 전송"""
        data = self.encode_heartbeat()
        self.message_queue.enqueue(MessagePriority.P2_TELEMETRY, data)
    
    async def send_raw(self, data: bytes, priority: MessagePriority) -> bool:
        """원시 데이터 전송 (MAVROS2 publish)"""
        # 실제로는 MAVROS2 토픽 퍼블리시
        # 여기선 시뮬레이션
        return True
    
    def _wrap_payload(self, msg_id: int, payload: bytes) -> bytes:
        """MAVLink 페이로드 래핑 (간소화: msg_id + payload)"""
        import struct
        return struct.pack('<H', msg_id) + payload
    
    # === 디코딩 메서드 ===
    
    def decode_threat_assessment(self, payload: bytes) -> ThreatAssessment:
        """MAVLink 페이로드 → ThreatAssessment"""
        self.stats['decoded'] += 1
        # msg_id 제거 (앞 2바이트)
        data = payload[2:]
        return self._decode(data, ThreatAssessment)
    
    def decode_deception_command(self, payload: bytes) -> DeceptionCommand:
        """MAVLink 페이로드 → DeceptionCommand"""
        self.stats['decoded'] += 1
        data = payload[2:]
        return self._decode(data, DeceptionCommand)
    
    def decode_link_quality(self, payload: bytes) -> LinkQuality:
        """MAVLink 페이로드 → LinkQuality"""
        self.stats['decoded'] += 1
        data = payload[2:]
        return self._decode(data, LinkQuality)
    
    def decode_channel_switch(self, payload: bytes) -> int:
        """MAVLink 페이로드 → 채널 번호"""
        self.stats['decoded'] += 1
        data = payload[2:]
        obj = self._decode(data, dict)
        return obj.get('channel', 0)
    
    def decode_deception_log(self, payload: bytes) -> DeceptionLogEntry:
        """MAVLink 페이로드 → DeceptionLogEntry"""
        self.stats['decoded'] += 1
        data = payload[2:]
        return self._decode(data, DeceptionLogEntry)
    
    def get_stats(self) -> Dict[str, Any]:
        return self.stats.copy()


# 편의 함수
def create_silvus_manager(config_path: str = "config/deception/deception_params.yaml") -> SilvusManager:
    from .config import get_deception_config
    config = get_deception_config(config_path)
    return SilvusManager(config)