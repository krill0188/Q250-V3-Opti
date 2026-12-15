# Phase 6: 위험 분석 + 안전 게이트 명세서

## 목표
다이브 어택(Phase 4), 기만 엔진(Phase 5), 충돌회피(Phase 8)을 **안전하게 조율**하는 게이트 계층 구축

---

## 기능 요구사항 (FR)

### FR-01: LLM 위험 분석기 (RiskAnalyzer)
- **입력**: 현재 비행 상태(`VehicleState`), 활성 기만 명령(`DeceptionCommand`), 위협 평가(`ThreatAssessment`), 충돌회피 상태(`SafetyStatus`), 링크 품질(`LinkQuality`)
- **처리**: 
  - 구조화된 프롬프트로 LLM 호출 (Function Calling 강제)
  - 위험 시나리오 열거 (충돌, 링크 손실, 기만 실패, 풀업 불가, 연료 부족 등)
  - 각 시나리오별 발생 확률(0~1), 심각도(1~5), 완화 방안 도출
  - JSON 스키마 강제 출력 (Pydantic 검증)
- **출력**: `RiskAnalysis` (위험 목록, 종합 위험도, 권장 액션, 신뢰도)
- **주기**: 2Hz (500ms) - 다이브 루프(20Hz)보다 느리게, 기만 엔진(5Hz)보다 빠르게
- **타임아웃**: 200ms (초과 시 캐시된 분석 사용 + 경고)

### FR-02: 위험 인식 중재자 (RiskMediator)
- **입력**: `RiskAnalysis` + 다중 소스 명령 (다이브/기만/충돌회피/수동)
- **로직**:
  - 우선순위 매트릭스 적용 (P0 안전 > P1 기만/다이브 > P2 텔레메트리)
  - 상충 명령 탐지 (예: 기만 패턴이 충돌회피 척력 방향과 반대)
  - LTL 안전 속성 검증 (□¬Collision, ◇Pullup, □(LinkHealthy → ◇Recovery))
  - 승인/거부/수정 결정
- **출력**: `MediationDecision` (승인 명령, 거부 사유, 수정된 파라미터, 에스컬레이션 플래그)
- **주기**: 5Hz (200ms) - 다이브 루프와 동기화

### FR-03: 비상 핸들러 (EmergencyHandler)
- **트리거**: 
  - 중재자 거부 (P0 위반)
  - LLM 타임아웃 3회 연속
  - 링크 완전 두절 (PER > 90% 5초)
  - 배터리 임계값 (< 15%)
  - 지형 충돌 임박 (TTC < 2초)
- **동작**:
  1. 즉시 풀업 명령 발행 (P0)
  2. 모든 기만/다이브/편대 명령 중단
  3. RTL/비상 착륙 모드 전환 (MAVLink `SET_MODE`)
  4. 비상 비콘 전송 (Silvus P0 채널)
  5. 블랙박스 로그 플러시
- **복구**: 수동 해제 시에만 해제 (자동 복구 금지)

### FR-04: LTL 안전 속성 검증기 (LTLSafetyChecker)
- **속성 집합** (하드코딩, 런타임 추가 불가):
  - `G (!collision)` — 항상 충돌 없음
  - `G (pullup_triggered -> F pullup_complete)` — 풀업 트리거되면 결국 완료
  - `G (link_lost -> F (link_restored | emergency_land))` — 링크 두절 시 복구 또는 비상착륙
  - `G (battery_critical -> F emergency_land)` — 배터리 임계 시 비상착륙
  - `G (deception_active -> (speed <= max_speed && angle <= max_angle))` — 기만 중 제약 만족
- **알고리즘**: 유한 상태 추적 (Bounded Model Checking, horizon=50스텝)
- **출력**: 위반 시 `SafetyViolation` (속성, 위반 시점, 추적 경로)

---

## 비기능 요구사항 (NFR)

| ID | 항목 | 기준 |
|---|---|---|
| NFR-01 | 결정론성 | 동일 입력 → 동일 위험 분석/중재 결정 (시드 고정) |
| NFR-02 | 지연시간 | RiskAnalyzer ≤ 200ms (P99), Mediator ≤ 50ms |
| NFR-03 | 가용성 | LLM 실패 시 룰 기반 폴백 (휴리스틱 위험 점수) |
| NFR-04 | 감사성 | 모든 결정(승인/거부/수정) 구조화 로그 저장 |
| NFR-05 | 리소스 | Jetson Orin Nano CPU ≤ 10%, RAM ≤ 256MB (LLM 제외) |

---

## 인터페이스 계약

### 위험 분석 출력
```python
class RiskScenario:
    scenario_id: str
    name: str                    # "COLLISION_TERRAIN", "LINK_LOSS", "DECEPTION_FAILURE"
    probability: float           # 0~1
    severity: int                # 1~5 (5=파괴적)
    mitigation: str              # 완화 방안 설명
    time_horizon_s: float        # 예상 발생까지 시간

class RiskAnalysis:
    scenarios: List[RiskScenario]
    overall_risk_score: float    # 0~100 (가중 합)
    recommended_action: Literal["CONTINUE", "MODIFY", "ABORT", "EMERGENCY"]
    confidence: float            # 0~1 (LLM 응답 품질)
    analysis_time_ms: float
    fallback_used: bool          # 룰 기반 폴백 사용 여부
```

