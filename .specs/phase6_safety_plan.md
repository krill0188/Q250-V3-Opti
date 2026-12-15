# Phase 6: 위험 분석 + 안전 게이트 구현 계획

## 기술 스택
| 구성요소 | 기술 | 버전/비고 |
|---|---|---|
| 핵심 언어 | Python 3.11+ | 타입 힌트 필수 |
| 비동기 | asyncio | 2Hz/5Hz/20Hz 다중 루프 |
| 설정 | Pydantic v2 | YAML + 환경변수 |
| LLM 클라이언트 | openai (OpenRouter 호환) | Function Calling 강제 |
| LTL 검증 | 순수 Python | BMC horizon=50, 상태 추상화 |
| 테스트 | pytest + pytest-asyncio | 결정론성, 속성 기반 테스트 |
| 프로파일링 | py-spy | Jetson 리소스 검증 |

---

## 파일 구조 (신규 12개 + 기존 연동)

```
Q250-V3-Opti/
├── config/
│   └── safety/
│       └── safety_params.yaml           # 설정 (신규)
├── safety/
│   ├── __init__.py                      # 패키지 exports
│   ├── config.py                        # Pydantic 설정 모델
│   ├── models.py                        # RiskAnalysis, MediationDecision, SafetyViolation 등
│   ├── risk_analyzer.py                 # LLM 위험 분석기 (FR-01)
│   ├── risk_mediator.py                 # 위험 인식 중재자 (FR-02)
│   ├── emergency_handler.py             # 비상 핸들러 (FR-03)
│   ├── ltl_checker.py                   # LTL 안전 속성 검증기 (FR-04)
│   ├── fallback_risk.py                 # 룰 기반 폴백 모델 (CL-03)
│   ├── safety_logger.py                 # 구조화 감사 로그 (CL-08)
│   └── prompts.py                       # LLM 프롬프트 템플릿 (CL-09)
├── integration/
│   ├── safety_gate_integration.py       # 안전 게이트 통합 (Dive/Deception/Silvus 연동)
│   └── __init__.py
├── tests/
│   ├── test_risk_analyzer.py
│   ├── test_risk_mediator.py
│   ├── test_emergency_handler.py
│   ├── test_ltl_checker.py
│   ├── test_fallback_risk.py
│   ├── test_safety_gate_integration.py
│   └── test_determinism.py
└── scripts/
    └── llm_prompt_test.py               # 프롬프트/Function Calling 검증용
```

---

## 작업 분해 (Tasks)

### T-61: 설정 및 데이터 모델 (`config.py`, `models.py`, `safety_params.yaml`)
- [ ] `SafetyGateConfig` Pydantic 모델 (CL-10 YAML 매핑)
- [ ] `RiskScenario`, `RiskAnalysis`, `MediationDecision`, `SafetyViolation`, `SystemState` 데이터 클래스
- [ ] LLM Function Calling 스키마 정의 (Pydantic → JSON Schema 변환)
- [ ] MAVLink 커스텀 메시지 ID 확장 (30007: SAFETY_GATE_STATUS)
- [ ] 안전 로거 설정 (JSONL, 로테이션)
- **예상**: 3시간

### T-62: LLM 위험 분석기 (`risk_analyzer.py`)
- [ ] `RiskAnalyzer` 클래스 (2Hz 비동기 루프)
- [ ] OpenRouter 클라이언트 래퍼 (타임아웃, 재시도, Function Calling)
- [ ] 프롬프트 템플릿 적용 (CL-09, `prompts.py`에서 로드)
- [ ] 입력 데이터 수집: VehicleState, DeceptionCommand, ThreatAssessment, APFVOStatus, LinkQuality
- [ ] 출력 파싱/검증: Function Calling 결과 → `RiskAnalysis` (Pydantic)
- [ ] 캐시 관리: `latest_analysis` (스레드 안전)
- [ ] 타임아웃/에러 처리: 200ms 하드 타임아웃, 폴백 트리거
- [ ] 단위 테스트: 모의 입력 → 스키마 준수 출력, 타임아웃 시 폴백
- **예상**: 6시간

### T-63: 룰 기반 폴백 위험 모델 (`fallback_risk.py`)
- [ ] `FallbackRiskModel` 클래스 (CL-03 구현)
- [ ] 8종 위험 시나리오 휴리스틱 함수 구현
- [ ] 가중합 종합 점수 계산 (결정론적)
- [ ] `RiskAnalysis` 포맷으로 출력 (LLM 출력과 동일 인터페이스)
- [ ] 단위 테스트: 경계값(임계값 근처) → 기대 확률/심각도
- **예상**: 3시간

