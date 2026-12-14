# Phase 4: 다이브 어택 시스템 상세 사양 (SpecKit /specify)

> **Scope**: 고정익+FPV 하이브리드 기체의 다이브 어택 궤적 생성, 기만 패턴 실행, 풀업 자동 회복
> **Status**: SPECIFY 완료 → CLARIFY 대기

---

## 1. 목표 및 범위

### 1.1 핵심 목표
- **MPC/LUT/Geometric 3계층 궤적 엔진**으로 실시간 다이브 궤적 생성 (≤50ms)
- **5종 기만 패턴**(SPIRAL/SINE/JINK/FAKE_CRASH/MULTI_PULSE) 궤적 생성
- **자동 풀업 트리거**(라이다/고도/지형) + **자동 회복** → CRUISE 모드 복귀
- **상태 머신**으로 다이브 진입/실행/풀업/회복 완전 제어

### 1.2 비행체 프로파일 (Q250 하이브리드)
| 파라미터 | 고정익(CRUISE) | FPV_AGILE | DIVE_ATTACK |
|---------|----------------|-----------|-------------|
| 최대 속도 | 25 m/s | 30 m/s | **80 m/s** |
| 최대 다이브 각도 | -15° | -30° | **80°** |
| 최소 풀업 고도 | N/A | 20m | **30m** |
| 제어 방식 | MAVSDK 미션 | MAVROS2 속도 | **MAVSDK+MAVROS2 혼합** |

---

## 2. 기능 요구사항 (Functional Requirements)

### FR-01: 궤적 엔진 핵심 (T-41)
| ID | 요구사항 | 상세 |
|----|----------|------|
| FR-01.1 | **MPC 옵티마이저** | CVXPY 기반, 상태(x,y,z,vx,vy,vz,roll,pitch,yaw) + 제어(u_thrust,u_torques), 제약조건(속도/각도/고도/입력) 만족, 50ms 내 해 계산 |
| FR-01.2 | **LUT 캐시** | 키: (진입고도, 다이브각도, 진입속도, 목표풀업고도), 값: 사전계산된 웨이포인트/속도/타임스탬프, 캐시 히트율 ≥80% |
| FR-01.3 | **기하학적 폴백** | MPC/LUT 실패 시 해석적 궤적 생성 (원호+직선+풀업원호), 제약조건 클램핑 내장, 연산 <5ms |
| FR-01.4 | **자동 선택 로직** | (시간여유≥100ms ∧ 캐시미스) → MPC, (캐시히트) → LUT, (시간여유<10ms ∨ MPC실패) → Geometric |

### FR-02: 5종 기만 패턴 궤적 (T-42)
| 패턴 | 용도 | 핵심 파라미터 | 궤적 특성 |
|------|------|--------------|-----------|
| **SPIRAL_DIVE** | IR 시커 기만 | 반경(50-200m), 턴레이트(10-30°/s), 하강률(5-15m/s) | 등각 나선 하강, 원심력 유지 |
| **SINE_DIVE** | 도플러/레이더 기만 | 진폭(±10-30°), 주파수(0.2-1Hz), 하강률 | 정현파 요잉/피칭 오버레이 |
| **RANDOM_JINK** | 추적 알고리즘 기만 | 최대 각도변화(±45°), 최소 구간(0.5-2s), 하강률 | 랜덤 스텝 요잉/피칭/롤 |
| **FAKE_CRASH** | 광학/IR 센서 기만 | 급강하각(70-85°), 지속시간(2-5s), 풀업고도 | 급강하 → 급풀업 시뮬레이션 |
| **MULTI_PULSE** | 멀티센서 기만 | 펄스수(3-5), 펄스간격(1-3s), 패턴조합 | SPIRAL+SINE+JINK 순차 조합 |

### FR-03: 풀업 트리거 + 자동 회복 (T-43)
| 트리거 타입 | 조건 | 액션 |
|-------------|------|------|
| **고도 기반** | 현재고도 ≤ 목표풀업고도(기본 30m) | 즉시 풀업 궤적 생성 |
| **라이다 기반** | 전방 TF-Luna 거리 ≤ 50m ∧ 고도변화율 < -5m/s | 지형 회피 풀업 |
| **지형 기반** | DEM 연동 시 지형고도 + 30m ≤ 현재고도 | 지형 추종 풀업 |
| **시간 기반** | 다이브 지속시간 ≥ 최대허용시간(기본 20s) | 강제 풀업 |

**자동 회복 시퀀스**: 풀업 완료 → 자세 안정화(roll/pitch < 5°) → 속도 회복 → CRUISE 모드 전환 → 미션 재개

