# Phase 5: 기만 엔진 + Silvus 통신 - CLARIFY 결정사항

## CL-01: 위협 평가 입력 소스
**결정**: Phase 4/8/Non-GPS 기존 모듈 재사용 + 시뮬레이션 주입
- 실센서: MAVLink `RADAR_REPORT`(커스텀), `OPTICAL_FLOW_RAD`, `ESM_REPORT`(커스텀)
- 시뮬레이션: `scripts/sim_threats.py`에서 가상 위협 생성 → MAVLink 인젝션
- 비고: 실제 하드웨어 연동은 Phase 7 통합 단계에서

## CL-02: 위협-패턴 매핑 알고리즘
**결정**: 룰 기반 결정표 + 점수 가중치 (ML 모델 Phase 7로 이관)
```python
# 위협 유형 × 패턴 적합도 매트릭스 (0~100)
THREAT_PATTERN_SCORE = {
    "RADAR":     {"spiral_dive": 90, "multi_pulse": 85, "sine_dive": 40, "random_jink": 30, "fake_crash": 20},
    "IR":        {"fake_crash": 95, "sine_dive": 70, "multi_pulse": 60, "spiral_dive": 30, "random_jink": 25},
    "OPTICAL":   {"random_jink": 90, "multi_pulse": 80, "sine_dive": 50, "spiral_dive": 40, "fake_crash": 35},
    "RF":        {"spiral_dive": 80, "sine_dive": 75, "multi_pulse": 70, "random_jink": 40, "fake_crash": 30},
    "UNKNOWN":   {"multi_pulse": 100, "spiral_dive": 50, "sine_dive": 40, "random_jink": 40, "fake_crash": 30},
}
```
- 선택: `argmax(score[threat_type] * threat.confidence)`
- 동점 시: Multi-Pulse 우선 (종합 대응)

## CL-03: 기만 엔진 실행 주기 및 동기화
**결정**: 5Hz (200ms) 비동기 실행 + 다이브 루프(20Hz)와 타임스탬프 동기화
- `DeceptionEngine.run_cycle()` 별도 태스크
- `start_time` 절대 시각으로 다이브 컨트롤러와 동기화
- 기만 명령은 `DiveController.handle_deception_command()`로 주입

## CL-04: Silvus 채널 전환 트리거
**결정**: PER > 10% 또는 RSSI < -85dBm 지속 3초 시
- 채널 후보: 사전 스캔된 5개 채널 중 최고 SNR
- 전환 중 메시지 큐잉 (최대 100개, P0 드롭하지 않음)
- 전환 완료 후 `LinkQuality` 발행으로 상위 계층 통보

## CL-05: 메시지 직렬화 포맷
**결정**: CBOR (작은 크기, 빠른 파싱) + 메시지 타입별 스키마
```python
# cbor2 라이브러리 사용
# 스키마: msgpack 스펙 참조하여 Pydantic 모델로 정의
```
- MAVLink 페이로드에 CBOR 임베딩 (커스텀 메시지 ID: 30000~30099)

## CL-06: 기만-다이브 제약 검증 레이어
**결정**: `DeceptionValidator` 별도 클래스 (T-53 검증용)
```python
class DeceptionValidator:
    def validate(pattern_traj: DiveTrajectory, dive_cmd: DiveCommand) -> ValidationResult:
        # 속도/각도/고도 하드 제약 검사
        # 충돌회피(APF+VO) 연동: 기만 궤적에 VO 콘 검사
        # 위반 시: 클램핑된 궤적 반환 + 경고 플래그
```
- 검증 실패 시: 기만 중단 + 풀업 연동

## CL-07: 결정론성 보장 (시드 관리)
**결정**: `DeceptionEngine` 인스턴스별 독립 RNG (`np.random.Generator`)
- 시드 = `hash(threat_signature + mission_id) % 2**32`
- Multi-Pulse 시퀀스 생성 시 서브시드 분할 사용
- 테스트: 동일 입력 → 비트 단위 동일 출력 검증

## CL-08: 기만 효과 모델 (시뮬레이션용)
**결정**: 간단한 확률 모델 (Phase 7에서 ML 기반으로 교체)
```python
DECEPTION_EFFECTIVENESS = {
    ("RADAR", "spiral_dive"):     0.45,  # 피격률 45% 감소
    ("IR", "fake_crash"):         0.60,
    ("OPTICAL", "random_jink"):   0.50,
    ("RF", "spiral_dive"):        0.35,
    ("UNKNOWN", "multi_pulse"):   0.40,
}
# 미사용 조합: 0.15 기본값
```
- 로그 기록: `deception_log.jsonl` (후학습 데이터용)

## CL-09: 에러/예외 처리 전략
**결정**: 계층별 격리
| 계층 | 에러 처리 |
|---|---|
| 위협 평가 | 개별 트랙 실패 시 해당 트랙만 드롭, 전체 평가 지속 |
| 기만 엔진 | 패턴 생성 실패 → 이전 패턴 유지 + 경고 |
| Silvus | 채널 전환 실패 → 5초 후 재시도, 최대 3회 |
| 통합 조정자 | 모든 하위 에러 수집 → 안전 게이트(P0)로 에스컬레이션 |

## CL-10: 설정 관리
**결정**: `config/deception/deception_params.yaml` (Pydantic v2)
```yaml
deception:
  engine_hz: 5
  threat_confidence_threshold: 0.7
  max_deception_duration_s: 15.0
  validator:
    enable_vo_check: true
    vo_time_horizon_s: 3.0
  silvus:
    per_threshold_pct: 10.0
    rssi_threshold_dbm: -85.0
    channel_scan_list: [1, 6, 11, 14, 19]
    queue_max_size: 100
```
- `get_deception_config()` 싱글톤 패턴 (Phase 4와 동일)

---

## 미결정 사항 (추후 결정)

| ID | 항목 | 비고 |
|---|---|---|
| TBD-01 | 실전용 위협 라이브러리 (미사일 DB) | Phase 7 데이터 수집 후 |
| TBD-02 | Silvus 펌웨어 API 버전 고정 | 하드웨어 수령 후 확인 |
| TBD-03 | 기만 효과 실측 지표 정의 | 필드 테스트 후 확정 |