### 중재 결정
```python
class MediationDecision:
    approved_commands: List[Command]    # 승인된 명령 (우선순위 순)
    rejected_commands: List[RejectedCommand]  # 거부된 명령 + 사유
    modified_commands: List[ModifiedCommand]  # 수정된 파라미터
    escalation: bool                    # 비상 핸들러 에스컬레이션 필요
    ltl_violations: List[SafetyViolation]   # LTL 위반 내역
    decision_time_ms: float
```

### LTL 위반
```python
class SafetyViolation:
    property_id: str
    property_formula: str
    violation_step: int
    trace: List[SystemState]  # 카운터예제 경로
    severity: Literal["WARNING", "CRITICAL"]
```

---

## LLM 프롬프트 스키마 (Function Calling)

```json
{
  "name": "analyze_risks",
  "description": "현재 비행 상황 기반 위험 시나리오 분석",
  "parameters": {
    "type": "object",
    "properties": {
      "scenarios": {
        "type": "array",
        "items": {
          "type": "object",
          "properties": {
            "scenario_id": {"type": "string"},
            "name": {"type": "string", "enum": ["COLLISION_TERRAIN", "COLLISION_UAV", "LINK_LOSS", "LINK_DEGRADED", "DECEPTION_FAILURE", "PULLUP_FAILURE", "BATTERY_CRITICAL", "GPS_LOSS", "SENSOR_FAILURE", "WEATHER"]},
            "probability": {"type": "number", "minimum": 0, "maximum": 1},
            "severity": {"type": "integer", "minimum": 1, "maximum": 5},
            "mitigation": {"type": "string"},
            "time_horizon_s": {"type": "number", "minimum": 0}
          },
          "required": ["scenario_id", "name", "probability", "severity", "mitigation", "time_horizon_s"]
        }
      },
      "overall_risk_score": {"type": "number", "minimum": 0, "maximum": 100},
      "recommended_action": {"type": "string", "enum": ["CONTINUE", "MODIFY", "ABORT", "EMERGENCY"]},
      "confidence": {"type": "number", "minimum": 0, "maximum": 1}
    },
    "required": ["scenarios", "overall_risk_score", "recommended_action", "confidence"]
  }
}
```

---

## 검증 기준 (Acceptance Criteria)

| 테스트 ID | 시나리오 | 통과 기준 |
|---|---|---|
| T-61 | 정상 비행 → 위험 분석 → CONTINUE | 200ms 내 분석 완료, 위험도 < 30 |
| T-62 | 지형 충돌 임박 → RiskAnalyzer → HIGH 위험 | `COLLISION_TERRAIN` 확률 > 0.7, 심각도 5 |
| T-63 | 기만 패턴이 VO 척력 위반 → Mediator → MODIFY | 기만 명령 수정 (클램핑/방향 반전) |
| T-64 | 링크 두절 5초 → Mediator → EMERGENCY | 에스컬레이션=true, 비상 핸들러 트리거 |
| T-65 | LTL `G(!collision)` 위반 탐지 | 카운터예제 경로 생성, CRITICAL 플래그 |
| T-66 | LLM 타임아웃 3회 → 폴백 모드 | 룰 기반 분석 자동 전환, `fallback_used=true` |
| T-67 | 비상 핸들러 트리거 → 풀업 + RTL | 100ms 내 풀업 명령, 모드 전환, 비콘 전송 |
| T-68 | 결정론성: 동일 입력 100회 → 동일 출력 | 비트 단위 재현성 |

---

## 의존성
- Phase 4: DiveController, PullupController, DiveFSM
- Phase 5: DeceptionEngine, ThreatAssessmentEngine, SilvusManager
- Phase 8: APFVOCore (SafetyStatus, VO 콘)
- Non-GPS: EKF2Fusion (VehicleState)
- LLM: OpenRouter API (nvidia/nemotron-3-ultra) + Function Calling

---

## 위험 요소 및 완화

| 위험 | 확률 | 영향 | 완화 |
|---|---|---|---|
| LLM 할루시네이션으로 안전 위반 미탐지 | 중간 | P0 | Function Calling 강제 + 스키마 검증 + 룰 기반 폴백 |
| LLM 지연으로 실시간성 위반 | 높음 | P1 | 200ms 하드 타임아웃, 비동기 실행, 캐시 폴백 |
| LTL 검증 상태 폭발 | 낮음 | P1 | Horizon 50 제한, 증분 검증, 핵심 속성만 |
| 중재자 우선순위 로직 버그 | 중간 | P0 | 단위 테스트 100% 커버리지, 속성 기반 테스트 |
| 비상 핸들러 오작동 (불필요한 RTL) | 낮음 | P1 | 다중 조건 AND 게이트, 수동 해제만 허용 |