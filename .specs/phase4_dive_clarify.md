# Phase 4: 다이브 어택 - 사양 명확화 (SpecKit /clarify)

> **목적**: Phase 4 사양의 모호성 해소 및 결정 사항 기록
> **기준**: `.specs/phase4_dive_spec.md` 검토 결과

---

## 결정된 사항 (Decisions)

### CL-01: MPC 솔버 선택
**결정**: **CVXPY + OSQP** (Convex QP, 실시간성 검증됨)
- **이유**: OSQP는 임베디드 최적화에 특화, warm-start 지원, Jetson Orin Nano에서 검증됨
- **대안**: ECOS (정확도 높으나 느림), qpOASES (C++ 연동 복잡)
- **구현**: `dive/trajectory/mpc_optimizer.py`에서 `cvxpy.Problem` + `OSQP` solver

### CL-02: LUT 캐시 저장 방식
**결정**: **인메모리 + 디스크 영속화 (JSON)**
- **인메모리**: LRU 캐시 (최대 1000 엔트리), O(1) 조회
- **디스크**: `config/dive/lut_cache.json` 시작 시 로드, 종료/주기적 저장
- **키 구조**: `(round(alt/10)*10, round(angle/5)*5, round(speed/5)*5, round(pullup/10)*10)` → 10m/5°/5m/s/10m 양자화

### CL-03: 기하학적 폴백 상세
**결정**: **3구간 해석적 궤적** (원호 진입 + 직선 다이브 + 원호 풀업)
```
구간 1 (진입 원호): R = V²/(g·tan(φ_max)), 진입 피치 램프 0→dive_angle
구간 2 (직선 다이브): 일정 각도/속도, 풀업 고도까지
구간 3 (풀업 원호): R = V²/(g·(n_max-1)), 피치업 램프 dive_angle→0
```
- **제약 클램핑**: `max_dive_speed=80`, `max_dive_angle=80`, `min_pullup_alt=30` 하드코딩
- **연산 시간**: < 2ms (해석적 계산만)

### CL-04: 기만 패턴 파라미터 확정
**결정**: **범위 내 랜덤화 + 시드 고정** (재현성 위해)

| 패턴 | 파라미터 | 범위 | 기본값 |
|------|----------|------|--------|
| SPIRAL_DIVE | radius_m | 50-200 | 100 |
| | turn_rate_dps | 10-30 | 20 |
| | descent_rate_mps | 5-15 | 10 |
| SINE_DIVE | amplitude_deg | ±10-30 | ±20 |
| | frequency_hz | 0.2-1.0 | 0.5 |
| | descent_rate_mps | 5-15 | 10 |
| RANDOM_JINK | max_angle_change_deg | ±15-45 | ±30 |
| | min_segment_s | 0.5-2.0 | 1.0 |
| | descent_rate_mps | 5-15 | 10 |
| FAKE_CRASH | dive_angle_deg | 70-85 | 80 |
| | duration_s | 2-5 | 3 |
| | pullup_alt_m | 30-50 | 40 |
| MULTI_PULSE | pulse_count | 3-5 | 4 |
| | pulse_interval_s | 1-3 | 2 |
| | pattern_sequence | [SPIRAL, SINE, JINK] | 고정 |

### CL-05: 풀업 트리거 우선순위
**결정**: **OR 조건** (어느 하나라도 만족 시 트리거)
1. 고도 기반: `current_alt <= pullup_alt` (최우선, 하드 제약)
2. 라이다 기반: `lidar_dist <= 50m AND vertical_speed < -5m/s`
3. 시간 기반: `dive_duration >= max_dive_time` (기본 20s)
4. 지형 기반: `terrain_alt + 30m >= current_alt` (DEM 연동 시)

### CL-06: DEM 연동 여부
**결정**: **Phase 4에서는 제외, 인터페이스만 정의**
- `dive/pullup/terrain_aware.py`에 스텁 구현
- Phase 5/6에서 DEM 로더 연동 시 구현
- 현재는 고도/라이다/시간 트리거만 작동

### CL-07: Silvus/IQP 연동
**결정**: **Phase 4에서는 다이브 궤적에 영향 없음**
- IQP 재최적화는 통신 채널/주파수만 변경
- 다이브 중 링크 품질 저하 시 → 안전 게이트(T-74)에서 처리
- Phase 5에서 `swarm/reopt_pipeline.py`와 연동

### CL-08: 좌표계 및 단위
**결정**: **NED (North-East-Down) 미터법, SI 단위 통일**
- 위치: `Vector3` (x=North, y=East, z=Down) 미터
- 속도: `Vector3` m/s
- 각도: 라디안 (내부), 도 (인터페이스/로그)
- 시간: 초 (UNIX timestamp)

### CL-09: MAVLink 메시지 사용
**결정**: **기존 커스텀 메시지 활용 + 필요 시 확장**
- 다이브 상태: `SILVUS_LINK_STATUS` (30010) 확장 또는 새 메시지 30020~30022 할당
- Phase 4에서는 기존 MAVROS2 토픽(`/mavros/setpoint_velocity/cmd_vel`, `/mavros/setpoint_raw/attitude`) 직접 사용
- 별도 MAVLink 메시지 추가는 Phase 5에서

---

## 미결정 사항 (Open Questions) - 사용자 승인 필요

### OQ-01: MPC 예측 호라이즌 길이
- **옵션 A**: 20스텝 (1초 @ 20Hz) - 빠름, 단기 최적만
- **옵션 B**: 50스텝 (2.5초 @ 20Hz) - 느림, 더 나은 전역 최적
- **권장**: **A (20스텝)** - 실시간성 우선, LUT로 보완
- **결정 대기**: 사용자 승인

### OQ-02: LUT 캐시 사전 생성 여부
- **옵션 A**: 오프라인 사전 생성 (파라미터 공간 그리드 탐색)
- **옵션 B**: 온디맨드 생성 (첫 요청 시 계산 후 캐시)
- **권장**: **B (온디맨드)** - 구현 단순, 파라미터 공간 광범위
- **결정 대기**: 사용자 승인

### OQ-03: 기만 패턴 동시 실행 vs 순차 실행
- **옵션 A**: 순차 (한 번에 하나, 전환 시 블렌딩)
- **옵션 B**: 동시 (여러 패턴 가중치 합성)
- **권장**: **A (순차 + 블렌딩)** - 구현 단순, 안전성 높음
- **결정 대기**: 사용자 승인

### OQ-04: 풀업 기동 최대 피치율
- **옵션 A**: 30°/s (보수적, 구조 안전)
- **옵션 B**: 45°/s (공격적, 빠른 회복)
- **권장**: **A (30°/s)** - PX4 기본 `MC_PITCHRATE_MAX` 180°/s 대비 여유
- **결정 대기**: 사용자 승인

---

## 승인 요청

> **다음 명령으로 승인/수정**: 
> - `"CL-01~09 확정, OQ-01:A, OQ-02:B, OQ-03:A, OQ-04:A 로 진행"` 
> - 또는 개별 수정 사항 제시

승인 후 **PLAN** 단계로 진행합니다.