### FR-04: 다이브 상태 머신 (T-44)
```
IDLE → DIVE_ENTRY → DIVE_EXECUTE → PULLUP → RECOVERY → CRUISE
  ↑                              ↓
  └────────── EMERGENCY ←────────┘ (임시 중단/풀업 강제)
```

| 상태 | 진입 조건 | 실행 내용 | 이탈 조건 |
|------|-----------|-----------|-----------|
| **IDLE** | 초기/복귀 완료 | 대기 | 다이브 명령 수신 |
| **DIVE_ENTRY** | 다이브 명령 | 자세 정렬(heading/pitch), 속도 가속, 궤적 업로드 | 진입 웨이포인트 도달 |
| **DIVE_EXECUTE** | 진입 완료 | MAVROS2 20Hz 실시간 궤적 추종, 기만 패턴 중첩 실행 | 풀업 트리거 발생 |
| **PULLUP** | 트리거 발생 | 최대 풀업 기동(피치업 30°/s), 추력 최대 | 목표 고도 도달 ∧ 수직속도 ≥ 0 |
| **RECOVERY** | 풀업 완료 | 자세 안정화, 순항 속도 회복, CRUISE 모드 전환 | 모든 상태 안정화 |
| **EMERGENCY** | 안전 게이트 개입 | 즉시 풀업/ESTOP/HOLD | 안전 게이트 해제 |

### FR-05: 제약조건 검증 (T-46)
| 제약조건 | 값 | 검증 시점 | 위반 시 액션 |
|----------|-----|-----------|-------------|
| 최대 다이브 속도 | 80 m/s | 궤적 생성/실시간 | 속도 클램핑 + 경고 |
| 최대 다이브 각도 | 80° | 궤적 생성/실시간 | 각도 클램핑 + 경고 |
| 최소 풀업 고도 | 30m | 풀업 트리거/실행 | 강제 풀업 |
| 웨이포인트 타임스탬프 | 단조 증가 | 궤적 생성 | 재생성 |

---

## 3. 비기능 요구사항 (Non-Functional Requirements)

| ID | 요구사항 | 목표 | 검증 방법 |
|----|----------|------|-----------|
| NFR-01 | **MPC 연산 시간** | ≤ 50ms | 단위 테스트 1000회 평균 |
| NFR-02 | **LUT 캐시 히트율** | ≥ 80% | SITL 100회 다이브 통계 |
| NFR-03 | **궤적 추종 오차** | RMS < 2m | SITL 50회 다이브 |
| NFR-04 | **풀업 정확도** | ±2m 목표 고도 | SITL 30회 풀업 |
| NFR-05 | **상태 머신 전이 지연** | < 10ms | 단위 테스트 |
| NFR-06 | **실시간 제어 루프** | 20Hz (MAVROS2) | 50ms 주기 준수율 ≥ 99% |
| NFR-07 | **메모리 사용량** | < 500MB | Jetson Orin Nano 프로파일링 |
| NFR-08 | **안전 게이트 응답** | < 10ms | T-74 연동 테스트 |

---

## 4. 인터페이스 계약 (Interface Contracts)

### 4.1 다이브 명령 입력 (Voice/MAVLink → Dive Controller)
```python
@dataclass
class DiveCommand:
    action: Literal["START", "ABORT", "PULLUP_NOW"]
    target_alt: float          # 진입 고도 (m)
    dive_angle_deg: float      # 다이브 각도 (0-80°)
    dive_speed_mps: float      # 목표 속도 (m/s)
    pullup_alt: float          # 풀업 고도 (m, 기본 30)
    pattern: Optional[str]     # 기만 패턴 (SPIRAL/SINE/JINK/FAKE_CRASH/MULTI_PULSE)
    pattern_params: dict       # 패턴별 파라미터
    target_id: str             # 대상 기체 ID
    timestamp: float           # 명령 시각
```

### 4.2 다이브 상태 출력 (Dive Controller → GCS/MAVLink)
```python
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
    time_to_pullup: float      # 예상 풀업까지 시간 (초)
    constraints_ok: bool
    timestamp: float
```

### 4.3 궤적 데이터 (Trajectory Engine → Dive Controller)
```python
@dataclass
class DiveTrajectory:
    waypoints: List[Vector3]     # [x, y, z] NED 좌표
    velocities: List[Vector3]    # [vx, vy, vz] m/s
    accelerations: List[Vector3] # [ax, ay, az] m/s²
    yaw_angles: List[float]      # 헤딩 (rad)
    timestamps: List[float]      # 단조 증가 (초)
    method: Literal["MPC", "LUT", "GEOMETRIC"]
    constraints_satisfied: bool
    pullup_index: int            # 풀업 시작 웨이포인트 인덱스
```

