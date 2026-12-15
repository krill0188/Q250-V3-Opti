# Phase 6: 위험 분석 + 안전 게이트 - CLARIFY 결정사항

## CL-01: LLM 공급자 및 모델
**결정**: OpenRouter 경유 `nvidia/nemotron-3-ultra-550b-a55b` (현재 Hermes 모델과 동일)
- Function Calling 지원 확인됨
- 구조화 출력(JSON 스키마) 강제 가능
- 대안: 로컬 vLLM (Qwen2.5-7B-Instruct) - Phase 7에서 검토

## CL-02: 위험 분석 실행 주기 및 비동기 처리
**결정**: 2Hz (500ms) 비동기 실행 + 다이브 루프(20Hz)와 디커플링
- `RiskAnalyzer.run_cycle()` 별도 태스크 (asyncio)
- 최신 분석 결과 캐시 (`latest_analysis: RiskAnalysis`)
- 다이브/기만 루프는 캐시된 결과 참조 (최대 500ms 지연 허용)
- 타임아웃 200ms → 초과 시 `fallback_used=true`로 룰 기반 폴백 반환

## CL-03: 룰 기반 폴백 위험 모델 (LLM 실패 시)
**결정**: 휴리스틱 점수 가중합 (결정론적, LLM 의존도 0)
```python
FALLBACK_RISK_RULES = {
    # 충돌 위험
    "collision_terrain": lambda s: min(1.0, max(0, (30 - abs(s.position[2]))) / 30 * (s.velocity[2] < -5)),
    "collision_uav": lambda s: 0.8 if s.apf_vo_status == "CRITICAL" else (0.4 if s.apf_vo_status == "CAUTION" else 0.05),
    # 링크 위험
    "link_loss": lambda s: 1.0 if s.link_per > 90 and s.link_duration > 5 else 0.0,
    "link_degraded": lambda s: min(1.0, s.link_per / 50),
    # 기만 위험
    "deception_failure": lambda s: 0.6 if s.deception_active and s.validator_violations else 0.0,
    "pullup_failure": lambda s: 0.9 if s.fsm_state == "PULLUP" and s.pullup_alt < 30 else 0.0,
    # 시스템 위험
    "battery_critical": lambda s: 1.0 if s.battery_pct < 15 else 0.0,
    "gps_loss": lambda s: 0.3 if not s.gps_healthy else 0.0,
}
# 종합 점수 = Σ(prob * severity * weight) / Σ(weight)
```

## CL-04: 중재자 우선순위 매트릭스
**결정**: 3단계 하드코딩 (런타임 변경 불가)
| 우선순위 | 소스 | 액션 타입 | 비고 |
|---|---|---|---|
| **P0** | EmergencyHandler | 풀업, RTL, 비상착륙, 비콘 | 거부 불가, 즉시 실행 |
| **P1** | DiveController / DeceptionEngine | 다이브/기만 명령 | 충돌 시 MODIFY |
| **P2** | SilvusManager / Telemetry | 채널 전환, 상태 보고 | 큐잉 가능 |

- 상충 탐지: P1 명령 간 벡터 내적 < -0.5 (반대 방향) 시 MODIFY
- P0 발생 시 모든 P1/P2 즉시 중단 (preempt)

## CL-05: LTL 검증 범위 및 알고리즘
**결정**: 핵심 5개 속성만 하드코딩, Bounded Model Checking (horizon=50)
- 검증 대상: 충돌/풀업/링크/배터리/기만제약 (사용자 추가 불가)
- 알고리즘: 심볼릭 실행 경로 탐색 (Z3 미사용, 순수 Python)
- 상태 추상화: 연속 상태 → 이산 버킷 (고도 10m, 속도 5m/s, 각도 5°)
- 위반 시: 카운터예제 경로 저장 (최대 100개 히스토리)

