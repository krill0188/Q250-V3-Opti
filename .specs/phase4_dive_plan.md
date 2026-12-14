# Phase 4: 다이브 어택 - 기술적 구현 계획 (SpecKit /plan)

> **기준**: `.specs/phase4_dive_spec.md` + `.specs/phase4_dive_clarify.md`
> **승인 사항**: CL-01~09 확정, OQ-01:A(20스텝), OQ-02:B(온디맨드), OQ-03:A(순차+블렌딩), OQ-04:A(30°/s)

---

## 1. 기술 스택 확정

| 계층 | 기술 | 버전 | 비고 |
|------|------|------|------|
| **언어** | Python | 3.11+ | 타입 힌트 필수 |
| **최적화** | CVXPY + OSQP | 1.4+ / 0.6+ | MPC QP 솔버 |
| **수치해석** | NumPy, SciPy | 1.24+ / 1.11+ | 기하학적 폴백, LUT |
| **통신** | MAVSDK 0.54+, MAVROS2 | 최신 | 듀얼 브릿지 |
| **시뮬레이션** | Gazebo Harmonic + PX4 v1.15 | - | SITL 검증 |
| **테스트** | pytest + pytest-asyncio | 7.4+ / 0.21+ | 비동기 테스트 |
| **설정** | Pydantic v2 + YAML | 2.5+ / 6.0+ | 스키마 검증 |

---

## 2. 아키텍처 개요

```
┌─────────────────────────────────────────────────────────────────┐
│                    Dive Attack System                           │
├─────────────────────────────────────────────────────────────────┤
│  DiveController (FSM)                                           │
│  ├── TrajectoryEngine                                           │
│  │   ├── MPC_Optimizer (CVXPY/OSQP)                            │
│  │   ├── LUT_Cache (LRU + JSON persistence)                    │
│  │   └── GeometricFallback (Analytical)                        │
│  ├── PatternGenerator                                           │
│  │   ├── SpiralDivePattern                                     │
│  │   ├── SineDivePattern                                       │
│  │   ├── RandomJinkPattern                                     │
│  │   ├── FakeCrashPattern                                      │
│  │   └── MultiPulsePattern                                     │
│  ├── PullupController                                           │
│  │   ├── AltitudeTrigger                                       │
│  │   ├── LidarTrigger                                          │
│  │   ├── TimeTrigger                                           │
│  │   └── TerrainTrigger (stub)                                 │
│  └── ConstraintChecker                                          │
├─────────────────────────────────────────────────────────────────┤
│  Hardware Bridge Interface                                      │
│  ├── MAVSDK: Mission upload, ARM/TAKEOFF/LAND, Mode control   │
│  └── MAVROS2: /setpoint_velocity/cmd_vel (20Hz), attitude     │
├─────────────────────────────────────────────────────────────────┤
│  Safety Gate Integration (T-74 연동)                           │
│  └── CollisionSafetyGate (T-85)                                │
└─────────────────────────────────────────────────────────────────┘
```

---

## 3. 파일맵 (11개 신규 파일)

| # | 파일 경로 | 책임 | 의존성 |
|---|-----------|------|--------|
| 1 | `dive/trajectory/__init__.py` | 패키지 export | - |
| 2 | `dive/trajectory/mpc_optimizer.py` | MPC QP 문제 정의/해결 | cvxpy, osqp, numpy |
| 3 | `dive/trajectory/lut_cache.py` | LUT 캐시 (LRU + JSON) | json, pathlib, typing |
| 4 | `dive/trajectory/geometric_fallback.py` | 3구간 해석적 궤적 | numpy, math |
| 5 | `dive/trajectory/trajectory_engine.py` | 통합 엔진 (자동 선택) | 2,3,4 |
| 6 | `dive/patterns/__init__.py` | 패턴 export | - |
| 7 | `dive/patterns/spiral_dive.py` | SPIRAL_DIVE | numpy |
| 8 | `dive/patterns/sine_dive.py` | SINE_DIVE | numpy |
| 9 | `dive/patterns/random_jink.py` | RANDOM_JINK | numpy, random |
| 10 | `dive/patterns/fake_crash.py` | FAKE_CRASH | numpy |
| 11 | `dive/patterns/multi_pulse.py` | MULTI_PULSE | 7-10 |
| 12 | `dive/pullup/__init__.py` | 풀업 export | - |
| 13 | `dive/pullup/altitude_trigger.py` | 고도 트리거 | - |
| 14 | `dive/pullup/lidar_trigger.py` | 라이다 트리거 | - |
| 15 | `dive/pullup/time_trigger.py` | 시간 트리거 | - |
| 16 | `dive/pullup/terrain_trigger.py` | 지형 트리거 (stub) | - |
| 17 | `dive/pullup/pullup_controller.py` | 풀업 통합 컨트롤러 | 13-16 |
| 18 | `dive/dive_controller.py` | 메인 FSM 컨트롤러 | 5, 11, 17 |
| 19 | `dive/fsm.py` | 상태 머신 정의 | enum, dataclasses |
| 20 | `dive/trajectory/constraint_checker.py` | 제약조건 검증 | pydantic |
| 21 | `config/dive/dive_params.yaml` | 다이브 파라미터 | pydantic-yaml |
| 22 | `tests/test_dive_trajectory.py` | 궤적 엔진 단위 테스트 | pytest |
| 23 | `tests/test_dive_patterns.py` | 패턴 생성 테스트 | pytest |
| 24 | `tests/test_pullup_triggers.py` | 풀업 트리거 테스트 | pytest |
| 25 | `tests/test_dive_fsm.py` | 상태 머신 테스트 | pytest |
| 26 | `tests/test_dive_integration.py` | SITL 통합 테스트 | pytest, mavros |

