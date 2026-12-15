# Q250-V3-Opti Phase 1 Validation Report (AWS g5.xlarge, sm_86)

## 개요
- **태스크**: t_4956b776 — Execute Phase 1 validation on AWS g5.xlarge
- **대상**: AWS g5.xlarge (A10G, sm_86) — Track A Stage 1 Functional DoD (~80% 커버리지, T-01~T-05)
- **상태**: 로컬 검증 완료, AWS 인프라 실행 대기 중 (자격 증명 필요)
- **작성일**: 2026-11-30

---

## 1. 검증 완료 항목 (로컬에서 실행 가능)

### 1.1 스크립트 구문 검증 (bash -n)
| 파일 | 상태 |
|------|------|
| `scripts/aws/provision_g5_instance.sh` | ✅ PASS |
| `scripts/aws/setup_ci_runner.sh` | ✅ PASS |
| `scripts/aws/user_data_g5.sh` | ✅ PASS |
| `scripts/aws/validate_functional_dod.sh` | ✅ PASS |
| `build_cuda.sh` | ✅ PASS |

### 1.2 Python 구문 검증
| 파일 | 상태 |
|------|------|
| `src/cuda/trajectory_bindings.py` | ✅ PASS |
| `src/deployment/export_tensorrt.py` | ✅ PASS |

### 1.3 CI 워크플로 검증
| 파일 | 상태 |
|------|------|
| `.github/workflows/ci.yml` | ✅ 유효한 YAML |

### 1.4 단위 테스트 (pytest)
**결과: 65 passed, 21 skipped, 2 xfailed**

- 스킵된 테스트: TensorRT GPU 관련 테스트 (로컬 환경에 TensorRT/GPU 없음 — 예상됨)
- 통과한 테스트: 테스트 케이스 전체 (cuda_kernels, tensorrt_calibration, trajectory_engine 등)

### 1.5 린트 검증
- **ruff**: `scripts/silvus_monitor.launch.py`는 Python이 아님 (launch 파일, 예상된 E999), `tests/test_arm64_deploy_verifier.py`에 사전 존재 E401 문제 (본 작업과 무관)
- **black**: `src/deployment/export_tensorrt.py` minor 포맷 차이 (빈 줄 추가 필요) — 사전 존재 문제
- **mypy**: numpy 타입 스텁 문제만 발생 (환경 관련, 사전 존재)

---

## 2. 8 Quality Gates 정의 (validate_functional_dod.sh)

| Gate | 검증 항목 | 명령어 | 실행 환경 |
|------|----------|--------|----------|
| 1 | GPU Detection (A10G, sm_86) | `nvidia-smi` | g5.xlarge 인스턴스 |
| 2 | CUDA Toolkit | `nvcc --version` | g5.xlarge 인스턴스 |
| 3 | CUDA Kernel Build | `./build_cuda.sh Release` | g5.xlarge 인스턴스 |
| 4 | CUDA Backend Active | `trajectory_bindings.py` → backend: cuda | g5.xlarge 인스턴스 |
| 5 | CUDA Kernel Tests | `./test_trajectory_kernels` 또는 Python 바인딩 테스트 | g5.xlarge 인스턴스 |
| 6 | TensorRT INT8 Entropy Calibration | `export_tensorrt.py --int8 --calib_method entropy` | g5.xlarge 인스턴스 |
| 7 | TensorRT INT8 Percentile Calibration | `export_tensorrt.py --int8 --calib_method percentile` | g5.xlarge 인스턴스 |
| 8 | Full Python Test Suite + Cache Roundtrip | `python3 -m pytest tests/` + SHA256 체크섬 | g5.xlarge 인스턴스 |

CI 파이프라인(.github/workflows/ci.yml)의 `cuda-build` job은 `runs-on: [self-hosted, cuda, g5]`로, 게이트 1~5를 g5.xlarge 자체 호스트 러너에서 실행. 게이트 6~8은 t_da38f301 완료로 ubuntu-latest(조건부 실행)로 변경됨.

---

## 3. 실행 불가 항목 (차단됨)