### T-64: 위험 인식 중재자 (`risk_mediator.py`)
- [ ] `RiskMediator` 클래스 (5Hz 루프)
- [ ] 우선순위 매트릭스 적용 (CL-04, P0 > P1 > P2)
- [ ] 상충 명령 탐지: 벡터 내적 기반 방향 상충 판정
- [ ] 명령 수정 로직: 클램핑/방향 반전/지속시간 단축
- [ ] LTL 위반 연동: `LTLSafetyChecker` 결과 반영
- [ ] 출력: `MediationDecision` (승인/거부/수정/에스컬레이션)
- [ ] 단위 테스트: 상충 케이스 20종 → 올바른 수정/거부
- **예상**: 5시간

### T-65: LTL 안전 속성 검증기 (`ltl_checker.py`)
- [ ] `LTLSafetyChecker` 클래스
- [ ] 상태 추상화: 연속 → 이산 버킷 (고도 10m, 속도 5m/s, 각도 5°)
- [ ] 5개 핵심 속성 하드코딩 (CL-05)
- [ ] Bounded Model Checking: horizon=50, 전방 탐색
- [ ] 카운터예제 경로 생성 (위반 시)
- [ ] 증분 검증: 이전 스텝 결과 재사용
- [ ] 단위 테스트: 위반 시나리오 10종 → 카운터예제 생성
- **예상**: 5시간

### T-66: 비상 핸들러 (`emergency_handler.py`)
- [ ] `EmergencyHandler` 클래스 (이벤트 드리븐)
- [ ] 5종 트리거 조건 구현 (CL-06, AND 게이트)
- [ ] 비상 시퀀스: 풀업 → 명령 중단 → RTL/비상착륙 → 비콘 → 로그 플러시
- [ ] MAVLink `SET_MODE` 발행 (RTL/AUTO.LAND)
- [ ] Silvus P0 채널 비상 비콘 전송
- [ ] 수동 해제만 허용 (자동 복구 금지)
- [ ] 단위 테스트: 각 트리거 조건 경계값 → 트리거/미트리거
- **예상**: 4시간

### T-67: 안전 게이트 통합 (`safety_gate_integration.py`)
- [ ] `SafetyGateIntegrator` 클래스
- [ ] DiveController + DeceptionEngine + SilvusManager 연동
- [ ] 위험 분석기 → 중재자 → 비상 핸들러 파이프라인
- [ ] 주기적 동기화: 2Hz/5Hz/20Hz 루프 간 데이터 공유
- [ ] MAVLink 브릿지: `SAFETY_GATE_STATUS` 주기 발행 (1Hz)
- [ ] 감사 로그 연동: `SafetyLogger` 자동 기록
- [ ] 통합 테스트: SITL 시나리오 5종 (정상/충돌/링크두절/배터리/LLM실패)
- **예상**: 5시간

### T-68: 안전 로거 (`safety_logger.py`)
- [ ] `SafetyLogger` 클래스 (비동기 JSONL)
- [ ] 결정 유형별 필수 필드 강제 (CL-08)
- [ ] 입력 해시 계산 (SHA-256, 재현성 검증용)
- [ ] 로테이션 (100MB x 5)
- [ ] 통계: 결정 유형별 카운트, 폴백 사용률, 평균 지연시간
- **예상**: 2시간

### T-69: LLM 프롬프트 템플릿 (`prompts.py`)
- [ ] 시스템 프롬프트 + 유저 템플릿 (CL-09)
- [ ] Function Calling JSON 스키마 내장 (Pydantic 모델에서 자동 생성)
- [ ] 버전 관리: `PROMPT_VERSION = "v1.0"`
- [ ] 프롬프트 테스트 CLI: `scripts/llm_prompt_test.py`
- **예상**: 2시간

### T-70: 테스트 스위트 작성
- [ ] `test_risk_analyzer.py`: LLM 모킹 + Function Calling 검증, 폴백 전환
- [ ] `test_risk_mediator.py`: 우선순위/상충/수정 30 케이스
- [ ] `test_emergency_handler.py`: 5종 트리거 × 경계값 = 20 케이스
- [ ] `test_ltl_checker.py`: 5개 속성 × 위반/비위반 = 10 케이스
- [ ] `test_fallback_risk.py`: 휴리스틱 함수 단위 테스트 50 케이스
- [ ] `test_safety_gate_integration.py`: SITL 5시나리오 (E2E)
- [ ] `test_determinism.py`: 동일 입력 100회 → 비트 단위 동일 (전 모듈)
- **예상**: 8시간

---

## 의존성 그래프