---

## 4. 핵심 데이터 모델 (Pydantic v2)

### 4.1 설정 모델 (`config/dive/dive_params.yaml`)
```yaml
dive:
  # 하드 제약 (안전 게이트 P0)
  max_dive_speed_mps: 80.0
  max_dive_angle_deg: 80.0
  min_pullup_alt_m: 30.0
  max_dive_duration_s: 20.0
  
  # 풀업 기동
  max_pullup_pitch_rate_dps: 30.0
  pullup_thrust_factor: 1.2  # 호버 추력 대비
  
  # MPC
  mpc_horizon_steps: 20
  mpc_dt: 0.05  # 20Hz
  mpc_state_weights: [10, 10, 100, 1, 1, 1, 0.1, 0.1, 0.1]  # x,y,z,vx,vy,vz,roll,pitch,yaw
  mpc_control_weights: [0.1, 0.1, 0.1, 0.1]  # thrust, tx, ty, tz
  
  # LUT
  lut_max_entries: 1000
  lut_quantization:
    alt_m: 10
    angle_deg: 5
    speed_mps: 5
    pullup_m: 10
  
  # 기만 패턴 기본값
  patterns:
    spiral_dive:
      radius_m: 100
      turn_rate_dps: 20
      descent_rate_mps: 10
    sine_dive:
      amplitude_deg: 20
      frequency_hz: 0.5
      descent_rate_mps: 10
    random_jink:
      max_angle_change_deg: 30
      min_segment_s: 1.0
      descent_rate_mps: 10
    fake_crash:
      dive_angle_deg: 80
      duration_s: 3
      pullup_alt_m: 40
    multi_pulse:
      pulse_count: 4
      pulse_interval_s: 2
```

### 4.2 런타임 모델 (Python dataclasses)
```python
# dive/trajectory/models.py
@dataclass
class TrajectoryPoint:
    position: np.ndarray      # (3,) NED [m]
    velocity: np.ndarray      # (3,) [m/s]
    acceleration: np.ndarray  # (3,) [m/s²]
    yaw: float                # [rad]
    timestamp: float          # [s]

@dataclass
class DiveTrajectory:
    points: List[TrajectoryPoint]
    method: Literal["MPC", "LUT", "GEOMETRIC"]
    constraints_satisfied: bool
    pullup_index: int
    generation_time_ms: float

@dataclass
class DiveCommand:
    action: Literal["START", "ABORT", "PULLUP_NOW"]
    target_alt: float
    dive_angle_deg: float
    dive_speed_mps: float
    pullup_alt: float = 30.0
    pattern: Optional[str] = None
    pattern_params: dict = field(default_factory=dict)
    target_id: str = "drone_1"

@dataclass
class DiveStatus:
    state: Literal["IDLE", "DIVE_ENTRY", "DIVE_EXECUTE", "PULLUP", "RECOVERY", "EMERGENCY"]
    current_alt: float
    target_alt: float
    dive_angle_deg: float
    current_speed_mps: float
    trajectory_method: Literal["MPC", "LUT", "GEOMETRIC"]
    active_pattern: Optional[str]
    pullup_triggered: bool
    time_to_pullup: float
    constraints_ok: bool
```

---

## 5. 모듈별 상세 설계