---

## 5. 안전 제약조건 (Safety Constraints)

| 제약 | 값 | 위반 시 |
|------|-----|---------|
| **최대 다이브 속도** | 80 m/s | 즉시 클램핑 + MAVLink `SPEED_LIMIT_EXCEEDED` 발행 |
| **최대 다이브 각도** | 80° | 즉시 클램핑 + 자세 제한 |
| **최소 풀업 고도** | 30m | 강제 풀업 트리거 (안전 게이트 P0) |
| **최대 기만 지속시간** | 60초 | 자동 패턴 중단 + 풀업 |
| **배터리 임계값** | 25% | 강제 RTL (안전 게이트 P0) |
| **통신 두절** | 3초 | 자동 RTL/HOLD (안전 게이트 P0) |

---

## 6. 의존성 및 전제조건

### 완료된 선행 작업
- ✅ T-03: PX4 EKF2 외부 측정 인터페이스 (비전 위치 주입 검증)
- ✅ T-04: MAVSDK + MAVROS2 듀얼 브릿지 (혼합 제어 가능)
- ✅ T-05: Gazebo SITL 환경 (하이브리드 기체)
- ✅ T-10: 프로젝트 구조 정리
- ✅ **Phase 3 Non-GPS**: VIO/Optical Flow/EKF2 완료 → 위치 추정 입력 가능
- ✅ **Phase 8 충돌회피**: APF+VO 완료 → T-43 지형 회피 풀업에 연동 가능

### 필요 하드웨어/시뮬레이션
- Gazebo SITL (PX4 v1.15 + gz-harmonic)
- TF-Luna 시뮬레이션 플러그인 (전방 라이다)
- DEM 데이터 (지형 기반 풀업 테스트용)

---

## 7. 검증 기준 (Definition of Done - Phase 4 종합)

| 테스트 | 시나리오 | 통과 기준 |
|--------|----------|-----------|
| **T-41 기본** | 단일 MPC/LUT/Geometric 궤적 생성 | 제약조건 만족, 연산시간 달성 |
| **T-42 패턴** | 5종 패턴 각각 단독 실행 | 궤적 연속성, 파라미터 반영 |
| **T-43 풀업** | 고도/라이다/시간 트리거 각각 | 100% 트리거 작동, ±2m 정확도 |
| **T-44 상태머신** | 전체 상태 전이 시퀀스 | 정상 전이, 비상 전이 검증 |
| **T-45 SITL 기본** | 500m→70도→100m 풀업 | 궤적추종 RMS<2m, 풀업 정확도 |
| **T-46 SITL 기만** | 다이브 중 SPIRAL_DIVE | 패턴 중첩 실행, 풀업 후 복귀 |
| **T-46 제약조건** | 속도/각도/고도 초과 시나리오 | 클램핑 작동, 안전 게이트 연동 |
| **T-47 하드웨어** | 실기체 100m/45도/50m 풀업 | 5회 연속 성공 |

---

## 8. 위험 및 완화

| 위험 | 가능성 | 영향도 | 완화 방안 |
|------|--------|--------|-----------|
| MPC 실시간성 미달 | 높음 | 높음 | LUT 우선, Geometric 폴백 보장, warm-start 활용 |
| 기만 패턴 중첩 시 불안정 | 중간 | 높음 | 패턴별 독립적 궤적 생성 후 합성, 전이 부드럽게 |
| 풀업 트리거 오작동 | 낮음 | 치명적 | 다중 트리거 AND 조건, 안전 게이트 이중화 |
| 실기체 구조 하중 초과 | 낮음 | 치명적 | 하드웨어 제약조건 하드코딩, 안전 게이트 P0 |

---

## 9. 다음 단계 (SpecKit 워크플로)

1. **CLARIFY** (현재) → 모호성 해소 질문
2. **PLAN** → 상세 아키텍처, 파일맵, 기술스택 확정
3. **TASKS** → tasks.md 기반 태스크 상세화 (이미 상세함)
4. **ANALYZE** → 테스트 매트릭스, 스키마 검증
5. **IMPLEMENT** → T-41 ~ T-47 순차 구현

---

> **승인 대기**: 위 사양 검토 후 `CLARIFY` 단계로 진행하거나 수정 사항 말씀해 주세요.