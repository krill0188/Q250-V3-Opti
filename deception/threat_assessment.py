"""Phase 5: 위협 평가 엔진 (FR-01)"""

import asyncio
import time
from typing import Dict, List, Optional, Set
from collections import defaultdict
import numpy as np
from numpy.typing import NDArray

from .config import get_deception_config, DeceptionConfig
from .models import (
    ThreatTrack, ThreatAssessment, ThreatType, ThreatLevel, DeceptionPattern,
    MavlinkCustomMsg
)


class ThreatAssessmentEngine:
    """
    위협 평가 엔진 - 10Hz 실행
    
    기능:
    - 다중 센서 위협 트랙 수신 (MAVROS2 토픽)
    - 트랙 상관관계 분석 (클러스터링)
    - 위협도 점수화 (RCSC + 근접도 + 접근속도)
    - 최적 기만 패턴 추천 (CL-02 매핑 표)
    """
    
    def __init__(self, config: DeceptionConfig = None):
        self.config = config or get_deception_config()
        self.deception_config = self.config.deception
        
        # 트랙 저장소 (track_id -> ThreatTrack)
        self.tracks: Dict[int, ThreatTrack] = {}
        self.next_track_id = 1
        
        # 위협 평가 히스토리 (최대 100개)
        self.assessment_history: List[ThreatAssessment] = []
        self.max_history = 100
        
        # 실행 상태
        self.running = False
        self.task: Optional[asyncio.Task] = None
        
        # 콜백
        self.on_assessment: Optional[callable] = None  # (ThreatAssessment) -> None
        
        # 클러스터링 파라미터
        self.cluster_distance_thresh = 50.0  # m
        self.cluster_velocity_thresh = 10.0  # m/s
        
        # 위협 레벨 임계값
        self.threat_level_thresholds = {
            ThreatLevel.LOW: 30,
            ThreatLevel.MEDIUM: 50,
            ThreatLevel.HIGH: 70,
            ThreatLevel.CRITICAL: 90,
        }
    
    async def start(self):
        """엔진 시작"""
        if self.running:
            return
        self.running = True
        self.task = asyncio.create_task(self._run_loop())
    
    async def stop(self):
        """엔진 정지"""
        self.running = False
        if self.task:
            self.task.cancel()
            try:
                await self.task
            except asyncio.CancelledError:
                pass
    
    async def _run_loop(self):
        """10Hz 메인 루프"""
        interval = 1.0 / self.deception_config.engine_hz * 2  # 10Hz = 0.1s
        while self.running:
            start = time.time()
            try:
                assessment = self._process_tracks()
                if assessment and self.on_assessment:
                    self.on_assessment(assessment)
            except Exception as e:
                print(f"ThreatAssessmentEngine error: {e}")
            
            elapsed = time.time() - start
            await asyncio.sleep(max(0, interval - elapsed))
    
    def add_track(self, threat_type: ThreatType, position_ned: NDArray, 
                  velocity_ned: NDArray, rcs: float = 0.0,
                  bearing_deg: float = 0.0, elevation_deg: float = 0.0,
                  confidence: float = 0.5, track_id: int = None) -> int:
        """새 위협 트랙 추가 (외부 센서/시뮬에서 호출)"""
        if track_id is None:
            track_id = self.next_track_id
            self.next_track_id += 1
        
        track = ThreatTrack(
            track_id=track_id,
            threat_type=threat_type,
            position_ned=np.array(position_ned, dtype=np.float64),
            velocity_ned=np.array(velocity_ned, dtype=np.float64),
            rcs=rcs,
            bearing_deg=bearing_deg,
            elevation_deg=elevation_deg,
            confidence=confidence,
            timestamp=time.time()
        )
        
        self.tracks[track_id] = track
        return track_id
    
    def update_track(self, track_id: int, position_ned: NDArray = None,
                     velocity_ned: NDArray = None, confidence: float = None):
        """기존 트랙 업데이트"""
        if track_id not in self.tracks:
            return False
        
        track = self.tracks[track_id]
        if position_ned is not None:
            track.position_ned = np.array(position_ned, dtype=np.float64)
        if velocity_ned is not None:
            track.velocity_ned = np.array(velocity_ned, dtype=np.float64)
        if confidence is not None:
            track.confidence = confidence
        track.timestamp = time.time()
        
        # 파생 필드 재계산
        track.__post_init__()
        return True
    
    def remove_track(self, track_id: int):
        """트랙 제거"""
        self.tracks.pop(track_id, None)
    
    def _process_tracks(self) -> Optional[ThreatAssessment]:
        """트랙 처리 → 위협 평가 생성"""
        # 오래된 트랙 정리 (2초 이상 업데이트 없음)
        now = time.time()
        stale_ids = [tid for tid, t in self.tracks.items() 
                     if now - t.timestamp > 2.0]
        for tid in stale_ids:
            del self.tracks[tid]
        
        if not self.tracks:
            return None
        
        # 신뢰도 임계값 필터링
        valid_tracks = {tid: t for tid, t in self.tracks.items() 
                       if t.confidence >= self.deception_config.threat_confidence_threshold}
        
        if not valid_tracks:
            return None
        
        # 트랙 상관관계 분석 (단순 거리 기반 클러스터링)
        clusters = self._cluster_tracks(valid_tracks)
        
        # 각 클러스터 대표 위협 선택 (가장 높은 위협도)
        cluster_representatives = []
        for cluster in clusters:
            rep = max(cluster, key=lambda t: self._compute_threat_score(t))
            cluster_representatives.append(rep)
        
        # 전체 대표 위협 선택
        primary = max(cluster_representatives, key=lambda t: self._compute_threat_score(t))
        
        # 위협도 점수 계산
        primary_score = self._compute_threat_score(primary)
        
        # 위협 레벨 결정
        threat_level = ThreatLevel.LOW
        for level, thresh in sorted(self.threat_level_thresholds.items(), 
                                     key=lambda x: x[1], reverse=True):
            if primary_score >= thresh:
                threat_level = level
                break
        
        # 최적 기만 패턴 선택 (CL-02)
        recommended_pattern, deception_duration, pullup_linked = \
            self._select_deception_pattern(primary, threat_level)
        
        # 평가 결과 생성
        assessment = ThreatAssessment(
            threats=list(valid_tracks.values()),
            primary_threat_id=primary.track_id,
            recommended_pattern=recommended_pattern,
            deception_duration_s=deception_duration,
            pullup_linked=pullup_linked,
            threat_level=threat_level,
            assessment_time=now,
            mission_id=getattr(self, 'mission_id', ''),
        )
        
        # 히스토리 저장
        self.assessment_history.append(assessment)
        if len(self.assessment_history) > self.max_history:
            self.assessment_history.pop(0)
        
        return assessment
    
    def _cluster_tracks(self, tracks: Dict[int, ThreatTrack]) -> List[List[ThreatTrack]]:
        """단순 거리/속도 기반 클러스터링 (DBSCAN 간소화)"""
        if len(tracks) <= 1:
            return [list(tracks.values())]
        
        track_list = list(tracks.values())
        clusters = []
        visited: Set[int] = set()
        
        for i, t1 in enumerate(track_list):
            if t1.track_id in visited:
                continue
            
            cluster = [t1]
            visited.add(t1.track_id)
            
            for j, t2 in enumerate(track_list[i+1:], i+1):
                if t2.track_id in visited:
                    continue
                
                # 거리/속도 차이 확인
                pos_diff = np.linalg.norm(t1.position_ned - t2.position_ned)
                vel_diff = np.linalg.norm(t1.velocity_ned - t2.velocity_ned)
                
                if pos_diff <= self.cluster_distance_thresh and vel_diff <= self.cluster_velocity_thresh:
                    cluster.append(t2)
                    visited.add(t2.track_id)
            
            clusters.append(cluster)
        
        return clusters
    
    def _compute_threat_score(self, track: ThreatTrack) -> float:
        """
        위협도 점수 계산 (0~100)
        
        구성 요소:
        - RCSC 가중치 (레이더 위협): 0~30점
        - 근접도 (거리 역수): 0~40점  
        - 접근 속도 (양수=접근): 0~30점
        - 신뢰도 가중치
        """
        # RCSC 점수 (dBsm → 0~30, -10~40 dBsm 범위 가정)
        rcs_score = max(0, min(30, (track.rcs + 10) / 50 * 30))
        
        # 근접도 점수 (거리 0~200m → 40~0점)
        range_score = max(0, 40 * (1 - track.range_m / 200))
        
        # 접근 속도 점수 (0~50m/s → 0~30점)
        closure_score = max(0, min(30, track.closure_rate_mps / 50 * 30))
        
        # 신뢰도 가중 적용
        base_score = rcs_score + range_score + closure_score
        weighted_score = base_score * track.confidence
        
        return min(100, weighted_score)
    
    def _select_deception_pattern(self, primary: ThreatTrack, 
                                   threat_level: ThreatLevel) \
            -> tuple[DeceptionPattern, float, bool]:
        """CL-02 매핑 표 기반 최적 패턴 선택"""
        scores = self.deception_config.threat_pattern_scores
        
        # 위협 유형별 점수 가져오기
        type_scores = getattr(scores, primary.threat_type.value, 
                              getattr(scores, 'UNKNOWN', {}))
        
        if not type_scores:
            type_scores = getattr(scores, 'UNKNOWN', {})
        
        # 최고 점수 패턴 선택
        if type_scores:
            best_pattern_name = max(type_scores, key=type_scores.get)
            best_pattern = DeceptionPattern(best_pattern_name)
        else:
            best_pattern = DeceptionPattern.MULTI_PULSE
        
        # 위협 레벨에 따른 지속시간/풀업 연동 조정
        duration_map = {
            ThreatLevel.LOW: 8.0,
            ThreatLevel.MEDIUM: 10.0,
            ThreatLevel.HIGH: 12.0,
            ThreatLevel.CRITICAL: 15.0,
        }
        duration = duration_map.get(threat_level, 10.0)
        
        # CRITICAL 레벨이거나 매우 근접 시 풀업 연동
        pullup_linked = (threat_level == ThreatLevel.CRITICAL or 
                        primary.range_m < 100.0 or
                        primary.closure_rate_mps > 30.0)
        
        return best_pattern, duration, pullup_linked
    
    def get_latest_assessment(self) -> Optional[ThreatAssessment]:
        """최신 평가 결과 반환"""
        return self.assessment_history[-1] if self.assessment_history else None
    
    def get_active_threats(self) -> List[ThreatTrack]:
        """현재 활성 위협 목록"""
        return list(self.tracks.values())
    
    def set_mission_id(self, mission_id: str):
        """미션 ID 설정 (로그 연동용)"""
        self.mission_id = mission_id