### 5.1 MPC Optimizer (`dive/trajectory/mpc_optimizer.py`)
```python
class MPCOptimizer:
    def __init__(self, config: DiveConfig):
        self.config = config
        self.dt = config.mpc_dt
        self.N = config.mpc_horizon_steps
        self._setup_qp()  # CVXPY 문제 정의 (한 번만)
    
    def _setup_qp(self):
        # 상태: x = [x, y, z, vx, vy, vz, roll, pitch, yaw]
        # 제어: u = [thrust, torque_x, torque_y, torque_z]
        # 목적: min Σ(x'Qx + u'Ru) + x_N'P x_N
        # 제약: x_min ≤ x ≤ x_max, u_min ≤ u ≤ u_max
        # 동역학: x_{k+1} = A x_k + B u_k (선형화된 6DOF)
        pass
    
    def solve(self, x0: np.ndarray, target: TrajectoryTarget) -> Optional[DiveTrajectory]:
        # warm-start: 이전 해 초기값으로 사용
        # OSQP solve
        # 해 검증 → DiveTrajectory 반환
        pass
```

### 5.2 LUT Cache (`dive/trajectory/lut_cache.py`)
```python
class LUTCache:
    def __init__(self, config: DiveConfig):
        self.config = config
        self.cache: OrderedDict[Tuple, DiveTrajectory] = OrderedDict()
        self.max_entries = config.lut_max_entries
        self._load_from_disk()
    
    def _quantize_key(self, alt, angle, speed, pullup) -> Tuple:
        q = config.lut_quantization
        return (round(alt/q.alt_m)*q.alt_m, round(angle/q.angle_deg)*q.angle_deg,
                round(speed/q.speed_mps)*q.speed_mps, round(pullup/q.pullup_m)*q.pullup_m)
    
    def get(self, alt, angle, speed, pullup) -> Optional[DiveTrajectory]:
        key = self._quantize_key(alt, angle, speed, pullup)
        if key in self.cache:
            self.cache.move_to_end(key)  # LRU
            return self.cache[key]
        return None
    
    def put(self, alt, angle, speed, pullup, traj: DiveTrajectory):
        key = self._quantize_key(alt, angle, speed, pullup)
        if key in self.cache:
            self.cache.move_to_end(key)
        self.cache[key] = traj
        if len(self.cache) > self.max_entries:
            self.cache.popitem(last=False)  # LRU 제거
        self._save_to_disk()
```

### 5.3 Geometric Fallback (`dive/trajectory/geometric_fallback.py`)
```python
class GeometricFallback:
    @staticmethod
    def generate(entry_alt, dive_angle, dive_speed, pullup_alt, config) -> DiveTrajectory:
        g = 9.80665
        phi_max = np.deg2rad(config.max_dive_angle_deg)
        n_max = 1 + (config.max_pullup_pitch_rate_dps * np.pi/180) * (dive_speed / g)
        
        # 구간 1: 진입 원호 (피치 램프 0 → dive_angle)
        R_entry = dive_speed**2 / (g * np.tan(phi_max))
        # 구간 2: 직선 다이브
        # 구간 3: 풀업 원호 (피치업 램프 dive_angle → 0)
        R_pullup = dive_speed**2 / (g * (n_max - 1))
        
        # 웨이포인트 생성 (적분)
        # 제약 클램핑 적용
        return DiveTrajectory(...)
```

### 5.4 Trajectory Engine (`dive/trajectory/trajectory_engine.py`)
```python
class TrajectoryEngine:
    def __init__(self, config: DiveConfig):
        self.mpc = MPCOptimizer(config)
        self.lut = LUTCache(config)
        self.geo = GeometricFallback()
        self.config = config
    
    def generate(self, cmd: DiveCommand) -> DiveTrajectory:
        # 1. LUT 조회
        traj = self.lut.get(cmd.target_alt, cmd.dive_angle_deg, 
                           cmd.dive_speed_mps, cmd.pullup_alt)
        if traj:
            traj.method = "LUT"
            return traj
        
        # 2. 시간 여유 확인 (간단 휴리스틱: 고도/속도 기반)
        time_available = (cmd.target_alt - cmd.pullup_alt) / cmd.dive_speed_mps
        
        if time_available > 2.0:  # 2초 이상 여유 → MPC 시도
            traj = self.mpc.solve(current_state, target)
            if traj and traj.constraints_satisfied:
                traj.method = "MPC"
                self.lut.put(cmd.target_alt, cmd.dive_angle_deg, 
                           cmd.dive_speed_mps, cmd.pullup_alt, traj)
                return traj
        
        # 3. 기하학적 폴백
        traj = self.geo.generate(cmd.target_alt, cmd.dive_angle_deg,
                               cmd.dive_speed_mps, cmd.pullup_alt, self.config)
        traj.method = "GEOMETRIC"
        return traj
```

