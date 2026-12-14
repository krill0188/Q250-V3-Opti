"""다이브 컨트롤러 - 메인 진입점"""

import asyncio
import time
from typing import Optional, Dict, Any, Callable

import numpy as np
from numpy.typing import NDArray

from .trajectory.models import VehicleState, DiveTrajectory, DiveCommand, DiveStatus
from .trajectory.config import DiveConfig, get_dive_config
from .trajectory.trajectory_engine import TrajectoryEngine, get_trajectory_engine
from .patterns import get_pattern, list_patterns, DivePattern
from .pullup import PullupController, get_pullup_controller
from .fsm import DiveFSM, DiveState
from .trajectory.config import get_dive_config


class DiveController:
    """
    다이브 어택 메인 컨트롤러
    
    구성요소 통합:
    - TrajectoryEngine: 궤적 생성 (MPC/LUT/Geometric)
    - PatternGenerator: 기만 패턴 오버레이
    - PullupController: 풀업 트리거/궤적
    - DiveFSM: 상태 머신
    - HardwareBridge: MAVSDK/MAVROS2 제어
    """
    
    def __init__(self, config: DiveConfig = None, hardware_bridge: Any = None):
        self.config = config or get_dive_config()
        self.hardware_bridge = hardware_bridge
        
        # 서브 시스템
        self.traj_engine = get_trajectory_engine(self.config)
        self.pullup_ctrl = get_pullup_controller(self.config)
        self.fsm = DiveFSM()
        
        # FSM 콜백 연결
        self.fsm.on_state_change = self._on_state_change
        
        # 활성 패턴
        self.active_pattern: Optional[DivePattern] = None
        self.current_traj: Optional[DiveTrajectory] = None
        self.traj_index = 0
        
        # 제어 루프
        self.control_rate = 20  # 20Hz (50ms)
        self.control_dt = 1.0 / self.control_rate
        self._running = False
        self._control_task: Optional[asyncio.Task] = None
        
        # 상태 콜백
        self.status_callback: Optional[Callable[[DiveStatus], None]] = None
        
        # 현재 명령
        self.current_cmd: Optional[DiveCommand] = None
        
        # 통계
        self.stats = {
            'commands_received': 0,
            'trajectories_generated': 0,
            'pullups_triggered': 0,
            'emergency_stops': 0
        }
    
    async def handle_command(self, cmd: DiveCommand):
        """다이브 명령 처리"""
        self.stats['commands_received'] += 1
        self.current_cmd = cmd
        
        if cmd.action == "START":
            await self._start_dive(cmd)
        elif cmd.action == "ABORT":
            await self._abort_dive()
        elif cmd.action == "PULLUP_NOW":
            await self._force_pullup()
    
    async def _start_dive(self, cmd: DiveCommand):
        """다이브 시작"""
        # 궤적 생성
        self.current_traj = self.traj_engine.generate(cmd)
        self.traj_index = 0
        
        # 기만 패턴 설정
        if cmd.pattern:
            self.active_pattern = get_pattern(cmd.pattern, self.config)
            if self.active_pattern:
                print(f"Deception pattern activated: {cmd.pattern}")
        
        # FSM 진입
        self.fsm.set_dive_command(True)
        self.pullup_ctrl.set_dive_start_time(time.time())
        self.pullup_ctrl.reset()
        
        # MAVSDK로 진입 웨이포인트 업로드 (비동기)
        if self.hardware_bridge:
            await self.hardware_bridge.upload_mission(self.current_traj)
        
        print(f"Dive started: alt={cmd.target_alt}m, angle={cmd.dive_angle_deg}deg, "
              f"speed={cmd.dive_speed_mps}m/s, pullup={cmd.pullup_alt}m")
    
    async def _abort_dive(self):
        """다이브 중단"""
        print("Dive aborted")
        self.fsm.set_emergency(True)
        
        if self.hardware_bridge:
            await self.hardware_bridge.emergency_stop()
        
        self.stats['emergency_stops'] += 1
    
    async def _force_pullup(self):
        """강제 풀업"""
        print("Force pullup commanded")
        self.fsm.set_pullup_triggered(True)
        self.stats['pullups_triggered'] += 1
    
    def _on_state_change(self, old_state: DiveState, new_state: DiveState):
        """FSM 상태 변경 콜백"""
        print(f"Dive state: {old_state.name} -> {new_state.name}")
        
        if new_state == DiveState.DIVE_EXECUTE:
            # 제어 루프 시작
            self._running = True
            self._control_task = asyncio.create_task(self._control_loop())
        
        elif new_state == DiveState.PULLUP:
            # 풀업 궤적 생성
            if self.current_cmd:
                # 비동기 함수를 태스크로 실행
                asyncio.create_task(self._generate_pullup_trajectory())
        
        elif new_state == DiveState.RECOVERY:
            # 회복 단계
            pass
        
        elif new_state == DiveState.IDLE:
            # 완전 정지
            self._running = False
            if self._control_task:
                self._control_task.cancel()
                self._control_task = None
            self.current_traj = None
            self.traj_index = 0
            self.active_pattern = None
            self.current_cmd = None
    
    async def _control_loop(self):
        """실시간 제어 루프 (20Hz)"""
        while self._running and self.fsm.get_state() in [DiveState.DIVE_EXECUTE, DiveState.PULLUP]:
            loop_start = time.time()
            
            try:
                # 1. 현재 기체 상태 획득
                state = await self._get_vehicle_state()
                
                # 2. 풀업 트리거 확인 (DIVE_EXECUTE 중에만)
                if self.fsm.get_state() == DiveState.DIVE_EXECUTE:
                    triggered, reason = self.pullup_ctrl.check_triggers(state)
                    if triggered:
                        self.fsm.set_pullup_triggered(True)
                        self.stats['pullups_triggered'] += 1
                        print(f"Pullup triggered: {reason}")
                
                # 3. 궤적 추종 (MAVROS2 속도/자세 세트포인트)
                if self.current_traj and self.traj_index < len(self.current_traj):
                    target = self.current_traj.points[self.traj_index]
                    
                    # 기만 패턴 오버레이 (DIVE_EXECUTE 중에만)
                    if (self.active_pattern and 
                        self.fsm.get_state() == DiveState.DIVE_EXECUTE):
                        # 패턴 파라미터 구성
                        from .patterns import PatternParams
                        base_params = (self.current_cmd.pattern_params 
                                      if self.current_cmd and self.current_cmd.pattern_params 
                                      else {})
                        pattern_params = PatternParams(params={
                            **base_params,
                            'pulse_index': self.traj_index,
                            'pulse_progress': self.traj_index / len(self.current_traj)
                        })
                        target = self.active_pattern.generate(
                            DiveTrajectory(points=[target], method="PATTERN", 
                                          constraints_satisfied=True, pullup_index=0, 
                                          generation_time_ms=0),
                            pattern_params
                        ).points[0]
                    
                    # MAVROS2로 세트포인트 전송
                    if self.hardware_bridge:
                        await self.hardware_bridge.send_velocity_setpoint(target)
                    
                    self.traj_index += 1
                else:
                    # 궤적 완료
                    if self.fsm.get_state() == DiveState.DIVE_EXECUTE:
                        self.fsm.set_trajectory_complete(True)
                    elif self.fsm.get_state() == DiveState.PULLUP:
                        if self.pullup_ctrl.is_pullup_complete(state):
                            self.fsm.set_pullup_complete(True)
                
                # 4. FSM 업데이트
                self.fsm.update()
                
                # 5. 상태 피드백 발행
                self._publish_status(state)
                
            except Exception as e:
                print(f"Control loop error: {e}")
            
            # 루프 주기 유지
            elapsed = time.time() - loop_start
            sleep_time = max(0, self.control_dt - elapsed)
            if sleep_time > 0:
                await asyncio.sleep(sleep_time)
    
    async def _get_vehicle_state(self) -> VehicleState:
        """기체 상태 획득 (하드웨어 브릿지 또는 시뮬레이션)"""
        if self.hardware_bridge:
            return await self.hardware_bridge.get_vehicle_state()
        else:
            # 시뮬레이션용 더미 상태
            return VehicleState(
                position=np.array([0.0, 0.0, -100.0]),
                velocity=np.array([10.0, 0.0, -20.0]),
                attitude=np.array([0.0, -0.5, 0.0]),
                angular_velocity=np.array([0.0, 0.0, 0.0]),
                timestamp=time.time(),
                lidar_forward=100.0,
                battery_pct=80.0
            )
    
    def _publish_status(self, state: VehicleState):
        """상태 피드백 발행"""
        status = DiveStatus(
            state=self.fsm.get_state(),
            current_alt=state.altitude,
            target_alt=self.current_cmd.target_alt if self.current_cmd else 0,
            dive_angle_deg=0,  # 계산 필요
            current_speed_mps=state.speed,
            trajectory_method=self.current_traj.method if self.current_traj else "NONE",
            active_pattern=self.active_pattern.name if self.active_pattern else None,
            pullup_triggered=self.pullup_ctrl.is_pullup_triggered(),
            time_to_pullup=0,  # 계산 필요
            constraints_ok=True
        )
        
        if self.status_callback:
            try:
                self.status_callback(status)
            except Exception as e:
                print(f"Status callback error: {e}")
    
    def get_status(self) -> DiveStatus:
        """현재 상태 반환"""
        state = asyncio.run(self._get_vehicle_state()) if hasattr(asyncio, 'run') else None
        return self._publish_status(state) if state else DiveStatus(
            state=self.fsm.get_state(),
            current_alt=0, target_alt=0, dive_angle_deg=0,
            current_speed_mps=0, trajectory_method="NONE",
            active_pattern=None, pullup_triggered=False,
            time_to_pullup=0, constraints_ok=True
        )
    
    def get_stats(self) -> Dict[str, Any]:
        """통계 반환"""
        return {
            **self.stats,
            'fsm_state': self.fsm.get_state_name(),
            'time_in_state': self.fsm.get_time_in_state(),
            'traj_engine': self.traj_engine.get_stats(),
            'pullup_controller': self.pullup_ctrl.get_trigger_status()
        }
    
    def shutdown(self):
        """종료"""
        self._running = False
        if self._control_task:
            self._control_task.cancel()

    async def _generate_pullup_trajectory(self):
        """풀업 궤적 비동기 생성"""
        state = await self._get_vehicle_state()
        self.current_traj = self.pullup_ctrl.generate_pullup_trajectory(state, self.current_cmd)
        self.traj_index = 0
        self.active_pattern = None  # 풀업 중 기만 패턴 비활성화


# 편의 함수
async def run_dive_attack(cmd: DiveCommand, 
                         hardware_bridge: Any = None,
                         config: DiveConfig = None) -> DiveTrajectory:
    """다이브 어택 원클릭 실행"""
    controller = DiveController(config, hardware_bridge)
    await controller.handle_command(cmd)
    
    # 완료 대기
    while controller.fsm.get_state() != DiveState.IDLE:
        await asyncio.sleep(0.1)
    
    return controller.current_traj