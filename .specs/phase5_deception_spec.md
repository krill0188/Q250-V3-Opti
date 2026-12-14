# Phase 5: 기만 엔진 + Silvus 통신 백본 명세서

## 목표
다이브 어택(Phase 4)과 충돌회피(Phase 8)을 연동하는 **자율 기만·통신 계층** 구축

---

## 기능 요구사항 (FR)

### FR-01: 위협 평가 엔진
- 입력: 레이더/광학/ESM 센서 데이터 (시뮬: Mavlink `RADAR_REPORT`, `OPTICAL_FLOW_RAD`, `ESM_REPORT`)
- 처리: 다중 위협 트랙 상관관계 분석, 위협도 점수화 (0~100)
- 출력: `ThreatAssessment` 메시지 (위협 ID, 유형, 우선순위, 권장 기만 패턴)
- 주기: 10Hz (100ms)

### FR-02: 기만 엔진 (DeceptionEngine)
- 입력: `ThreatAssessment` + 현재 비행 상태 (`VehicleState`)
- 로직: 
  - 위협 유형별 최적 패턴 매핑 (표 1)
  - 패턴 시퀀스 자동 생성 (Multi-Pulse 우선)
  - 기만 효과 예측 모델 (확률적: 피격률 감소율 %)
- 출력: `DeceptionCommand` (패턴, 파라미터, 지속시간, 풀업 연동 플래그)
- 주기: 5Hz (200ms) - 다이브 루프(20Hz)보다 느리게

### FR-03: Silvus 통신 관리자
- 링크 품질 모니터링 (RSSI, SNR, PER, 지터) - 10Hz
- 주파수 호핑/채널 자동 전환 (IQP 재최적화 트리거)
- 메시지 우선순위 큐 (P0: 풀업/긴급 > P1: 기만/웨이포인트 > P2: 텔레메트리)
- 대역폭 적응형 직렬화 (CBOR/MessagePack)

### FR-04: 통합 기만-다이브 조정자
- `DiveController`와 `DeceptionEngine` 간 상태 동기화
- 기만 패턴 중 다이브 제약조건 검증 (속도/각도/고도 제한)
- 풀업 트리거 시 기만 즉시 중단 → 풀업 궤적 전용 전환
- 기만 효과 피드백 루프 (피격 회피 시 패턴 강화)

---

## 비기능 요구사항 (NFR)

| ID | 항목 | 기준 |
|---|---|---|
| NFR-01 | 지연시간 | 위협 평가→기만 명령 ≤ 50ms (P99) |
| NFR-02 | 결정론성 | 동일 입력 → 동일 기만 시퀀스 (시드 고정) |
| NFR-03 | 안전성 | 기만 중 하드 제약 위반 시 즉시 풀업 전환 |
| NFR-04 | 통신 생존성 | 단일 링크 장애 시 2초 내 백업 채널 전환 |
| NFR-05 | 리소스 | Jetson Orin Nano CPU ≤ 15%, RAM ≤ 512MB |

---

## 인터페이스 계약

### 위협 평가 입력 (MAVLink 확장)
```python
# 센서 융합 후 표준화
class ThreatTrack:
    track_id: int
    threat_type: Literal["RADAR", "IR", "OPTICAL", "RF", "UNKNOWN"]
    position_ned: NDArray[3]      # NED 상대 위치 (m)
    velocity_ned: NDArray[3]      # NED 상대 속도 (m/s)
    rcs: float                    # 레이더 단면적 (dBsm)
    bearing_deg: float            # 방위각 (0~360)
    elevation_deg: float          # 앙각 (-90~90)
    confidence: float             # 0~1
    timestamp: float
```

### 위협 평가 출력
```python
class ThreatAssessment:
    threats: List[ThreatTrack]
    primary_threat_id: int        # 최우선 위협
    recommended_pattern: str      # "spiral_dive" | "sine_dive" | "random_jink" | "fake_crash" | "multi_pulse"
    deception_duration_s: float   # 권장 지속 시간
    pullup_linked: bool           # 풀업 연동 필요 여부
    threat_level: Literal["LOW", "MEDIUM", "HIGH", "CRITICAL"]
```