```
T-61 (설정/모델/프롬프트)
    ├── T-63 (폴백 모델) ──────────────────┐
    ├── T-62 (LLM 분석기) ←────────────────┤ (폴백 연동)
    │       ├── T-64 (중재자) ←────────────┤ (위험 분석 입력)
    │       │       ├── T-65 (LTL 검증) ←──┤ (위반 입력)
    │       │       ├── T-66 (비상 핸들러) ←┤ (에스컬레이션)
    │       │       └── T-67 (통합) ←──────┘ (전체 연동)
    ├── T-68 (로거) ←────────────────────── (모든 결정 기록)
    └── T-70 (테스트) ←──────────────────── (모듈별 + 통합)
```

---

## 위험 및 완화

| 작업 | 위험 | 완화 |
|---|---|---|
| T-62 | LLM 응답 스키마 불일치 | Pydantic 강제 검증, 재시도 2회, 폴백 자동 전환 |
| T-62 | OpenRouter 지연/장애 | 200ms 하드 타임아웃, 비동기 실행, 로컬 캐시 |
| T-65 | 상태 공간 폭발 (BMC) | Horizon 50 제한, 추상화 버킷 크기 조정, 핵심 속성만 |
| T-66 | 비상 핸들러 오작동 | AND 게이트 다중 조건, 수동 해제만, 시뮬 전용 모드 |
| T-67 | 다중 루프 동기화 지터 | 절대 타임스탬프 + 락프리 큐, 최대 1사이클 버퍼링 |

---

## 리소스 추정 (Jetson Orin Nano 8GB)

| 모듈 | CPU (%) | RAM (MB) | 비고 |
|---|---|---|---|
| RiskAnalyzer (2Hz, LLM 제외) | 1% | 20 | 프롬프트 구성/파싱만 |
| FallbackRisk (폴백 시) | <1% | 10 | 단순 연산 |
| RiskMediator (5Hz) | 2% | 30 | 벡터 연산, 우선순위 정렬 |
| LTLSafetyChecker (5Hz) | 3% | 50 | BMC 탐색 (horizon=50) |
| EmergencyHandler | <1% | 10 | 이벤트 드리븐 |
| SafetyLogger | <1% | 15 | 비동기 쓰기 |
| **합계 (LLM 제외)** | **~7%** | **~135MB** | **NFR-05 만족** |
| LLM API 호출 (외부) | 네트워크 | - | OpenRouter, 200ms 타임아웃 |

---

## 마일스톤

| 마일스톤 | 목표일 | 산출물 |
|---|---|---|
| M6-1: 핵심 모델/설정/프롬프트 | Day 1 | `config.py`, `models.py`, `prompts.py`, `safety_params.yaml` |
| M6-2: 폴백 + LLM 분석기 | Day 2-3 | `fallback_risk.py`, `risk_analyzer.py` |
| M6-3: 중재자 + LTL + 비상 | Day 4-5 | `risk_mediator.py`, `ltl_checker.py`, `emergency_handler.py` |
| M6-4: 통합 + 로거 | Day 6 | `safety_gate_integration.py`, `safety_logger.py` |
| M6-5: 테스트 + 검증 | Day 7 | 전체 테스트 스위트, SITL 5시나리오 통과 |

---

## Phase 4/5/8 연동 포인트

| Phase 4 (다이브) | Phase 6 연동 |
|---|---|
| `DiveController.control_loop()` (20Hz) | `SafetyGateIntegrator`에서 `latest_mediation` 참조 |
| `DiveFSM` 상태 (PULLUP/EMERGENCY) | `RiskAnalyzer` 입력, `EmergencyHandler` 트리거 |
| `PullupController` 트리거 | LTL `G(pullup_triggered -> F pullup_complete)` 검증 |

| Phase 5 (기만) | Phase 6 연동 |
|---|---|
| `DeceptionEngine` 활성 명령 | `RiskAnalyzer` 입력, `RiskMediator` 상충 탐지 |
| `ThreatAssessmentEngine` 출력 | `RiskAnalyzer` 입력 (위협 기반 위험) |
| `SilvusManager` 링크 품질 | `RiskAnalyzer` 입력, `EmergencyHandler` 링크 두절 트리거 |

| Phase 8 (충돌회피) | Phase 6 연동 |
|---|---|
| `APFVOCore.compute_avoidance()` 결과 | `RiskAnalyzer` 입력 (`SafetyStatus`, VO 콘) |
| `SafetyStatus` (SAFE/CAUTION/CRITICAL) | 폴백 모델 `collision_uav` 확률 계산 |
| 기만 궤적 VO 검증 | `RiskMediator` 상충 탐지 (기만 vs 회피 방향) |

---

## 다음 단계 (Phase 7 준비)

Phase 6 완료 후:
1. `integration/safety_gate_integration.py`에서 전체 파이프라인 검증
2. SITL 24시간 무장애 테스트 (Phase 7 T-71~)
3. 실기동 30분 90% 성공률 검증 (Phase 7 T-75~)
4. GitHub Self-hosted Runner 구성 → CI GPU 게이트 활성화