"""통합 궤적 엔진 (MPC/LUT/Geometric 자동 선택)"""

import time
from typing import Optional, Dict, Any

import numpy as np

from .config import get_dive_config, DiveConfig
from .models import DiveTrajectory, VehicleState, DiveCommand
from .mpc_optimizer import MPCOptimizer, MPCSolution
from .lut_cache import LUTCache
from .geometric_fallback import GeometricFallback, generate_geometric_trajectory


class TrajectoryEngine:
    """
    다이브 궤적 통합 생성 엔진
    
    자동 선택 로직:
    1. LUT 캐시 조회 → 히트 시 즉시 반환
    2. 시간 여유 충분 (추정 다이브 시간 > 2초) → MPC 시도
    3. MPC 성공 및 제약 만족 → LUT 저장 후 반환
    4. 그 외 → 기하학적 폴백
    """
    
    def __init__(self, config: Optional[DiveConfig] = None):
        self.config = config or get_dive_config()
        
        # 서브 컴포넌트 초기화
        self.mpc = MPCOptimizer(self.config)
        self.lut = LUTCache(self.config)
        self.geo = GeometricFallback(self.config)
        
        # 통계
        self.stats = {
            'lut_hits': 0,
            'mpc_success': 0,
            'mpc_failed': 0,
            'geo_fallback': 0,
            'total_requests': 0
        }
    
    def generate(self, cmd: DiveCommand, 
                 current_state: Optional[VehicleState] = None) -> DiveTrajectory:
        """
        다이브 궤적 생성 (메인 인터페이스)
        
        Args:
            cmd: 다이브 명령 (목표 고도, 각도, 속도, 풀업 고도 등)
            current_state: 현재 기체 상태 (MPC용, None 시 기본값 사용)
        
        Returns:
            DiveTrajectory: 생성된 궤적
        """
        self.stats['total_requests'] += 1
        start_time = time.perf_counter()
        
        # 기본 상태 생성 (제공되지 않은 경우)
        if current_state is None:
            current_state = VehicleState(
                position=np.array([0.0, 0.0, -cmd.target_alt]),
                velocity=np.array([0.0, 0.0, 0.0]),
                attitude=np.array([0.0, 0.0, 0.0]),
                angular_velocity=np.array([0.0, 0.0, 0.0]),
                timestamp=time.time()
            )
        
        # 1. LUT 캐시 조회
        traj = self.lut.get(cmd.target_alt, cmd.dive_angle_deg, 
                           cmd.dive_speed_mps, cmd.pullup_alt)
        if traj is not None:
            self.stats['lut_hits'] += 1
            traj.generation_time_ms = (time.perf_counter() - start_time) * 1000
            return traj
        
        # 2. 시간 여유 추정
        # 다이브 시간 ≈ (진입고도 - 풀업고도) / (속도 * sin(각도))
        dive_angle_rad = np.deg2rad(cmd.dive_angle_deg)
        vertical_speed = cmd.dive_speed_mps * np.sin(dive_angle_rad)
        if vertical_speed > 0:
            estimated_dive_time = (cmd.target_alt - cmd.pullup_alt) / vertical_speed
        else:
            estimated_dive_time = float('inf')
        
        # 3. MPC 시도 (시간 여유 ≥ 2초)
        if estimated_dive_time >= 2.0:
            traj = self._try_mpc(current_state, cmd)
            if traj is not None and traj.constraints_satisfied:
                self.stats['mpc_success'] += 1
                # LUT에 저장
                self.lut.put(cmd.target_alt, cmd.dive_angle_deg,
                           cmd.dive_speed_mps, cmd.pullup_alt, traj)
                traj.generation_time_ms = (time.perf_counter() - start_time) * 1000
                return traj
            else:
                self.stats['mpc_failed'] += 1
        
        # 4. 기하학적 폴백
        self.stats['geo_fallback'] += 1
        traj = generate_geometric_trajectory(cmd, self.config)
        traj.generation_time_ms = (time.perf_counter() - start_time) * 1000
        return traj
    
    def _try_mpc(self, current_state: VehicleState, 
                 cmd: DiveCommand) -> Optional[DiveTrajectory]:
        """MPC 궤적 생성 시도"""
        try:
            return self.mpc.generate(current_state, cmd)
        except Exception as e:
            print(f"MPC generation failed: {e}")
            return None
    
    def get_stats(self) -> Dict[str, Any]:
        """엔진 통계 반환"""
        total = self.stats['total_requests']
        lut = self.lut.get_stats()
        return {
            **self.stats,
            'lut_hit_rate': lut['hit_rate'],
            'lut_entries': lut['entries'],
            'lut_hits': lut['hits'],
            'lut_misses': lut['misses']
        }
    
    def reset_stats(self):
        """통계 리셋"""
        for k in self.stats:
            self.stats[k] = 0


# 전역 엔진 인스턴스 (싱글톤)
_engine: Optional['TrajectoryEngine'] = None


def get_trajectory_engine(config: Optional[DiveConfig] = None) -> 'TrajectoryEngine':
    """전역 궤적 엔진 인스턴스 반환"""
    global _engine
    if _engine is None:
        _engine = TrajectoryEngine(config)
    return _engine


def reset_trajectory_engine():
    """엔진 리셋 (테스트용)"""
    global _engine
    _engine = None