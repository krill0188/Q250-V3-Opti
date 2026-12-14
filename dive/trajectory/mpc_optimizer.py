"""MPC 궤적 최적화기 (CVXPY + OSQP)"""

import time
import numpy as np
from numpy.typing import NDArray
from typing import Optional, Tuple
from dataclasses import dataclass

from .config import get_dive_config, DiveConfig
from .models import DiveTrajectory, TrajectoryPoint, VehicleState, DiveCommand


# CVXPY 조건부 임포트
try:
    import cvxpy as cp
    CVXPY_AVAILABLE = True
except ImportError:
    cp = None
    CVXPY_AVAILABLE = False


@dataclass
class MPCSolution:
    """MPC 해"""
    states: NDArray[np.float64]      # (N+1, 9) - x,y,z,vx,vy,vz,roll,pitch,yaw
    controls: NDArray[np.float64]    # (N, 4) - thrust, tx, ty, tz
    solve_time_ms: float
    status: str
    cost: float


class MPCOptimizer:
    """
    MPC 기반 다이브 궤적 최적화
    
    상태: x = [x, y, z, vx, vy, vz, roll, pitch, yaw] (9차원)
    제어: u = [thrust, torque_x, torque_y, torque_z] (4차원)
    
    선형화된 6DOF 동역학:
    x_{k+1} = A x_k + B u_k
    
    목적함수: min Σ(x'Qx + u'Ru) + x_N'P x_N
    제약: 상태/제어 범위, 동역학
    """
    
    def __init__(self, config: Optional[DiveConfig] = None):
        if not CVXPY_AVAILABLE:
            raise ImportError("MPCOptimizer requires cvxpy. Install: pip install cvxpy")
        
        self.config = config or get_dive_config()
        self.dt = self.config.mpc.dt
        self.N = self.config.mpc.horizon_steps
        
        # 가중치 행렬
        self.Q = np.diag(self.config.mpc.state_weights)
        self.R = np.diag(self.config.mpc.control_weights)
        self.P = self.Q * 10  # 종단 가중치
        
        # 제약 범위
        self.max_speed = self.config.max_dive_speed_mps
        self.max_angle = np.deg2rad(self.config.max_dive_angle_deg)
        self.min_pullup_alt = self.config.min_pullup_alt_m
        
        # 동역학 행렬 (선형화된 호버링 근처)
        self._setup_dynamics()
        
        # CVXPY 문제 사전 정의 (warm-start용)
        self._setup_qp()
        
        # 이전 해 캐시 (warm-start)
        self._prev_solution: Optional[MPCSolution] = None
    
    def _setup_dynamics(self):
        """선형화된 동역학 행렬 A, B 구성"""
        # 단순화: 위치/속도 이중 적분기 + 자세 1차 지연
        # 상태: [x, y, z, vx, vy, vz, roll, pitch, yaw]
        # 제어: [thrust, torque_x, torque_y, torque_z]
        
        g = 9.80665
        dt = self.dt
        
        # A 행렬 (9x9)
        self.A = np.eye(9)
        self.A[0, 3] = dt   # x += vx*dt
        self.A[1, 4] = dt   # y += vy*dt
        self.A[2, 5] = dt   # z += vz*dt
        self.A[3, 6] = -g * dt  # vx += -g*roll*dt (소각도 근사)
        self.A[4, 7] = g * dt   # vy += g*pitch*dt
        # 자세: 1차 지연 모델
        tau_att = 0.2  # 자세 시정수
        self.A[6, 6] = 1 - dt/tau_att  # roll
        self.A[7, 7] = 1 - dt/tau_att  # pitch
        self.A[8, 8] = 1 - dt/tau_att  # yaw
        
        # B 행렬 (9x4)
        self.B = np.zeros((9, 4))
        mass = 2.0  # kg (추정)
        self.B[5, 0] = dt / mass  # vz += thrust/mass * dt
        J = np.diag([0.02, 0.02, 0.03])  # 관성 모멘트 추정
        self.B[6, 1] = dt / J[0, 0]  # roll torque
        self.B[7, 2] = dt / J[1, 1]  # pitch torque
        self.B[8, 3] = dt / J[2, 2]  # yaw torque
    
    def _setup_qp(self):
        """CVXPY QP 문제 정의 (변수/파라미터/제약/목적함수)"""
        N = self.N
        n_x, n_u = 9, 4
        
        # 변수
        self.x_var = cp.Variable((N + 1, n_x))
        self.u_var = cp.Variable((N, n_u))
        
        # 파라미터 (초기 상태, 목표)
        self.x0_param = cp.Parameter(n_x)
        self.target_pos = cp.Parameter(3)
        self.target_vel = cp.Parameter(3)
        self.target_yaw = cp.Parameter(1)
        
        # 목적함수 구성
        cost = 0
        for k in range(N):
            # 상태 비용 (목표 추종)
            state_err = self.x_var[k] - cp.hstack([self.target_pos, self.target_vel, 
                                                    cp.Variable(3), self.target_yaw])
            cost += cp.quad_form(state_err, self.Q)
            # 제어 비용
            cost += cp.quad_form(self.u_var[k], self.R)
        
        # 종단 비용
        state_err_N = self.x_var[N] - cp.hstack([self.target_pos, self.target_vel,
                                                  cp.Variable(3), self.target_yaw])
        cost += cp.quad_form(state_err_N, self.P)
        
        self.objective = cp.Minimize(cost)
        
        # 제약조건
        constraints = []
        
        # 초기 상태
        constraints.append(self.x_var[0] == self.x0_param)
        
        # 동역학
        for k in range(N):
            constraints.append(self.x_var[k + 1] == self.A @ self.x_var[k] + self.B @ self.u_var[k])
        
        # 상태 제약
        for k in range(N + 1):
            # 속도 제한
            constraints.append(cp.norm(self.x_var[k, 3:6], 2) <= self.max_speed)
            # 자세 제한 (roll, pitch)
            constraints.append(self.x_var[k, 6] >= -self.max_angle)
            constraints.append(self.x_var[k, 6] <= self.max_angle)
            constraints.append(self.x_var[k, 7] >= -self.max_angle)
            constraints.append(self.x_var[k, 7] <= self.max_angle)
            # 고도 제한 (풀업 고도 이상 유지)
            constraints.append(self.x_var[k, 2] <= -self.min_pullup_alt)
        
        # 제어 제약
        for k in range(N):
            constraints.append(self.u_var[k, 0] >= 0)      # thrust >= 0
            constraints.append(self.u_var[k, 0] <= 30)     # thrust <= 30N
            constraints.append(cp.norm(self.u_var[k, 1:], 2) <= 5.0)  # 토크 제한
        
        self.constraints = constraints
        self.problem = cp.Problem(self.objective, constraints)
    
    def solve(self, x0: NDArray[np.float64], target_pos: NDArray[np.float64],
              target_vel: NDArray[np.float64], target_yaw: float) -> Optional[MPCSolution]:
        """MPC 최적화 실행"""
        start_time = time.perf_counter()
        
        # 파라미터 업데이트
        self.x0_param.value = x0
        self.target_pos.value = target_pos
        self.target_vel.value = target_vel
        self.target_yaw.value = np.array([target_yaw])
        
        # Warm-start: 이전 해가 있으면 초기값으로 사용
        if self._prev_solution is not None:
            # 상태/제어 시프트
            self.x_var.value = np.vstack([self._prev_solution.states[1:], 
                                          self._prev_solution.states[-1:]])
            self.u_var.value = np.vstack([self._prev_solution.controls[1:],
                                          self._prev_solution.controls[-1:]])
        
        try:
            self.problem.solve(solver=cp.OSQP, warm_start=True, verbose=False)
        except Exception as e:
            print(f"MPC solve failed: {e}")
            return None
        
        solve_time = (time.perf_counter() - start_time) * 1000  # ms
        
        if self.problem.status not in ["optimal", "optimal_inaccurate"]:
            print(f"MPC solve status: {self.problem.status}")
            return None
        
        # 해 추출
        states = self.x_var.value
        controls = self.u_var.value
        cost = self.problem.value
        
        solution = MPCSolution(
            states=states,
            controls=controls,
            solve_time_ms=solve_time,
            status=self.problem.status,
            cost=cost
        )
        
        self._prev_solution = solution
        return solution
    
    def solution_to_trajectory(self, solution: MPCSolution, 
                               pullup_alt: float) -> DiveTrajectory:
        """MPC 해를 DiveTrajectory로 변환"""
        states = solution.states
        N = len(states) - 1
        
        points = []
        pullup_index = N  # 기본값
        
        for i in range(N + 1):
            pos = states[i, :3].copy()
            vel = states[i, 3:6].copy()
            acc = np.zeros(3)  # 가속도는 별도 계산 필요
            
            # 가속도 근사 (제어 입력에서)
            if i < N:
                u = solution.controls[i]
                acc[2] = u[0] / 2.0 - 9.80665  # 단순화
            
            yaw = float(states[i, 8])
            timestamp = i * self.dt
            
            # 풀업 인덱스 찾기 (고도가 pullup_alt 이하인 첫 지점)
            if pullup_index == N and -pos[2] <= pullup_alt:
                pullup_index = i
            
            points.append(TrajectoryPoint(
                position=pos,
                velocity=vel,
                acceleration=acc,
                yaw=yaw,
                timestamp=timestamp
            ))
        
        return DiveTrajectory(
            points=points,
            method="MPC",
            constraints_satisfied=True,
            pullup_index=pullup_index,
            generation_time_ms=solution.solve_time_ms
        )
    
    def generate(self, current_state: VehicleState, 
                 cmd) -> Optional[DiveTrajectory]:
        """다이브 궤적 생성 (메인 인터페이스)"""
        # 현재 상태를 MPC 상태로 변환
        x0 = np.hstack([
            current_state.position,
            current_state.velocity,
            current_state.attitude  # roll, pitch, yaw
        ])
        
        # 목표 상태: 다이브 각도/속도 방향으로
        dive_angle = np.deg2rad(cmd.dive_angle_deg)
        target_vel_mag = cmd.dive_speed_mps
        
        # 현재 yaw 유지하며 다이브 방향 설정
        target_vel = np.array([
            target_vel_mag * np.cos(current_state.attitude[2]),
            target_vel_mag * np.sin(current_state.attitude[2]),
            target_vel_mag * np.sin(dive_angle)  # Down 성분
        ])
        
        target_pos = current_state.position + target_vel * 10  # 10초 후 예측 위치
        
        solution = self.solve(x0, target_pos, target_vel, current_state.attitude[2])
        
        if solution is None:
            return None
        
        return self.solution_to_trajectory(solution, cmd.pullup_alt)