### 기만 명령
```python
class DeceptionCommand:
    pattern: str
    params: Dict[str, Any]        # PatternParams 호환
    duration_s: float
    start_time: float             # 절대 시각 (동기화용)
    pullup_linked: bool
    priority: int                 # P0/P1/P2
    sequence_id: int              # Multi-Pulse 시 시퀀스 ID
```

### Silvus 링크 상태
```python
class LinkQuality:
    rssi_dbm: float
    snr_db: float
    per_pct: float                # 패킷 손실률
    jitter_ms: float
    bandwidth_mbps: float
    channel: int
    timestamp: float
```

---

## 위협-패턴 매핑 표 (표 1)

| 위협 유형 | 1순위 패턴 | 2순위 패턴 | 비고 |
|---|---|---|---|
| 레이더 유도 미사일 | SPIRAL_DIVE | MULTI_PULSE | 원심력 유지하며 도플러 시프트 기만 |
| IR 시커 | FAKE_CRASH | SINE_DIVE | 급강하→급풀업으로 플레어 유도 + 열원 분리 |
| 광학/비주얼 | RANDOM_JINK | MULTI_PULSE | 불규칙 기동으로 추적 알고리즘 교란 |
| RF 재머/데이터링크 | SPIRAL_DIVE | SINE_DIVE | 통신 링크 유지하며 회피 |
| 복합/미상 | MULTI_PULSE | - | 시퀀스: Spiral → Sine → Jink |

---

## 검증 기준 (Acceptance Criteria)

| 테스트 ID | 시나리오 | 통과 기준 |
|---|---|---|
| T-51 | 단일 위협 (레이더) → SPIRAL_DIVE 선택 | 100ms 내 정확한 패턴 선택, 다이브 제약 만족 |
| T-52 | 다중 위협 (IR + 레이더) → MULTI_PULSE 시퀀스 | 위협 우선순위 반영, 시퀀스 길이 ≤ 3펄스 |
| T-53 | 기만 중 풀업 트리거 → 즉시 중단 + 풀업 전환 | ≤ 20ms 내 패턴 중단, 풀업 궤적 생성 |
| T-54 | Silvus 링크 품질 저하 → 채널 자동 전환 | 2초 내 백업 채널, 메시지 손실 0 |
| T-55 | SITL 통합: 500m 고도, 70도 다이브 중 기만 실행 | 전체 미션 성공률 ≥ 90%, 기만 효과(시뮬 피격률) ≥ 40% 감소 |
| T-56 | 결정론성: 동일 시드, 동일 위협 → 동일 시퀀스 | 비트 단위 재현성 |

---

## 의존성
- Phase 4: DiveController, TrajectoryEngine, Patterns, PullupController
- Phase 8: CollisionAvoidance (APF+VO) - 기만 궤적 충돌 검증용
- Non-GPS: EKF2 상태 추정 (VehicleState 공급원)
- MAVROS2/MAVSDK: 센서 수신/명령 송신

---

## 위험 요소 및 완화

| 위험 | 확률 | 영향 | 완화 |
|---|---|---|---|
| 기만 패턴이 다이브 제약 위반 | 높음 | P0 | 사전 검증 레이어 + 하드 클램핑 |
| Silvus 펌웨어 버그로 채널 전환 실패 | 낮음 | P0 | 소프트웨어 폴백 (고정 채널 + 전력 증폭) |
| 위협 평가 오탐으로 불필요한 기만 | 중간 | P1 | 신뢰도 임계값(0.7) + 다중 센서 상관관계 |
| Jetson 리소스 초과 | 낮음 | P1 | 프로파일링 기반 최적화, 비핵심 태스크 niсe 값 조정 |