# 편의 함수: 시뮬레이션 위협 주입용
async def inject_sim_threat(engine: ThreatAssessmentEngine, 
                           threat_type: ThreatType,
                           range_m: float, bearing_deg: float,
                           speed_mps: float, duration_s: float):
    """시뮬레이션 위협 주입 (테스트용)"""
    # 초기 위치 계산 (NED)
    bearing_rad = np.deg2rad(bearing_deg)
    pos_ned = np.array([
        range_m * np.cos(bearing_rad),  # North
        range_m * np.sin(bearing_rad),  # East
        -100.0  # Down (고도 100m)
    ])
    
    # 속도 벡터 (기체 방향으로 접근)
    vel_ned = np.array([
        -speed_mps * np.cos(bearing_rad),
        -speed_mps * np.sin(bearing_rad),
        0.0
    ])
    
    track_id = engine.add_track(
        threat_type=threat_type,
        position_ned=pos_ned,
        velocity_ned=vel_ned,
        confidence=0.9
    )
    
    # 지정된 시간 동안 업데이트
    start = time.time()
    while time.time() - start < duration_s and engine.running:
        # 위치 업데이트 (접근)
        elapsed = time.time() - start
        new_pos = pos_ned + vel_ned * elapsed
        engine.update_track(track_id, position_ned=new_pos)
        await asyncio.sleep(0.1)
    
    # 위협 제거
    engine.remove_track(track_id)