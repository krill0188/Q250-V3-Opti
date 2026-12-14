# Phase 5: 기만 엔진 + Silvus 통신 구현 계획

## 기술 스택
| 구성요소 | 기술 | 버전/비고 |
|---|---|---|
| 핵심 언어 | Python 3.11+ | 타입 힌트 필수 |
| 비동기 | asyncio | 20Hz/5Hz/10Hz 다중 루프 |
| 설정 | Pydantic v2 | YAML + 환경변수 |
| 직렬화 | cbor2 | Silvus 페이로드용 |
| 수치 연산 | NumPy | 기존 모듈과 동일 |
| MAVLink | pymavlink / MAVROS2 | 커스텀 메시지 정의 |
| 테스트 | pytest + pytest-asyncio | 결정론성 검증 포함 |
| 프로파일링 | py-spy / cProfile | Jetson 리소스 검증 |

---

## 파일 구조 (신규 18개 + 기존 연동)

```
Q250-V3-Opti/
├── config/
│   └── deception/
│       └── deception_params.yaml       # 설정 (신규)
├── deception/
│   ├── __init__.py                     # 패키지 exports
│   ├── config.py                       # Pydantic 설정 모델
│   ├── models.py                       # ThreatTrack, ThreatAssessment, DeceptionCommand, LinkQuality
│   ├── threat_assessment.py            # 위협 평가 엔진 (FR-01)
│   ├── deception_engine.py             # 기만 엔진 (FR-02)
│   ├── deception_validator.py          # 제약 검증 레이어 (CL-06)
│   ├── deception_logger.py             # 기만 로그/효과 기록
│   └── sim_threats.py                  # 시뮬레이션 위협 주입기
├── swarm/
│   ├── __init__.py
│   ├── config.py
│   ├── models.py
│   ├── link_quality_monitor.py         # Silvus 링크 품질 모니터 (FR-03)
│   ├── channel_manager.py              # 채널 자동 전환
│   ├── message_queue.py                # 우선순위 메시지 큐
│   ├── silvus_manager.py               # Silvus 통합 매니저
│   └── mavlink_bridge.py               # MAVLink 커스텀 메시지 브릿지
├── integration/
│   ├── __init__.py
│   ├── deception_dive_coordinator.py   # 기만-다이브 조정자 (FR-04)
│   └── safety_gate_integration.py      # 안전 게이트 연동 (Phase 6 준비)
├── tests/
│   ├── test_threat_assessment.py
│   ├── test_deception_engine.py
│   ├── test_deception_validator.py
│   ├── test_silvus_manager.py
│   ├── test_integration_deception_dive.py
│   └── test_determinism.py
└── scripts/
    └── sim_threats.py                  # 시뮬 위협 주입 CLI
```

---

## 작업 분해 (Tasks)

### T-51: 설정 및 데이터 모델 (`config.py`, `models.py`)
- [ ] `DeceptionConfig` Pydantic 모델 (CL-10 YAML 매핑)
- [ ] `ThreatTrack`, `ThreatAssessment`, `DeceptionCommand`, `LinkQuality` 데이터 클래스
- [ ] MAVLink 커스텀 메시지 정의 (ID 30000~30099)
- [ ] CBOR 직렬화/역직렬화 유틸리티
- **예상**: 2시간

### T-52: 위협 평가 엔진 (`threat_assessment.py`)
- [ ] `ThreatAssessmentEngine` 클래스 (10Hz 루프)
- [ ] 센서 데이터 수신 (MAVROS2 토픽 구독)
- [ ] 다중 트랙 상관관계 분석 (단순 거리/속도 기반 클러스터링)
- [ ] 위협도 점수화 (RCSC + 근접도 + 속도 벡터)
- [ ] CL-02 매핑 표 적용 → `ThreatAssessment` 출력
- [ ] 단위 테스트: 가상 위협 5종 주입 → 정확한 평가 출력
- **예상**: 4시간