## CL-06: 비상 핸들러 트리거 조건 (AND 게이트)
**결정**: 단일 조건 X, 복합 조건으로 오작동 방지
| 트리거 | 조건 (모두 만족 시) |
|---|---|
| 링크 두절 | `PER > 90%` **AND** `duration > 5s` **AND** `no_ack > 10` |
| 배터리 임계 | `battery_pct < 15%` **AND** `voltage < 3.3V/cell` **AND** `not_charging` |
| 지형 충돌 | `TTC < 2.0s` **AND** `descent_rate > 10m/s` **AND** `pullup_not_active` |
| LLM 다중 실패 | `llm_timeout_count >= 3` **AND** `fallback_active` **AND** `risk_score > 70` |
| 중재자 거부 | `mediation_rejected_count >= 2` **AND** `p0_violation` |

- 해제: **수동 전용** (GCS 음성 명령 `EMERGENCY_CANCEL` 또는 물리 스위치)

## CL-07: 결정론성 보장 (시드 관리)
**결정**: 
- `RiskAnalyzer`: 미션별 시드 (`hash(mission_id) ^ 0xSAFE6ATE`)
- `RiskMediator`: 고정 시드 (`0xMED1ATE`) - 상태 머신이므로 재현성 필수
- `LTLSafetyChecker`: 완전 결정론적 (난수 미사용)
- LLM: `temperature=0.0`, `top_p=1.0`, `seed=mission_seed` 강제

## CL-08: 로깅/감사 포맷
**결정**: JSONL (한 줄당 한 결정), 필수 필드 강제
```json
{
  "timestamp": 1234567890.123,
  "mission_id": "mission_001",
  "decision_type": "RISK_ANALYSIS|MEDIATION|LTL_CHECK|EMERGENCY",
  "input_hash": "sha256...",
  "output": {...},
  "fallback_used": false,
  "latency_ms": 45.2
}
```
- 파일: `logs/safety_gate.jsonl` (로테이션 100MB x 5)
- 실시간 스트리밍: MAVLink `SAFETY_GATE_STATUS` (ID 30007)

## CL-09: LLM 프롬프트 템플릿 (버전 관리)
**결정**: 프롬프트 버전 `v1.0` 고정, 변경 시 SpecKit 재실행 필요
```
SYSTEM: "당신은 자율 드론 안전 분석기입니다. 주어진 센서/상태 데이터로부터 위험 시나리오를 열거하고 JSON 스키마대로만 출력하세요. 추측하지 말고 데이터 기반으로만 판단하세요. probability는 0~1, severity는 1~5 정수입니다."

USER_TEMPLATE: |
  비행 상태: {vehicle_state_json}
  활성 기만: {deception_command_json or "none"}
  위협 평가: {threat_assessment_json or "none"}
  충돌회피: {apf_vo_status_json}
  링크 품질: {link_quality_json}
  
  위 위험 시나리오 분석하고 Function Calling으로만 응답하세요.
```

## CL-10: 설정 관리
**결정**: `config/safety/safety_params.yaml` (Pydantic v2)
```yaml
safety_gate:
  risk_analyzer_hz: 2
  mediator_hz: 5
  ltl_horizon: 50
  llm_timeout_ms: 200
  llm_max_retries: 2
  fallback_threshold: 3  # 연속 타임아웃 시 폴백

  emergency:
    link_per_threshold: 90
    link_duration_threshold_s: 5
    battery_pct_threshold: 15
    battery_voltage_threshold_v: 3.3
    ttc_threshold_s: 2.0

  ltl_properties:  # 하드코딩, 수정 불가
    - "G(!collision)"
    - "G(pullup_triggered -> F pullup_complete)"
    - "G(link_lost -> F(link_restored | emergency_land))"
    - "G(battery_critical -> F emergency_land)"
    - "G(deception_active -> (speed <= max_speed && angle <= max_angle))"

  logging:
    path: "logs/safety_gate.jsonl"
    max_file_mb: 100
    rotate_count: 5
```

## 미결정 사항 (TBD)

| ID | 항목 | 비고 |
|---|---|---|
| TBD-01 | LLM 공급자 장애 시 완전 로컬 폴백 모델 | Phase 7에서 vLLM 배포 후 결정 |
| TBD-02 | 다중 드론 편대 안전 게이트 (분산 합의) | Phase 7 스웜 통합 시 |
| TBD-03 | 실전용 안전 케이스 라이브러리 (STANAG 4671 등) | 인증 단계에서 확장 |