### 5.5 Pattern Generator (`dive/patterns/*.py`)
```python
# 공통 베이스
class DivePattern:
    def generate(self, base_traj: DiveTrajectory, params: dict) -> DiveTrajectory:
        # 기본 궤적에 패턴 오버레이 합성
        # 부드러운 전이를 위해 가중치 블렌딩
        pass

class SpiralDivePattern(DivePattern):
    def generate(self, base_traj, params):
        radius = params.get("radius_m", 100)
        turn_rate = np.deg2rad(params.get("turn_rate_dps", 20))
        descent = params.get("descent_rate_mps", 10)
        # 원통 나선: yaw = turn_rate * t, z 추가 하강
        pass

class SineDivePattern(DivePattern):
    def generate(self, base_traj, params):
        amp = np.deg2rad(params.get("amplitude_deg", 20))
        freq = params.get("frequency_hz", 0.5)
        # yaw/pitch에 sin(2π*freq*t) 오버레이
        pass

class RandomJinkPattern(DivePattern):
    def generate(self, base_traj, params):
        max_angle = np.deg2rad(params.get("max_angle_change_deg", 30))
        min_seg = params.get("min_segment_s", 1.0)
        # 랜덤 스텝 생성 (시드 고정으로 재현성)
        pass

class FakeCrashPattern(DivePattern):
    def generate(self, base_traj, params):
        # 급강하 → 급풀업 시퀀스
        pass

class MultiPulsePattern(DivePattern):
    def generate(self, base_traj, params):
        # SPIRAL → SINE → JINK 순차 실행 (블렌딩)
        pass
```

### 5.6 Pullup Controller (`dive/pullup/pullup_controller.py`)
```python
class PullupController:
    def __init__(self, config: DiveConfig):
        self.triggers = [
            AltitudeTrigger(config),
            LidarTrigger(config),
            TimeTrigger(config),
            TerrainTrigger(config),  # stub
        ]
        self.config = config
    
    def check_triggers(self, state: VehicleState) -> Tuple[bool, str]:
        for trigger in self.triggers:
            triggered, reason = trigger.check(state)
            if triggered:
                return True, reason
        return False, ""
    
    def generate_pullup_trajectory(self, current_state: VehicleState) -> DiveTrajectory:
        # 최대 피치율 30°/s로 풀업 원호 생성
        # 목표: 수직속도 ≥ 0, 고도 ≥ pullup_alt
        pass
```

### 5.7 Dive Controller FSM (`dive/dive_controller.py`)
```python
class DiveController:
    def __init__(self, config: DiveConfig, hardware_bridge: HardwareBridge):
        self.fsm = DiveFSM()
        self.traj_engine = TrajectoryEngine(config)
        self.pattern_gen = PatternGenerator(config)
        self.pullup_ctrl = PullupController(config)
        self.constraint_checker = ConstraintChecker(config)
        self.bridge = hardware_bridge
        self.config = config
        self.current_traj: Optional[DiveTrajectory] = None
        self.active_pattern: Optional[DivePattern] = None
        self.traj_index = 0
    
    async def handle_command(self, cmd: DiveCommand):
        if cmd.action == "START":
            await self._enter_dive(cmd)
        elif cmd.action == "ABORT":
            await self._abort_dive()
        elif cmd.action == "PULLUP_NOW":
            await self._force_pullup()
    
    async def _enter_dive(self, cmd: DiveCommand):
        self.fsm.transition("DIVE_ENTRY")
        self.current_traj = self.traj_engine.generate(cmd)
        self.traj_index = 0
        # MAVSDK로 진입 웨이포인트 업로드
        await self.bridge.mavsdk_upload_mission(self.current_traj)
        self.fsm.transition("DIVE_EXECUTE")
        # 실시간 추종 태스크 시작
        asyncio.create_task(self._track_trajectory())
        if cmd.pattern:
            self.active_pattern = PATTERN_REGISTRY[cmd.pattern]
    
    async def _track_trajectory(self):
        rate = asyncio.sleep(0.05)  # 20Hz
        while self.fsm.state == "DIVE_EXECUTE":
            await rate
            state = await self.bridge.get_vehicle_state()
            
            # 풀업 트리거 체크
            triggered, reason = self.pullup_ctrl.check_triggers(state)
            if triggered:
                await self._initiate_pullup(reason)
                return
            
            # 궤적 추종 (MAVROS2 속도/자세 세트포인트)
            if self.traj_index < len(self.current_traj.points):
                target = self.current_traj.points[self.traj_index]
                # 패턴 오버레이 합성
                if self.active_pattern:
                    target = self.active_pattern.apply(target)
                await self.bridge.mavros2_send_setpoint(target)
                self.traj_index += 1
            else:
                # 궤적 완료 → 풀업
                await self._initiate_pullup("trajectory_complete")
                return
    
    async def _initiate_pullup(self, reason: str):
        self.fsm.transition("PULLUP")
        pullup_traj = self.pullup_ctrl.generate_pullup_trajectory(current_state)
        self.current_traj = pullup_traj
        self.traj_index = 0
        # 풀업 추종 루프
        ...
    
    async def _abort_dive(self):
        self.fsm.transition("EMERGENCY")
        await self.bridge.emergency_stop()
```