### T-53: 기만 엔진 (`deception_engine.py`)
- [ ] `DeceptionEngine` 클래스 (5Hz 비동기 루프)
- [ ] `ThreatAssessment` 수신 → 최적 패턴 선택 (CL-02)
- [ ] `PatternParams` 생성 (위협 파라미터 반영: 거리 기반 반경/턴레이트 조정)
- [ ] Multi-Pulse 시퀀스 생성 (CL-01 시드 관리)
- [ ] `DeceptionCommand` 발행 (타임스탬프 동기화)
- [ ] 기만 효과 로그 기록 (`deception_logger.py` 연동)
- [ ] 단위 테스트: 위협 유형별 패턴 선택 검증, 결정론성
- **예상**: 4시간

### T-54: 기만 검증 레이어 (`deception_validator.py`)
- [ ] `DeceptionValidator` 클래스
- [ ] 다이브 하드 제약 검증 (속도/각도/고도/지속시간)
- [ ] 충돌회피 연동: VO 콘 검사 (Phase 8 `apf_vo_core` 재사용)
- [ ] 위반 시: 클램핑된 궤적 + `ValidationResult(warning=True)`
- [ ] 풀업 연동 플래그 검사
- [ ] 단위 테스트: 제약 위반 케이스 → 클램핑 검증
- **예상**: 3시간

### T-55: Silvus 링크 품질 모니터 (`link_quality_monitor.py`)
- [ ] `LinkQualityMonitor` 클래스 (10Hz)
- [ ] Silvus 드라이버/CLI 파싱 (`silvus_tool link status`)
- [ ] RSSI/SNR/PER/지터/대역폭 수집
- [ ] 이동 평균 필터링 (윈도우 5샘플)
- [ ] 임계값 초과 시 `ChannelManager` 트리거 발행
- [ ] 단위 테스트: 모의 데이터로 임계값 트리거 검증
- **예상**: 3시간

### T-56: 채널 관리자 + 메시지 큐 (`channel_manager.py`, `message_queue.py`)
- [ ] `ChannelManager`: 채널 스캔 → 최적 선택 → 전환 명령 (CL-04)
- [ ] `PriorityMessageQueue`: P0/P1/P2 3단계 우선순위 + 드롭 정책
- [ ] 전환 중 큐잉 (최대 100개, P0 보호)
- [ ] CBOR 직렬화 파이프라인
- [ ] 단위 테스트: 혼잡 시 P0 통과, P2 드롭 검증
- **예상**: 3시간

### T-57: Silvus 통합 매니저 (`silvus_manager.py`, `mavlink_bridge.py`)
- [ ] `SilvusManager`: 모니터 + 채널 매니저 + 큐 통합
- [ ] MAVLink 브릿지: 커스텀 메시지 송수신 (위협/기만/링크상태)
- [ ] 하트비트/링크 상태 주기 발행 (1Hz)
- [ ] 단위 테스트: 전체 파이프라인 모의 실행
- **예상**: 3시간

### T-58: 기만-다이브 조정자 (`deception_dive_coordinator.py`)
- [ ] `DeceptionDiveCoordinator` 클래스
- [ ] `DiveController` + `DeceptionEngine` 상태 동기화
- [ ] 기만 명령 → 다이브 컨트롤러 주입 (`handle_deception_command`)
- [ ] 풀업 트리거 시 기만 즉시 중단 로직
- [ ] 기만 효과 피드백: 로그 → 위협 평가 가중치 조정
- [ ] 통합 테스트: SITL 시나리오 (T-55 검증 기준)
- **예상**: 4시간

### T-59: 시뮬레이션 위협 주입기 (`sim_threats.py`)
- [ ] CLI: `--scenario radar|ir|optical|rf|multi --duration 30`
- [ ] MAVLink 인젝션: 가상 `RADAR_REPORT` 등 생성
- [ ] 시나리오 스크립트: 위협 궤적(위치/속도) 시간 함수로 정의
- [ ] 단위 테스트: 주입된 위협 → 위협 평가 엔진 통과 검증
- **예상**: 2시간

### T-60: 테스트 스위트 작성
- [ ] `test_threat_assessment.py`: 5종 위협 × 3거리 × 2각도 = 30 케이스
- [ ] `test_deception_engine.py`: 패턴 선택 + 시퀀스 생성 + 결정론성
- [ ] `test_deception_validator.py`: 제약 위반/충돌/풀업 연동
- [ ] `test_silvus_manager.py`: 링크 품질/채널 전환/큐 우선순위
- [ ] `test_integration_deception_dive.py`: SITL 3시나리오 (단일/다중/풀업연동)
- [ ] `test_determinism.py`: 동일 시드 → 비트 단위 동일 출력 (100회 반복)
- **예상**: 6시간

