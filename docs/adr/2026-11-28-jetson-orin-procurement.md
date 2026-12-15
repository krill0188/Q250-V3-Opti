# ADR-2026-11-28-001: Jetson Orin (sm_87) 물리적 하드웨어 조달 (Phase 2 타겟별 검증)

## 상태
승인됨

## 배경
Agora 동의안 t_f02cc09d에 따라, Q250-V3-Opti 프로젝트의 DoD(Definition of Done) 검증 전략은 2트랙으로 수립됨:

- **Phase 1 (AWS g5.xlarge, sm_86)**: 전체 DoD의 80% — CUDA 커널, TensorRT FP16, INT8 캘리브레이션 알고리즘, CI 품질 게이트
- **Phase 2 (물리적 Jetson Orin, sm_87)**: 나머지 20% — DLA 실행, 네이티브 INT8 캘리브레이션 캐시 생성, 전력/열 프로파일링, ARM64 네이티브 배포 바이너리

Phase 1은 AWS g5.xlarge 인스턴스로 진행 중이며(개발자 태스크 t_25efd9c4, t_04871e58 완료), Phase 2를 위해 물리적 Jetson Orin (sm_87) 하드웨어 조달이 필요함.

물리적 하드웨어가 없이는 DLA 레이어 할당 벤치마크, 네이티브 INT8 .calib 캐시 생성, tegrastats 기반 전력/열 측정, ARM64 네이티브 이진 파일 배포 검증이 불가능함.

## 결정
Jetson Orin 모듈(SoM 또는 개발자 키트)을 조달하여 Phase 2 타겟별 DoD 검증 환경으로 확정함.

### 하드웨어 사양
| 항목 | 사양 | 비고 |
|------|------|------|
| 모델 | NVIDIA Jetson Orin (AGX Orin 또는 Orin Nano/Devkit) | sm_87 (Ampere 아키텍처) |
| GPU | NVIDIA Ampere 아키텍처, CUDA 코어 다수 | sm_87 지원 |
| DLA | NVIDIA DLA(Deep Learning Accelerator) 코어 2개 | INT8 가속 전용 |
| 메모리 | 32GB (AGX) 또는 8GB (Nano) LPDDR5 | 모델/데이터셋 크기에 따라 선택 |
| 스토리지 | 64GB+ eMMC 또는 NVMe SSD | INT8 엔진/캐시 저장 |
| 네트워크 | Gigabit Ethernet, Wi-Fi 6 | SSH/SCP 배포용 |
| OS | JetPack 6.x (Ubuntu 22.04 기반) | CUDA 12.x, TensorRT 8.x/9.x |
| 전원 모드 | MAXN (최대 성능) | tegrastats 프로파일링용 |

### 조달 경로
- 옵션 A: NVIDIA 공식 스토어 / 공인 대리점 (Jetson Orin Developer Kit)
- 옵션 B: 예산 절감을 위한 중고/리퍼비시 (검증 후 사용)
- 옵션 C: 기관 예산 승인 후 구매 (국정원 네트워크 구축·운영 경력직 면접 준비 프로젝트와 연계)

### 접근 방식 (기존 작업 연계)
이미 개발자 태스크 t_f7c643cf, t_b53b2ab5, t_db74d330에서 다음이 완료됨:
- SSH 키 기반 인증 (`~/.ssh/id_ed25519_q250`)
- netplan 정적 IP 구성
- MAXN 전원 모드 설정
- DLA 펌웨어 확인
- GitHub Secrets에 JETSON_HOST/JETSON_KEY_BASE64 등록

## 대안
| 대안 | 장점 | 단점 | 결정 사유 |
|------|------|------|----------|
| AWS g5.xlarge만 사용 (sm_86) | 즉시 가용, 인프라 구축 불필요 | DLA 없음, sm_87 아님, 전력/열 프로파일링 불가능 | Phase 2의 20% 타겟별 검증 요구사항 충족 불가 |
| Jetson Orin Nano (보급형) | 저렴, 전력 효율적 | DLA 코어 수 적음, 메모리 제한적 | 예산 제약 시 대안으로 보류 |
| Jetson Orin AGX (고성능) | DLA 2코어, 32GB 메모리, 풀 성능 | 비용 높음 | Phase 2 검증에 가장 적합 |

## 결과
### 긍정적
- Phase 2 타겟별 DoD 검증 20% 완전 커버 가능
- DLA 실행/레이어 할당 벤치마크 가능
- 네이티브 INT8 .calib 캐시 생성 및 엔진 생성 검증
- tegrastats 기반 전력/열 프로파일링 (MAXN 모드)
- ARM64 sm_87 네이티브 배포 바이너리 검증

### 부정적/리스크
- 하드웨어 조달 비용 발생 (Jetson Orin AGX 기준 고가)
- 물리적 하드웨어 유지보수 필요 (전원, 네트워크, SSH 접근)
- 개발 환경과 타겟 환경 간 환경 차이 관리 필요

### 완화 방안
- Phase 1에서 검증된 코드/스크립트를 Phase 2로 재사용 (ssh_jetson_setup.sh, jetson_pipeline.sh)
- AWS g5.xlarge로 기능 검증 후 Jetson Orin으로 타겟별 검증만 수행
- 하드웨어 접근 문서화 (netplan, SSH, MAXN, 6단계 파이프라인)

## 관련 문서
- docs/AWS_CI_RUNNER_SETUP.md — Phase 1 AWS g5.xlarge CI 러너 설정
- docs/architecture.md — Q250-V3-Opti 시스템 아키텍처
- scripts/ssh_jetson_setup.sh — Jetson Orin SSH 자동화 파이프라인
- scripts/jetson_pipeline.sh — Jetson Orin 온디바이스 검증 파이프라인
- config/jetson.env.example — Jetson Orin SSH 환경 설정 예시

## 승인자
- Architect (설계자): 본 ADR 작성 및 승인
- Developer (개발자): 구현 관점 검토 완료
- Reviewer (리뷰어): 검토 완료
