# Jetson Orin (sm_87) 하드웨어 조달 및 접근 기록

## 1. 개요
본 문서는 Phase 2 타겟별 DoD 검증을 위한 물리적 Jetson Orin (sm_87) 하드웨어의 조달, 접근, 검증 사양을 기록합니다.

조달 결정: ADR-2026-11-28-001 참조

## 2. 하드웨어 사양

### 기본 사양
| 항목 | 값 |
|------|-----|
| 디바이스 | NVIDIA Jetson Orin (AGX Orin / Orin Developer Kit) |
| GPU 아키텍처 | NVIDIA Ampere (sm_87) |
| CUDA 코어 | Ampere 기반 다수 코어 |
| DLA 코어 | 2개 (NVIDIA Deep Learning Accelerator) |
| 메모리 | 32GB LPDDR5 (AGX) 또는 8GB LPDDR5 (Nano) |
| 스토리지 | 64GB eMMC + NVMe SSD 확장 슬롯 |
| 네트워크 | 1× Gigabit Ethernet, M.2 Key E (Wi-Fi/BT) |
| 전원 | MAXN 모드 지원 (nvpmodel) |
| OS | JetPack 6.x (Ubuntu 22.04, CUDA 12.x, TensorRT 8.x+) |
| SSH | 포트 22, 키 기반 인증 (ed25519) |

### 검증에 사용되는 주요 기능
| 기능 | 검증 목적 | 도구/명령 |
|------|----------|----------|
| CUDA 커널 (sm_87) | 타겟 아키텍처 빌드 및 실행 | `build_cuda.sh Release`, `trajectory_bindings.py` |
| TensorRT INT8 | 캘리브레이션 캐시 생성, 엔진 생성 | `export_tensorrt.py --int8` |
| DLA 실행 | 딥러닝 가속기 레이어 할당 벤치마크 | TensorRT DLA API, `tegrastats` |
| 전력/열 프로파일링 | MAXN 모드 전력 소비 및 열 발생 측정 | `tegrastats`, `/sys/class/thermal` |
| ARM64 배포 바이너리 | 네이티브 이진 파일 배포 검증 | `aarch64-linux-gnu` 툴체인, tar 패키지 |

## 3. 접근 사양 (이미 확보 완료)

### 네트워크
- 정적 IP 구성: `netplan` 기반 (`/etc/netplan/50-cloud-init.yaml` 또는 동등)
- SSH 포트: 22 (변경 가능)
- 호스트명: `jetson.local` 또는 할당된 IP

### 인증
- SSH 키 쌍: `~/.ssh/id_ed25519_q250` (개발자 측), 공개 키는 Jetson 측 `~/.ssh/authorized_keys`에 등록
- GitHub Secrets: `JETSON_HOST`, `JETSON_USER`, `JETSON_KEY_BASE64`, `JETSON_PORT`

### 전원 모드
- `sudo nvpmodel -m 0` (MAXN) — 최대 성능 모드, 전력/열 프로파일링 시 필수

## 4. 검증 파이프라인 (6단계)

스크립트: `scripts/ssh_jetson_setup.sh` (호스트 측), `scripts/jetson_pipeline.sh` (Jetson 측)

| 단계 | 내용 | 검증 항목 |
|------|------|----------|
| 1. Deploy | 소스 코드, 체크포인트, 캘리브레이션 데이터 배포 | SSH 연결, rsync 전송, 디렉터리 생성 |
| 2. Build | CUDA 커널 빌드 (sm_87) | `libtrajectory_kernels.so`, CUDA 백엔드 로드 확인 |
| 3. Calibrate | TensorRT INT8 캘리브레이션 (Entropy + Percentile 99.9%) | `.calib` 캐시, `.engine` 파일 생성 |
| 4. DLA | DLA 실행 및 레이어 할당 테스트 | DLA 코어 수, INT8 레이어 DLA 후보 확인 |
| 5. Power/Thermal | 전력/열 프로파일링 (tegrastats, MAXN) | 전력 소비 (mW), 온도 (°C), 스로틀링 여부 |
| 6. Benchmark | 성능 벤치마크 및 배포 패키지 생성 | 지연 시간(ms), FPS, Throughput, SHA256 체크섬 |

## 5. GitHub Actions 연동

CI 워크플로우: `.github/workflows/ci.yml`

- `cuda-build` job: AWS g5.xlarge (sm_86) 자기 호스팅 러너에서 실행 (Track A)
- Jetson Orin 검증: 수동 트리거 또는 스케줄된 워크플로우로 실행 (Track B)
- 시크릿: `JETSON_HOST`, `JETSON_KEY_BASE64` 등

## 6. 조달 체크리스트

- [ ] Jetson Orin 하드웨어 구매 (AGX 또는 Developer Kit)
- [ ] JetPack 6.x 설치 및 초기 구성
- [ ] netplan 정적 IP 설정 완료
- [ ] SSH 키 기반 인증 설정 완료
- [ ] MAXN 전원 모드 확인 (`nvpmodel -q`)
- [ ] DLA 펌웨어 확인 (`tegrastats` 또는 TensorRT API)
- [ ] GitHub Secrets에 JETSON_HOST/JETSON_KEY_BASE64 등록
- [ ] `scripts/ssh_jetson_setup.sh` 전체 파이프라인 테스트 성공
- [ ] ADR-2026-11-28-001 승인 기록 완료

## 7. 관련 문서

| 문서 | 경로 | 설명 |
|------|------|------|
| ADR-2026-11-28-001 | `docs/adr/2026-11-28-jetson-orin-procurement.md` | 조달 결정 기록 |
| AWS CI 러너 설정 | `docs/AWS_CI_RUNNER_SETUP.md` | Phase 1 (sm_86) 인프라 |
| 시스템 아키텍처 | `docs/architecture.md` | 전체 시스템 설계 |
| SSH 자동화 스크립트 | `scripts/ssh_jetson_setup.sh` | 호스트 측 Jetson 오케스트레이션 |
| 온디바이스 파이프라인 | `scripts/jetson_pipeline.sh` | Jetson 측 검증 실행 |
| Jetson 환경 설정 예시 | `config/jetson.env.example` | 환경 변수 템플릿 |