---

## 의존성 그래프

```
T-51 (설정/모델)
    ├── T-52 (위협 평가) ──────────────┐
    ├── T-53 (기만 엔진) ←─────────────┤
    │       ├── T-54 (검증) ←──────────┤ (Phase 8 apf_vo_core)
    │       └── T-58 (조정자) ←────────┤ (Phase 4 DiveController)
    ├── T-55 (링크 모니터)            │
    ├── T-56 (채널/큐) ←──────────────┤
    ├── T-57 (Silvus 매니저) ←────────┘
    ├── T-59 (시뮬 주입) ←──────────── (T-52 테스트용)
    └── T-60 (테스트) ←─────────────── (모두)
```

---

## 위험 및 완화

| 작업 | 위험 | 완화 |
|---|---|---|
| T-52 | MAVROS2 토픽 매핑 불일치 | 시뮬 주입기로 선검증, 토픽명 설정 가능하게 |
| T-53 | 패턴 파라미터 실시간 계산 복잡도 | 사전 계산 룩업 테이블 + 보간 |
| T-54 | VO 검사 성능 (20Hz) | 시공간 인덱싱(k-d tree) + 캐싱 |
| T-55 | Silvus CLI 파싱 불안정 | 정규식 + 폴백(기본값), 타임아웃 100ms |
| T-58 | 다이브-기만 루프 동기화 지터 | 절대 타임스탬프 + 버퍼링 (최대 1사이클) |

---

## 리소스 추정 (Jetson Orin Nano 8GB)

| 모듈 | CPU (%) | RAM (MB) | 비고 |
|---|---|---|---|
| ThreatAssessment (10Hz) | 2% | 50 | NumPy 연산 위주 |
| DeceptionEngine (5Hz) | 3% | 100 | 패턴 생성 + 로깅 |
| DeceptionValidator | 1% | 30 | VO 검사만 별도 스레드 |
| LinkQualityMonitor (10Hz) | 1% | 20 | CLI 파싱 |
| ChannelManager | <1% | 10 | 이벤트 드리븐 |
| PriorityQueue | <1% | 20 | asyncio.Queue |
| **합계** | **~7%** | **~230MB** | **NFR-05 만족 (15%/512MB)** |

---

## 마일스톤

| 마일스톤 | 목표일 | 산출물 |
|---|---|---|
| M5-1: 핵심 모델/설정 | Day 1 | `config.py`, `models.py`, YAML |
| M5-2: 위협 평가 + 기만 엔진 | Day 2-3 | `threat_assessment.py`, `deception_engine.py` |
| M5-3: 검증 + Silvus | Day 4 | `deception_validator.py`, `silvus_manager.py` |
| M5-4: 통합 조정자 | Day 5 | `deception_dive_coordinator.py` |
| M5-5: 테스트 + 검증 | Day 6 | 전체 테스트 스위트 통과, SITL 시나리오 3종 |

---

## Phase 4/8 연동 포인트

| Phase 4 (다이브) | Phase 5 연동 |
|---|---|
| `DiveController.handle_deception_command()` | 신규 메서드 추가 (기만 궤적 주입) |
| `DiveFSM` 상태 | 기만 활성 플래그 추가 (`DECEPTION_ACTIVE`) |
| 풀업 트리거 | 기만 엔진에 `DECEPTION_CANCEL` 이벤트 발행 |

| Phase 8 (충돌회피) | Phase 5 연동 |
|---|---|
| `APFVOCore.compute_avoidance()` | `DeceptionValidator.validate()`에서 호출 |
| `SafetyStatus` | 기만 궤적 CAUTION/CRITICAL 시 자동 중단 |

---

## 다음 단계 (Phase 6 준비)

Phase 5 완료 후 `integration/safety_gate_integration.py`에서 안전 게이트(LTL/P0) 연동 인터페이스 정의 → Phase 6에서 LLM 위험 분석기/중재자 구현