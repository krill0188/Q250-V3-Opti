"""Phase 5: 기만 검증 레이어 (CL-06)"""

import asyncio
from typing import List, Optional, Dict, Any
import numpy as np
from numpy.typing import NDArray

from .config import get_deception_config, DeceptionConfig
from .models import ValidationResult, DeceptionCommand, DeceptionPattern, ThreatTrack
from dive.trajectory.models import DiveTrajectory, TrajectoryPoint, DiveCommand
from dive.trajectory.config import DiveConfig
from dive.patterns import get_pattern, PatternParams
from collision_avoidance.apf_vo_core import APFVOCore, APFVOConfig


class DeceptionValidator:
    """
    기만 궤적 검증 레이어
    
    기능:
    - 다이브 하드 제약 검증 (속도/각도/고도/지속시간)
    - 충돌회피 연동: VO 콘 검사 (Phase 8 apf_vo_core 재사용)
    - 위반 시: 클램핑된 궤적 + ValidationResult(warning=True)
    - 풀업 연동 플래그 검사
    """
    
    def __init__(self, config: DeceptionConfig = None, dive_config: DiveConfig = None):
        self.config = config or get_deception_config()
        self.validator_config = self.config.deception.validator
        self.dive_config = dive_config
        
        # 충돌회피 엔진 (VO 검사용)
        self.apf_vo: Optional[APFVOCore] = None
        if self.validator_config.enable_vo_check:
            vo_config = APFVOConfig()
            vo_config.time_horizon = self.validator_config.vo_time_horizon_s
            self.apf_vo = APFVOCore(vo_config)
        
        # 검증 통계
        self.stats = {
            'total_validations': 0,
            'passed': 0,
            'warnings': 0,
            'violations': 0,
            'vo_conflicts': 0,
        }
    
    def set_dive_config(self, dive_config: DiveConfig):
        """다이브 설정 주입 (DiveController에서 호출)"""
        self.dive_config = dive_config
    
    def set_apf_vo(self, apf_vo: APFVOCore):
        """충돌회피 엔진 주입 (외부에서 생성된 인스턴스 재사용)"""
        self.apf_vo = apf_vo
    
    def validate(self, deception_cmd: DeceptionCommand, 
                 base_trajectory: DiveTrajectory,
                 vehicle_state: Any = None,  # VehicleState
                 obstacles: List[Any] = None) -> ValidationResult:
        """
        기만 명령 + 기본 궤적 → 검증 결과
        
        Args:
            deception_cmd: 기만 명령
            base_trajectory: 기본 다이브 궤적 (GeometricFallback 등)
            vehicle_state: 현재 기체 상태 (VO 검사용)
            obstacles: 장애물 리스트 (VO 검사용, Phase 8 형식)
        
        Returns:
            ValidationResult: 검증 결과 (클램핑된 궤적 포함)
        """
        self.stats['total_validations'] += 1
        
        warnings = []
        violations = []
        vo_conflicts = []
        clamped_traj = None
        
        # 1. 패턴 적용된 궤적 생성
        try:
            pattern = get_pattern(deception_cmd.pattern.value, self.dive_config)
            if pattern:
                pattern_params = PatternParams(params=deception_cmd.params)
                pattern_traj = pattern.generate(base_trajectory, pattern_params)
            else:
                pattern_traj = base_trajectory
                warnings.append(f"Pattern {deception_cmd.pattern.value} not found, using base trajectory")
        except Exception as e:
            warnings.append(f"Pattern generation failed: {e}")
            pattern_traj = base_trajectory
        
        # 2. 하드 제약 검증
        if self.validator_config.enable_hard_constraints:
            constraint_result = self._validate_constraints(pattern_traj, deception_cmd)
            warnings.extend(constraint_result.warnings)
            violations.extend(constraint_result.violations)
            
            # 위반 시 클램핑
            if constraint_result.violations and self.validator_config.clamp_on_violation:
                pattern_traj = self._clamp_trajectory(pattern_traj, constraint_result.violations)
                clamped_traj = pattern_traj
        
        # 3. VO 충돌 검사 (충돌회피 연동)
        if (self.validator_config.enable_vo_check and self.apf_vo and vehicle_state):
            vo_result = self._validate_vo(pattern_traj, vehicle_state, obstacles)
            warnings.extend(vo_result.warnings)
            vo_conflicts.extend(vo_result.vo_conflicts)
            
            # VO 충돌 시 클램핑
            if vo_result.vo_conflicts and self.validator_config.clamp_on_violation:
                pattern_traj = self._clamp_trajectory_vo(pattern_traj, vo_result.vo_conflicts)
                clamped_traj = pattern_traj
        
        # 4. 풀업 연동 플래그 검증
        if deception_cmd.pullup_linked:
            pullup_check = self._validate_pullup_link(pattern_traj, deception_cmd)
            warnings.extend(pullup_check.warnings)
            violations.extend(pullup_check.violations)
        
        # 결과 판정
        is_valid = len(violations) == 0 and len(vo_conflicts) == 0
        
        if is_valid:
            self.stats['passed'] += 1
        elif violations:
            self.stats['violations'] += 1
        else:
            self.stats['warnings'] += 1
        
        if vo_conflicts:
            self.stats['vo_conflicts'] += 1
        
        return ValidationResult(
            is_valid=is_valid,
            clamped_trajectory=clamped_traj if not is_valid else pattern_traj,
            warnings=warnings,
            violations=violations,
            vo_conflicts=vo_conflicts
        )
    
    def _validate_constraints(self, traj: DiveTrajectory, 
                             cmd: DeceptionCommand) -> ValidationResult:
        """다이브 하드 제약 검증"""
        warnings = []
        violations = []
        
        if not self.dive_config:
            return ValidationResult(is_valid=True, warnings=warnings, violations=violations)
        
        max_speed = self.dive_config.max_dive_speed_mps
        max_angle = np.deg2rad(self.dive_config.max_dive_angle_deg)
        min_pullup_alt = self.dive_config.min_pullup_alt_m
        max_duration = self.dive_config.max_dive_duration_s
        
        for i, point in enumerate(traj.points):
            # 속도 제약
            speed = np.linalg.norm(point.velocity)
            if speed > max_speed * 1.05:  # 5% 마진
                violations.append(f"Point {i}: speed {speed:.1f} > max {max_speed}")
            elif speed > max_speed:
                warnings.append(f"Point {i}: speed {speed:.1f} near max {max_speed}")
            
            # 각도 제약 (피치 각도 추정)
            if point.velocity[2] != 0 or np.linalg.norm(point.velocity[:2]) > 0:
                v_horiz = np.linalg.norm(point.velocity[:2])
                v_down = point.velocity[2]
                dive_angle = np.arctan2(abs(v_down), v_horiz) if v_horiz > 0 else np.pi/2
                if dive_angle > max_angle * 1.05:
                    violations.append(f"Point {i}: dive angle {np.rad2deg(dive_angle):.1f}° > max {np.rad2deg(max_angle):.1f}°")
                elif dive_angle > max_angle:
                    warnings.append(f"Point {i}: dive angle {np.rad2deg(dive_angle):.1f}° near max")
            
            # 고도 제약 (풀업 고도 미만에서 풀업 인덱스 이전)
            if i < traj.pullup_index and point.position[2] < -min_pullup_alt:
                violations.append(f"Point {i}: altitude {abs(point.position[2]):.1f}m < min pullup {min_pullup_alt}m")
        
        # 지속시간 제약
        if traj.get_duration() > max_duration * 1.05:
            violations.append(f"Duration {traj.get_duration():.1f}s > max {max_duration}s")
        elif traj.get_duration() > max_duration:
            warnings.append(f"Duration {traj.get_duration():.1f}s near max {max_duration}s")
        
        # 기만 명령 지속시간 제약
        max_deception = self.config.deception.max_deception_duration_s
        if cmd.duration_s > max_deception:
            violations.append(f"Deception duration {cmd.duration_s:.1f}s > max {max_deception}s")
        
        return ValidationResult(is_valid=len(violations)==0, warnings=warnings, violations=violations)
    
    def _validate_vo(self, traj: DiveTrajectory, 
                    vehicle_state: Any,
                    obstacles: List[Any] = None) -> ValidationResult:
        """VO 충돌 검사 (Phase 8 APFVOCore 재사용)"""
        warnings = []
        vo_conflicts = []
        
        try:
            # 현재 상태에서 장애물 VO 콘 계산
            # 간소화: 궤적의 각 포인트에서 향후 3초간 VO 검사
            check_points = traj.points[::5]  # 5개마다 샘플링 (성능)
            
            for point in check_points[:20]:  # 최대 20포인트만 검사
                # 임시 기체 상태 생성 (해당 포인트 위치/속도)
                temp_state = type(vehicle_state)(
                    position=point.position,
                    velocity=point.velocity,
                    attitude=vehicle_state.attitude if hasattr(vehicle_state, 'attitude') else np.zeros(3),
                    angular_velocity=vehicle_state.angular_velocity if hasattr(vehicle_state, 'angular_velocity') else np.zeros(3),
                    timestamp=point.timestamp,
                    lidar_forward=getattr(vehicle_state, 'lidar_forward', 100.0),
                    battery_pct=getattr(vehicle_state, 'battery_pct', 80.0)
                )
                
                # VO 검사 (장애물이 있는 경우만)
                if obstacles:
                    result = self.apf_vo.compute_avoidance(temp_state, obstacles)
                    if result.safety_status.value in ['CAUTION', 'CRITICAL']:
                        vo_conflicts.append(f"VO conflict at t={point.timestamp:.1f}s: {result.safety_status.value}")
                        warnings.append(f"Obstacle avoidance needed at trajectory point")
        
        except Exception as e:
            warnings.append(f"VO validation error: {e}")
        
        return ValidationResult(is_valid=len(vo_conflicts)==0, warnings=warnings, vo_conflicts=vo_conflicts)
    
    def _validate_pullup_link(self, traj: DiveTrajectory, 
                             cmd: DeceptionCommand) -> ValidationResult:
        """풀업 연동 플래그 검증"""
        warnings = []
        violations = []
        
        if not cmd.pullup_linked:
            return ValidationResult(is_valid=True)
        
        # 풀업 인덱스 이후에 기만 패턴이 계속되는지 확인
        if traj.pullup_index < len(traj.points) - 1:
            # 풀업 후에도 기만 패턴이 적용되는지 체크 (속도/가속도 불연속)
            pullup_point = traj.points[traj.pullup_index]
            next_point = traj.points[traj.pullup_index + 1] if traj.pullup_index + 1 < len(traj.points) else None
            
            if next_point:
                acc_change = np.linalg.norm(next_point.acceleration - pullup_point.acceleration)
                if acc_change > 50.0:  # 임계값
                    warnings.append(f"High acceleration change at pullup transition: {acc_change:.1f} m/s³")
        
        return ValidationResult(is_valid=True, warnings=warnings, violations=violations)
    
    def _clamp_trajectory(self, traj: DiveTrajectory, violations: List[str]) -> DiveTrajectory:
        """제약 위반 시 궤적 클램핑"""
        if not self.dive_config:
            return traj
        
        max_speed = self.dive_config.max_dive_speed_mps
        max_angle = np.deg2rad(self.dive_config.max_dive_angle_deg)
        
        clamped_points = []
        for point in traj.points:
            # 속도 클램핑
            speed = np.linalg.norm(point.velocity)
            if speed > max_speed:
                scale = max_speed / speed
                new_vel = point.velocity * scale
                new_acc = point.acceleration * scale
            else:
                new_vel = point.velocity
                new_acc = point.acceleration
            
            # 각도 클램핑 (피치)
            v_horiz = np.linalg.norm(new_vel[:2])
            v_down = new_vel[2]
            if v_horiz > 0:
                current_angle = np.arctan2(abs(v_down), v_horiz)
                if current_angle > max_angle:
                    # 속도 벡터 재조정
                    new_v_down = -v_horiz * np.tan(max_angle)
                    new_vel = np.array([new_vel[0], new_vel[1], new_v_down])
            
            clamped_points.append(TrajectoryPoint(
                position=point.position,
                velocity=new_vel,
                acceleration=new_acc,
                yaw=point.yaw,
                timestamp=point.timestamp
            ))
        
        return DiveTrajectory(
            points=clamped_points,
            method=traj.method + "_CLAMPED",
            constraints_satisfied=True,
            pullup_index=traj.pullup_index,
            generation_time_ms=traj.generation_time_ms
        )
    
    def _clamp_trajectory_vo(self, traj: DiveTrajectory, 
                            vo_conflicts: List[str]) -> DiveTrajectory:
        """VO 충돌 시 궤적 클램핑 (회피 기동 추가)"""
        # 단순화: 충돌 구간 속도 감소
        clamped_points = []
        for point in traj.points:
            new_vel = point.velocity * 0.7  # 30% 감속
            clamped_points.append(TrajectoryPoint(
                position=point.position,
                velocity=new_vel,
                acceleration=point.acceleration * 0.7,
                yaw=point.yaw,
                timestamp=point.timestamp
            ))
        
        return DiveTrajectory(
            points=clamped_points,
            method=traj.method + "_VO_CLAMPED",
            constraints_satisfied=True,
            pullup_index=traj.pullup_index,
            generation_time_ms=traj.generation_time_ms
        )
    
    def get_stats(self) -> Dict[str, Any]:
        return self.stats.copy()


# 편의 함수
def create_validator(dive_config: DiveConfig = None, 
                    config_path: str = "config/deception/deception_params.yaml") -> DeceptionValidator:
    from .config import get_deception_config
    config = get_deception_config(config_path)
    return DeceptionValidator(config, dive_config)