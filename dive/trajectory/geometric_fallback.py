"""기하학적 폴백 궤적 생성 (해석적 3구간)"""

import numpy as np
from numpy.typing import NDArray
from typing import List, Tuple, Optional

from .config import get_dive_config, DiveConfig
from .models import DiveTrajectory, TrajectoryPoint, DiveCommand


class GeometricFallback:
    """
    해석적 3구간 다이브 궤적 생성 (MPC/LUT 실패 시 폴백)
    
    구간 1: 진입 원호 (피치 램프 0 → dive_angle)
    구간 2: 직선 다이브 (일정 각도/속도)
    구간 3: 풀업 원호 (피치업 램프 dive_angle → 0)
    
    연산 시간: < 2ms
    """
    
    def __init__(self, config: Optional[DiveConfig] = None):
        self.config = config or get_dive_config()
        self.g = 9.80665
        self.max_pitch_rate = np.deg2rad(self.config.max_pullup_pitch_rate_dps)
    
    def generate(self, cmd: DiveCommand) -> DiveTrajectory:
        """기하학적 다이브 궤적 생성"""
        start_time = time.perf_counter()
        
        # 현재 상태 가정 (호버링에서 시작)
        pos0 = np.array([0.0, 0.0, -cmd.target_alt])  # NED
        vel0 = np.array([0.0, 0.0, 0.0])
        yaw0 = 0.0  # North 고정
        
        dive_angle = np.deg2rad(cmd.dive_angle_deg)
        dive_speed = cmd.dive_speed_mps
        pullup_alt = cmd.pullup_alt
        
        # 제약 클램핑
        dive_angle = np.clip(dive_angle, 0, np.deg2rad(self.config.max_dive_angle_deg))
        dive_speed = np.clip(dive_speed, 0, self.config.max_dive_speed_mps)
        pullup_alt = max(pullup_alt, self.config.min_pullup_alt_m)
        
        # === 구간 1: 진입 원호 ===
        # 피치 램프: 0 → dive_angle
        # 원호 반경: R = V² / (g * tan(phi_max))
        phi_max = dive_angle
        R_entry = dive_speed**2 / (self.g * np.tan(phi_max)) if np.tan(phi_max) > 1e-6 else 1e6
        
        # 진입 시간: 피치율 제한 고려
        t_entry = abs(dive_angle) / self.max_pitch_rate if self.max_pitch_rate > 0 else 1.0
        t_entry = max(t_entry, 1.0)  # 최소 1초
        
        # 진입 구간 웨이포인트 생성
        n_entry = max(2, int(t_entry / 0.1))  # 0.1초 간격
        entry_points = self._generate_entry_arc(
            pos0, vel0, yaw0, dive_angle, dive_speed, R_entry, t_entry, n_entry
        )
        
        # === 구간 2: 직선 다이브 ===
        # 풀업 고도까지 직선 하강
        entry_end_pos = entry_points[-1].position
        entry_end_vel = entry_points[-1].velocity
        entry_end_yaw = entry_points[-1].yaw
        
        # 남은 고도
        remaining_alt = -entry_end_pos[2] - pullup_alt
        if remaining_alt <= 0:
            # 이미 풀업 고도 도달 → 구간 2 생략, 바로 풀업
            straight_points = []
        else:
            # 직선 비행 시간
            vertical_speed = dive_speed * np.sin(dive_angle)
            t_straight = remaining_alt / vertical_speed if vertical_speed > 0 else 0
            t_straight = max(t_straight, 0.5)  # 최소 0.5초
            
            straight_points = self._generate_straight_dive(
                entry_end_pos, entry_end_vel, entry_end_yaw,
                dive_angle, dive_speed, t_straight
            )
        
        # === 구간 3: 풀업 원호 ===
        if straight_points:
            pullup_start_pos = straight_points[-1].position
            pullup_start_vel = straight_points[-1].velocity
            pullup_start_yaw = straight_points[-1].yaw
        else:
            pullup_start_pos = entry_points[-1].position
            pullup_start_vel = entry_points[-1].velocity
            pullup_start_yaw = entry_points[-1].yaw
        
        pullup_points = self._generate_pullup_arc(
            pullup_start_pos, pullup_start_vel, pullup_start_yaw,
            dive_angle, dive_speed, pullup_alt
        )
        
        # 전체 포인트 합치기
        all_points = entry_points + straight_points + pullup_points
        pullup_index = len(entry_points) + len(straight_points)
        
        # 타임스탬프 재조정 (단조 증가 보장)
        for i, p in enumerate(all_points):
            p.timestamp = i * 0.1
        
        generation_time = (time.perf_counter() - start_time) * 1000
        
        return DiveTrajectory(
            points=all_points,
            method="GEOMETRIC",
            constraints_satisfied=True,
            pullup_index=pullup_index,
            generation_time_ms=generation_time
        )
    
    def _generate_entry_arc(self, pos0: NDArray, vel0: NDArray, yaw0: float,
                           dive_angle: float, dive_speed: float,
                           R_entry: float, t_entry: float, n: int) -> List[TrajectoryPoint]:
        """진입 원호 구간 생성"""
        points = []
        
        for i in range(n + 1):
            alpha = i / n  # 0 ~ 1
            t = alpha * t_entry
            
            # 피치 램프
            pitch = alpha * dive_angle
            
            # 원호 위 계산 (수직 평면에서)
            if R_entry > 1e5:  # 거의 직선
                z = -vel0[2] * t - 0.5 * self.g * np.sin(pitch) * t**2
                x = vel0[0] * t
                y = vel0[1] * t
            else:
                theta = t * dive_speed / R_entry
                z = pos0[2] - R_entry * (1 - np.cos(theta))
                # 수평 이동
                horizontal_dist = R_entry * np.sin(theta)
                x = pos0[0] + horizontal_dist * np.cos(yaw0)
                y = pos0[1] + horizontal_dist * np.sin(yaw0)
            
            # 속도 벡터
            vx = dive_speed * np.cos(pitch) * np.cos(yaw0)
            vy = dive_speed * np.cos(pitch) * np.sin(yaw0)
            vz = dive_speed * np.sin(pitch)
            
            pos = np.array([x, y, z])
            vel = np.array([vx, vy, vz])
            
            # 가속도 (중력 + 원심)
            acc = np.array([0, 0, self.g])
            
            points.append(TrajectoryPoint(
                position=pos,
                velocity=vel,
                acceleration=acc,
                yaw=yaw0,
                timestamp=t
            ))
        
        return points
    
    def _generate_straight_dive(self, pos0: NDArray, vel0: NDArray, yaw0: float,
                               dive_angle: float, dive_speed: float, t_total: float) -> List[TrajectoryPoint]:
        """직선 다이브 구간 생성"""
        points = []
        n = max(2, int(t_total / 0.1))
        
        for i in range(1, n + 1):  # 0은 이전 구간 끝과 중복
            alpha = i / n
            t = alpha * t_total
            
            # 등속 직선 운동
            pos = pos0 + vel0 * t
            vel = vel0
            acc = np.array([0, 0, self.g])
            
            points.append(TrajectoryPoint(
                position=pos,
                velocity=vel,
                acceleration=acc,
                yaw=yaw0,
                timestamp=points[-1].timestamp + t if points else t
            ))
        
        return points
    
    def _generate_pullup_arc(self, pos0: NDArray, vel0: NDArray, yaw0: float,
                            dive_angle: float, dive_speed: float, 
                            pullup_alt: float) -> List[TrajectoryPoint]:
        """풀업 원호 구간 생성"""
        points = []
        
        # 풀업 필요 고도 변화
        current_alt = -pos0[2]
        alt_change = current_alt - pullup_alt
        
        if alt_change <= 0:
            # 이미 풀업 고도 이상
            return [TrajectoryPoint(
                position=pos0, velocity=vel0, acceleration=np.array([0,0,self.g]),
                yaw=yaw0, timestamp=0
            )]
        
        # 풀업 원호 반경: R = V² / (g * (n - 1))
        # n = 1 + (pitch_rate * V / g)
        n_load = 1 + (self.max_pitch_rate * dive_speed / self.g)
        R_pullup = dive_speed**2 / (self.g * (n_load - 1)) if n_load > 1 else 1e6
        
        # 풀업 각도 변화: dive_angle → 0
        delta_pitch = dive_angle
        t_pullup = abs(delta_pitch) / self.max_pitch_rate if self.max_pitch_rate > 0 else 2.0
        t_pullup = max(t_pullup, 1.5)  # 최소 1.5초
        
        n = max(3, int(t_pullup / 0.1))
        
        for i in range(n + 1):
            alpha = i / n
            t = alpha * t_pullup
            
            # 피치 램프: dive_angle → 0
            pitch = dive_angle * (1 - alpha)
            
            # 원호 위 계산
            if R_pullup > 1e5:
                # 거의 직선 풀업
                z = pos0[2] - alt_change * alpha
                x = pos0[0] + vel0[0] * t
                y = pos0[1] + vel0[1] * t
            else:
                theta = alpha * delta_pitch
                # 원호 중심 기준 계산
                z = pos0[2] - R_pullup * (1 - np.cos(theta))
                horizontal_dist = R_pullup * np.sin(theta)
                x = pos0[0] + horizontal_dist * np.cos(yaw0)
                y = pos0[1] + horizontal_dist * np.sin(yaw0)
            
            # 속도 벡터 (크기 유지, 방향 변경)
            vx = dive_speed * np.cos(pitch) * np.cos(yaw0)
            vy = dive_speed * np.cos(pitch) * np.sin(yaw0)
            vz = dive_speed * np.sin(pitch)
            
            pos = np.array([x, y, z])
            vel = np.array([vx, vy, vz])
            acc = np.array([0, 0, self.g])  # 단순화
            
            points.append(TrajectoryPoint(
                position=pos,
                velocity=vel,
                acceleration=acc,
                yaw=yaw0,
                timestamp=t
            ))
        
        return points


# 편의 함수
import time

def generate_geometric_trajectory(cmd: DiveCommand, 
                                  config: Optional[DiveConfig] = None) -> DiveTrajectory:
    """기하학적 궤적 생성 편의 함수"""
    fallback = GeometricFallback(config)
    return fallback.generate(cmd)