### 3.1 AWS g5.xlarge 인스턴스 프로비저닝
- **사유**: AWS 자격 증명(`AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`)이 로컬에 구성되지 않음
- **필요 조건**: 사용자가 `aws configure`로 자격 증명 입력 필요 (채팅으로 전달 불가 — 사용자 선호)
- **스크립트**: `./scripts/aws/provision_g5_instance.sh` (준비 완료, 구문 검증 통과)

### 3.2 GitHub Self-Hosted CI Runner 등록
- **사유**: `GITHUB_PAT` (Personal Access Token, repo scope)와 `GITHUB_REPO_OWNER`가 설정되지 않음
- **필요 조건**: 사용자가 토큰 생성 및 환경 변수 설정 필요
- **스크립트**: `./scripts/aws/setup_ci_runner.sh` (준비 완료, 구문 검증 통과)

### 3.3 CUDA 커널 빌드 및 TensorRT 캘리브레이션
- **사유**: 로컬 머신(macOS)에 NVIDIA GPU/CUDA 툴킷이 설치되지 않음
- **필요 조건**: AWS g5.xlarge (A10G, sm_86) 인스턴스에서 실행 필요
- **검증 스크립트**: `./scripts/aws/validate_functional_dod.sh` (준비 완료, 구문 검증 통과)

---

## 4. AWS 자격 증명 확보 후 실행 순서

```bash
# 1단계: AWS 자격 증명 구성 (사용자 로컬에서 실행)
aws configure
# AWS Access Key ID: <입력>
# AWS Secret Access Key: <입력>
# Default region: us-east-1

# 2단계: g5.xlarge 스팟 인스턴스 프로비저닝
chmod +x scripts/aws/provision_g5_instance.sh
./scripts/aws/provision_g5_instance.sh

# 3단계: 인스턴스 SSH 접속 및 GPU/CUDA 확인
ssh -i ~/.ssh/q250_g5_key.pem ubuntu@<PUBLIC_IP>
nvidia-smi        # A10G, Compute Capability 8.6 예상
nvcc --version    # CUDA 12.x 예상

# 4단계: CI 셀프호스트 러너 등록
export GITHUB_PAT=<토큰>
export GITHUB_REPO_OWNER=<조직명>
chmod +x scripts/aws/setup_ci_runner.sh
./scripts/aws/setup_ci_runner.sh

# 5단계: 8 Quality Gates 실행
chmod +x scripts/aws/validate_functional_dod.sh
./scripts/aws/validate_functional_dod.sh

# 6단계: CI 파이프라인 트리거 (push to main)
git add .
git commit -m "ci: Phase 1 validation on g5.xlarge"
git push origin main
```

---

## 5. 예상 결과 (성공 시)

```
Functional DoD Validation Summary
  PASSED: 8
  FAILED: 0
  Functional DoD Coverage: ~100%
  CI Quality Gate Results:
    Gate 1: ./build_cuda.sh Release              PASS
    Gate 2: trajectory_bindings.py CUDA backend  PASS
    Gate 3: pytest non-CUDA tests                PASS
    Gate 4: export_tensorrt.py INT8 calibration  PASS
    Gate 5: Cache roundtrip                      PASS
  Functional DoD: ALL CHECKS PASSED (~80% coverage for T-01~T-05)
  Stage 1 (Cloud GPU g5.xlarge) Functional DoD: COMPLETE
  Ready to proceed to Stage 2 (Jetson Orin sm_87)
```

---

## 6. 차단 사유 요약

| 차단 항목 | 필요 조건 | 해결 방법 |
|-----------|----------|----------|
| AWS g5.xlarge 프로비저닝 | AWS 자격 증명 | 사용자가 `aws configure`로 로컬 입력 후 재실행 |
| CI 러너 등록 | GitHub PAT (repo scope) | 사용자가 토큰 생성 후 `GITHUB_PAT` 환경 변수 설정 |
| 8 Quality Gates 실행 | NVIDIA GPU (A10G, sm_86) | AWS g5.xlarge 인스턴스에서 `validate_functional_dod.sh` 실행 |

로컬에서 검증 가능한 모든 항목(스크립트 구문, Python 구문, CI YAML, 단위 테스트 65개 통과)은 완료되었습니다. 실제 AWS 인프라 실행은 자격 증명 확보 후 가능합니다.