---

## 6. 테스트 계획 (ANALYZE 단계 선행)

### 6.1 단위 테스트 (`tests/`)
| 테스트 파일 | 대상 | 핵심 검증 |
|-------------|------|-----------|
| `test_dive_trajectory.py` | TrajectoryEngine | MPC/LUT/GEO 생성, 제약 만족, 연산 시간 |
| `test_dive_patterns.py` | 5개 패턴 | 궤적 연속성, 파라미터 반영, 합성 품질 |
| `test_pullup_triggers.py` | 4개 트리거 | 각 트리거 조건별 작동, 우선순위 |
| `test_dive_fsm.py` | DiveFSM | 상태 전이, 비상 전이, 가드 조건 |
| `test_constraint_checker.py` | ConstraintChecker | 속도/각도/고도 클램핑 검증 |

### 6.2 통합 테스트 (`tests/`)
| 테스트 파일 | 시나리오 | 통과 기준 |
|-------------|----------|-----------|
| `test_dive_integration.py` | SITL 기본 다이브 | 500m→70도→100m 풀업, RMS<2m |
| `test_dive_deception.py` | 다이브+기만 패턴 | SPIRAL_DIVE 중첩 실행 후 풀업 |
| `test_dive_constraints.py` | 제약 위반 시나리오 | 클램핑 작동, 안전 게이트 연동 |

### 6.3 검증 매트릭스 (증거 수준 분리)
| 테스트 | MOCK_PASS | SITL_PASS | HARDWARE_PASS |
|--------|-----------|-----------|---------------|
| 궤적 생성 | ✅ | ✅ | ✅ |
| 패턴 생성 | ✅ | ✅ | ✅ |
| 풀업 트리거 | ✅ | ✅ | ✅ |
| 상태 머신 | ✅ | ✅ | ✅ |
| SITL 다이브 | ❌ | ✅ | ❌ |
| 실기체 다이브 | ❌ | ❌ | ✅ |

---

## 7. 의존성 그래프 (Task 순서)

```
T-41 (궤적 엔진 핵심) 
    → T-42 (기만 패턴) 
    → T-43 (풀업 트리거) 
    → T-44 (상태 머신 + 실행기) 
    → T-45 (SITL 기본 테스트) 
    → T-46 (SITL 기만 결합 / 제약조건 검증) 
    → T-47 (실하드웨어 검증 / 문서화)
```

**병렬 가능**: T-42, T-43 독립적 → 병렬 구현 가능

---

## 8. 리스크 및 완화

| 리스크 | 영향도 | 완화 |
|--------|--------|------|
| MPC 50ms 초과 | 높음 | LUT 우선, warm-start, Geometric 폴백 보장 |
| 패턴 합성 시 불연속 | 중간 | 가중치 블렌딩(0.3/0.7), C¹ 연속성 보장 |
| 풀업 트리거 오작동 | 치명적 | 다중 트리거 AND 조건, 안전 게이트 P0 이중화 |
| 실기체 구조 한계 | 치명적 | 하드 제약 하드코딩, 시뮬레이션서 선검증 |

---

## 9. 다음 단계

1. **TASKS**: 기존 `tasks.md`의 T-41~T-47 상세화 확인 (이미 상세함)
2. **IMPLEMENT**: T-41 → T-47 순차 구현 시작

> **준비 완료**: `/plan` 단계 완료. `implement` 단계로 진행합니다.