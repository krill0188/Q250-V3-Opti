# Q250-V3-Opti Mission Check

> 목적: Q250-V3-Opti를 **Windows 11 + WSL2 Ubuntu 22.04 타겟 PC**에서 SpecKit + 범용 AI 플랫폼 기반으로 운영하기 위한 단일 점검 문서.
>
> 현재 판정 기준일: 2026-12-08
>
> 범위: Windows 11은 호스트, WSL2 Ubuntu는 ROS 2/PX4/Gazebo 실행 환경이다. Jetson Orin은 별도 배포·실기동 대상이며 WSL2 타겟 PC와 동일한 장치로 간주하지 않는다.
>
> 안전 원칙: 이 문서는 설치·시뮬레이션·읽기 전용 하드웨어 식별을 다룬다. FC heartbeat와 운용자 승인이 확인되기 전에는 ARM, TAKEOFF, LAND, RTL 등 상태 변경 명령을 보내지 않는다.

---

## 1. 현재 판정

| 영역 | 현재 상태 | 다음 조건 |
|---|---|---|
| 기획·설계 | PASS | 유지 |
| SpecKit 작업 구조 | PASS | 타겟에서 CLI와 문서 확인 |
| Hermes/Agora/Paperclip 구조 | PASS | 타겟에서 런타임 round-trip 확인 |
| 데이터 전처리 코드 | PASS | 실제 데이터셋 복원·SHA-256 확인 |
| 모델·체크포인트 | PARTIAL | 모델 입력/출력과 재현 추론 확인 |
| ROS 2 | BLOCKED on Mac | 타겟에 ROS 2 Humble 설치 |
| PX4 SITL/Gazebo | NOT_CHECKED | PX4·Gazebo·bridge 실제 실행 |
| CUDA/TensorRT | BLOCKED on Mac | NVIDIA GPU 또는 Jetson Orin에서 실행 |
| Jetson Orin | NOT_CHECKED | SSH·ARM64·sm_87·JetPack 확인 |
| 실제 FC | NOT_CHECKED | 읽기 전용 heartbeat 확인 |
| 실기동 | NOT_READY | SITL과 하드웨어 preflight를 별도 통과한 뒤 판단 |

현재 Mac은 **개발·문서·코드 검토 호스트**로 사용하고, 타겟 PC를 **ROS 2/PX4/Gazebo/CUDA 실행 호스트**로 사용한다.

---

## 2. 운영 토폴로지

```text
[Mac 개발 호스트]
  ├─ Git 저장소/문서/SpecKit 검토
  ├─ 범용 AI 플랫폼 관리
  └─ SSH 또는 Git으로 타겟 PC 관리

[Windows 11 호스트]
  ├─ WSL2
  ├─ Windows NVIDIA driver
  ├─ Docker Desktop / WSL integration (선택)
  └─ USB/네트워크 장치 전달 정책

[WSL2 Ubuntu 22.04: Q250 시뮬레이션 타겟]
  ├─ ROS 2 Humble
  ├─ PX4 SITL
  ├─ Gazebo Harmonic
  ├─ MicroXRCE-DDS-Agent
  ├─ ros_gz_bridge
  └─ Q250 ROS 2 workspace

[Jetson Orin: 별도 실제 운용 컴퓨터]
  ├─ JetPack/CUDA/TensorRT
  ├─ Q250 onboard software
  ├─ MAVLink Router
  ├─ 센서 드라이버
  └─ FC와의 읽기 전용 preflight 및 승인된 시험
```

권장 순서는 다음과 같다.

```text
Mac 검토
→ 타겟 PC baseline
→ Q250 SITL
→ 센서/ROS topic 검증
→ CUDA/TensorRT 검증
→ Jetson 배포
→ FC read-only preflight
→ 안전 승인 후 제한된 하드웨어 시험
```

---

## 3. Windows 11 + WSL2 최초 준비

Windows PowerShell과 WSL2 Ubuntu 명령을 구분한다. Hermes Gateway는 관리자 권한으로 실행하지 않는다.

### 3.1 Windows PowerShell(관리자 1회)

```powershell
wsl --install -d Ubuntu-22.04
wsl --set-default-version 2
wsl --update
wsl --status
```

재부팅 후 **일반 권한 PowerShell**에서 Ubuntu를 실행한다.

```powershell
wsl -d Ubuntu-22.04
```

Windows 11 NVIDIA GPU를 WSL2에서 사용할 경우:

```powershell
nvidia-smi
wsl --status
```

`nvidia-smi`가 Windows에서 정상이어도 WSL2에서 GPU가 보인다는 뜻은 아니다. WSL2 내부에서도 별도로 확인한다.

### 3.2 WSL2 Ubuntu 내부

```bash
cat /etc/os-release
uname -a
nvidia-smi || true
ls -l /dev/dxg 2>/dev/null || true
```

`/dev/dxg`와 WSL 내부 GPU 확인이 없으면 CUDA/TensorRT 단계는 `NOT_CHECKED` 또는 `BLOCKED`로 남긴다.

타겟 PC에서 일반 사용자 권한으로 실행한다. `sudo`는 패키지 설치 등 필요한 명령에서만 사용한다.

### 3.3 프로젝트 경로

WSL2 Linux 파일시스템에 프로젝트를 둔다.

```bash
mkdir -p ~/src
# 권장: ~/src/Q250-V3-Opti
# /mnt/c 아래보다 Linux 파일시스템이 ROS 2/PX4/Gazebo 빌드에 유리하다.
```

### 3.4 WSL2 주의사항

- ROS 2, PX4, Gazebo, `colcon`은 WSL2 Ubuntu 안에 설치한다.
- Windows용 Python으로 ROS 2 패키지를 설치하지 않는다.
- Q250 저장소를 `/mnt/c/Users/...`에 두면 빌드·inotify 성능이 떨어질 수 있다.
- USB FC 연결은 WSL2에서 자동으로 보장되지 않는다. `usbipd-win` 전달 또는 네트워크 MAVLink를 별도로 구성한다.
- Jetson CUDA/TensorRT 검증은 WSL2 개발 PC 검증과 분리한다. Jetson에서 다시 실행해야 한다.
- Windows 11은 호스트이고 WSL2 Ubuntu는 Q250 시뮬레이션 실행 환경이다.
- WSL2에서 `BASELINE_PASS`가 나와도 Jetson 또는 실기동 PASS를 의미하지 않는다.
- Hermes Gateway는 관리자 권한으로 실행하지 않는다. 관리자 권한으로 실행된 기존 Gateway는 관리자 PowerShell에서 `hermes gateway stop`으로 중지한 뒤 일반 권한으로 다시 시작한다.

### 3.4.1 Windows PowerShell과 WSL2 명령 구분

**Windows PowerShell — WSL 설치·업데이트와 호스트 GPU 확인**

```powershell
wsl --status
wsl -l -v
wsl --update
nvidia-smi
```

**일반 권한 PowerShell — WSL2 Ubuntu 시작**

```powershell
wsl -d Ubuntu-22.04
```

**WSL2 Ubuntu — Q250 실행환경 확인**

```bash
cat /etc/os-release
uname -a
ls -l /dev/dxg 2>/dev/null || true
nvidia-smi || true
```

Windows PowerShell의 `nvidia-smi`가 성공해도 WSL2 내부 GPU 사용이 보장되는 것은 아니다. WSL2 내부의 `nvidia-smi`와 `/dev/dxg`를 별도로 확인한다.

### 3.4.2 Windows 11 + WSL2 단계별 판정

```text
Windows 11 호스트 확인
→ WSL2 Ubuntu 22.04 확인
→ WSL 내부 ROS 2/PX4/Gazebo 확인
→ Q250 SITL telemetry 확인
→ WSL GPU/CUDA 확인(가능한 경우)
→ Jetson Orin에서 CUDA/TensorRT 재검증
→ FC read-only heartbeat 확인
→ 승인된 하드웨어 시험
```

다음처럼 장치별 검증 범위를 분리한다.

| 장치 | 검증 범위 |
|---|---|
| Windows 11 | WSL 상태, Windows NVIDIA 드라이버, Docker Desktop |
| WSL2 Ubuntu | ROS 2 Humble, PX4 SITL, Gazebo, ros_gz_bridge, 센서 토픽 |
| Jetson Orin | JetPack, CUDA, TensorRT, DLA, INT8, 전력·열, onboard runtime |
| FC | read-only heartbeat, sysid/compid, armed 상태, telemetry |

실제 Q250 점검은 반드시 WSL2 Ubuntu 터미널에서 실행한다.

```bash
cd ~/src/Q250-V3-Opti
chmod +x scripts/mission_check.sh
Q250_ROOT="$PWD" ./scripts/mission_check.sh
```

결과는 다음 위치에 저장된다.

```text
evidence/mission-check/<timestamp>.txt
evidence/mission-check/<timestamp>.json
```

`BLOCKED`와 `WARN`을 해결한 뒤 같은 명령을 다시 실행한다. `BASELINE_PASS` 이후에도 PX4 SITL 증거, Jetson 실측, FC preflight가 남아 있으면 실기동 준비 완료로 판정하지 않는다.

## 3.5 WSL2 타겟 설치

```bash
sudo apt update
sudo apt install -y git curl build-essential cmake ninja-build ccache \
  python3-venv python3-pip python3-dev python3-yaml \
  libeigen3-dev libopencv-dev

# ROS 2 Humble은 공식 Ubuntu 22.04 설치 절차로 설치한다.
source /opt/ros/humble/setup.bash

sudo apt install -y python3-colcon-common-extensions python3-rosdep
sudo rosdep init 2>/dev/null || true
rosdep update

sudo apt install -y ros-humble-ros-gz-bridge ros-humble-ros-gz-sim
```

PX4와 Q250 저장소를 배치한다.

```bash
mkdir -p ~/src
cd ~/src
# Q250 저장소 주소는 실제 사용하는 원격 저장소로 확인한 뒤 입력한다.
git clone <Q250_REPOSITORY_URL> Q250-V3-Opti
cd Q250-V3-Opti

# PX4는 프로젝트가 요구하는 v1.15.x 태그/커밋을 사용한다.
cd ~/src
git clone --recursive <PX4_REPOSITORY_URL> PX4-Autopilot
cd PX4-Autopilot
git checkout <PX4_V1_15_TAG_OR_COMMIT>
git submodule update --init --recursive
```

`<...>` 값은 추측하지 말고 프로젝트의 고정 버전 문서와 실제 원격 저장소를 대조한다.

---

## 4. 환경 격리 및 의존성

ROS 2 시스템 환경과 Q250 Python 환경을 분리한다.

```bash
cd ~/src/Q250-V3-Opti
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip wheel
python -m pip install -r requirements.txt
python -m pip install 'pymavlink>=2.4.41' pyserial

# ROS 2 셸에서는 항상 먼저:
source /opt/ros/humble/setup.bash
source ~/src/Q250-V3-Opti/.venv/bin/activate
```

CUDA/TensorRT가 필요한 Jetson에서는 JetPack이 제공하는 CUDA/TensorRT와 호환되는 Python 패키지만 설치한다. `pip install torch` 등으로 JetPack 패키지를 덮어쓰지 않는다.

---

## 5. 첫 번째 점검: 읽기 전용 readiness

기존 점검 스크립트는 설치·FC 명령을 보내지 않는 inventory 용도다.

```bash
cd ~/src/Q250-V3-Opti
chmod +x scripts/preflight/check_speckit_readiness.sh
Q250_ROOT="$PWD" ./scripts/preflight/check_speckit_readiness.sh \
  | tee mission_check_readiness.txt
```

확인해야 하는 필수 항목:

```text
Hermes executable
Spec Kit CLI 또는 프로젝트가 승인한 SpecKit 경로
.specs 문서
.agora/team.json
.hermes/governance/config.json
ROS 2/colcon/rosdep
Gazebo CLI
PX4 source/submodules
Q250 ROS 2 workspace
데이터셋·모델·체크포인트
commands_sent_to_fc=0
hardware_status=NOT_CHECKED
```

판정 규칙:

- `PASS`: 실제 명령과 파일 존재가 확인됨
- `PARTIAL`: 일부 구성만 확인됨
- `BLOCKED`: 다음 단계 진행을 막는 필수 도구가 없음
- `NOT_CHECKED`: 아직 실행하지 않음
- `SIMULATION_READY`: SITL 통합 증거가 있을 때만 사용
- `HARDWARE_PREFLIGHT`: 실제 FC heartbeat만 확인된 상태
- `HARDWARE_PASS`: 승인된 시험에서 ACK와 telemetry 상태 확인까지 완료된 상태

---

## 6. SpecKit + 범용 AI 플랫폼 운영

Q250 프로젝트는 다음을 단일 작업 기준으로 사용한다.

```text
.specs/tasks.md       작업 분해와 DoD
.specs/spec.md        요구사항
.specs/plan.md        실행 계획
.speckit/             모델·라우팅 설정
.agora/               역할별 팀 설정
.hermes/              거버넌스·Phase·Telegram 연동
```

타겟 PC에서 먼저 구조만 확인한다.

```bash
cd ~/src/Q250-V3-Opti
find .specs .speckit .agora .hermes -maxdepth 3 -type f | sort
hermes --version
specify version 2>/dev/null || true
```

범용 AI 플랫폼은 다음 순서로 연결한다.

```bash
cd ~/src/universal-ai-platform
make verify
make status
```

단, `make verify`가 `Paperclip healthy`, Telegram 응답, 데몬 실행을 출력하더라도 Q250 SITL이 성공했다는 뜻은 아니다. 다음 증거를 별도로 확보해야 한다.

```text
플랫폼 health
→ Q250 프로젝트 구조
→ Q250 SpecKit task dispatch
→ Q250 build/test 결과
→ SITL telemetry
```

모델 라우팅은 최소 모델을 기본으로 하되, 코드·설계·안전·외부 시스템 변경은 승격 및 승인 게이트를 둔다.

---

## 7. Q250 ROS 2 workspace 빌드

```bash
cd ~/src/Q250-V3-Opti
source /opt/ros/humble/setup.bash
rosdep install --from-paths ros2_ws/src --ignore-src -r -y

cd ros2_ws
colcon build --symlink-install \
  --cmake-args -DCMAKE_BUILD_TYPE=Release
source install/setup.bash

ros2 pkg list | grep -E 'q250|fake_gps|obstacle_avoidance|swarm|offboard|llm'
```

실패하면 `SIMULATION_READY`로 승격하지 않는다. `rclpy` 누락, `px4_msgs` 버전 불일치, `ros_gz_bridge` 미설치, CMake dependency 오류를 각각 기록한다.

---

## 8. PX4 SITL/Gazebo 실행

### 8.1 기본 PX4 SITL

```bash
cd ~/src/PX4-Autopilot
make px4_sitl_default
```

### 8.2 Q250 모델

```bash
cd ~/src/PX4-Autopilot
export Q250_ROOT=~/src/Q250-V3-Opti
export GZ_SIM_RESOURCE_PATH="$Q250_ROOT/simulation/models:$GZ_SIM_RESOURCE_PATH"

# 프로젝트의 실제 PX4 target 이름을 먼저 확인한다.
make list_config_targets 2>/dev/null | grep -E 'q250|gz' || true

# 실제 target이 확인된 뒤에만 실행한다.
PX4_SIM_MODEL=q250_v3_opti_gz make px4_sitl gz_q250_v3_opti
```

별도 터미널:

```bash
source /opt/ros/humble/setup.bash
MicroXRCEAgent udp4 -p 8888
```

ROS 2 workspace 터미널:

```bash
cd ~/src/Q250-V3-Opti
source /opt/ros/humble/setup.bash
source ros2_ws/install/setup.bash
ros2 run ros_gz_bridge parameter_bridge \
  --ros-args -p config_file:="$PWD/config/ros_gz_bridge.yaml"
```

검증 터미널:

```bash
source /opt/ros/humble/setup.bash
source ~/src/Q250-V3-Opti/ros2_ws/install/setup.bash
ros2 node list
ros2 topic list | grep -E 'fmu|clock|q250|distance|optical'
ros2 topic echo /clock --once
ros2 topic echo /fmu/out/vehicle_status --once
ros2 topic echo /fmu/out/vehicle_local_position --once
ros2 topic echo /fmu/out/distance_sensor --once
```

SITL 판정 조건:

```text
PX4 프로세스 실행
+ Gazebo Q250 모델 로드
+ MicroXRCE-DDS client connected
+ /clock 수신
+ /fmu/out/vehicle_status 수신
+ local position 수신
+ 센서 토픽 수신
```

컴파일 성공만으로 SITL PASS를 선언하지 않는다.

---

## 9. 데이터셋·모델 검증

```bash
cd ~/src/Q250-V3-Opti
export Q250_DATA_ROOT=~/data/drone_datasets

find "$Q250_DATA_ROOT" -type f | wc -l
find "$Q250_DATA_ROOT" -type f -exec sha256sum {} + > dataset.sha256

for f in \
  checkpoints/binary/best_model.pth \
  checkpoints/multiclass/best_model.pth \
  models/denoising/deepfilter.onnx; do
  test -f "$f" && sha256sum "$f"
done

python -m pytest tests -q --disable-warnings
```

데이터셋은 다음을 각각 기록한다.

```text
원본 출처
다운로드 날짜
파일 수·총용량
SHA-256
센서 종류
샘플링 주기
train/validation/test 분할
누락·손상 파일
전처리 버전
```

원본 데이터셋이 없으면 학습 PASS가 아니라 `DATA_NOT_READY`로 기록한다.

---

## 10. CUDA/TensorRT 및 Jetson 운영

Jetson Orin에서만 다음 단계를 수행한다.

```bash
cd ~/src/Q250-V3-Opti

nvcc --version
tegrastats --interval 1000 --count 3
python3 -c 'import tensorrt as trt; print(trt.__version__)'

./build_cuda.sh Release
python3 src/cuda/trajectory_bindings.py
```

반드시 확인할 출력:

```text
Target CUDA architecture: 87
Build SUCCESS
Selected backend: cuda
```

INT8 엔진은 검증된 calibration 데이터로 생성한다.

```bash
python3 src/deployment/export_tensorrt.py \
  --model_path checkpoints/multiclass/best_model.pth \
  --int8 \
  --calib_data data/calibration \
  --output_dir tensorrt_models \
  --benchmark
```

기록할 항목:

```text
엔진 파일 SHA-256
TensorRT 버전
CUDA 버전
JetPack 버전
평균·최대 latency
FPS
GPU/DLA 사용 여부
온도·전력·thermal throttling
```

`gate_results.json`의 `dry_run_validated`는 실제 Jetson PASS가 아니다. 실제 장치에서 명령을 실행하고 결과 로그를 저장한 뒤에만 PASS로 변경한다.

---

## 11. FC read-only preflight

하드웨어 시험 전에는 포트와 장치를 읽기 전용으로 식별한다.

```bash
# Linux에서 후보 포트 확인
ls -l /dev/serial/by-id/ 2>/dev/null || true
ls -l /dev/ttyACM* /dev/ttyUSB* 2>/dev/null || true

# 명시적으로 식별된 포트에서 heartbeat-only 실행
python scripts/hardware_preflight.py \
  --port /dev/serial/by-id/<IDENTIFIED_FC> \
  --baud 57600 \
  --heartbeat-timeout 5
```

preflight 결과에 반드시 포함할 것:

```text
sysid
compid
autopilot
MAVLink version
armed bit
custom mode
port
baud
commandsSent=[]
```

heartbeat가 없거나 FC가 하나로 식별되지 않으면 중지한다. 포트 후보를 순회하며 ARM 또는 다른 상태 변경 명령을 보내지 않는다.

---

## 12. 운영 단계 판정표

| 단계 | 승격 조건 | 허용 작업 |
|---|---|---|
| CODE_READY | 코드·문서·정적검사 통과 | 코드 수정·단위 테스트 |
| SIM_READY | PX4/Gazebo/ROS topic/센서 telemetry 확인 | SITL mission·회피 테스트 |
| GPU_READY | CUDA/TensorRT/latency/thermal 증거 | Jetson inference |
| HARDWARE_PREFLIGHT | 명시 FC heartbeat 확인, commandsSent=[] | 링크·상태 관찰 |
| HARDWARE_TEST_READY | 운용자 승인·안전구역·props 제거/출력 억제 | 제한된 시험 준비 |
| HARDWARE_PASS | matching ACK + telemetry state confirmation | 승인된 시험 결과 기록 |

현재 프로젝트는 타겟 PC에서 `SIM_READY`까지 올리는 것이 첫 번째 목표다. 실제 FC가 확인되기 전에는 `HARDWARE_PREFLIGHT` 이상으로 올리지 않는다.

---

## 13. 매 실행 후 보존할 증거

```bash
mkdir -p evidence/$(date -u +%Y%m%dT%H%M%SZ)
EVIDENCE="evidence/$(ls -1dt evidence/* | head -1)"

uname -a > "$EVIDENCE/host.txt"
python3 --version > "$EVIDENCE/python.txt"
ros2 doctor --report > "$EVIDENCE/ros2-doctor.txt" 2>&1 || true
ros2 topic list > "$EVIDENCE/ros-topics.txt" 2>&1 || true
git rev-parse HEAD > "$EVIDENCE/git-commit.txt"
sha256sum checkpoints/*/* models/denoising/* 2>/dev/null > "$EVIDENCE/artifacts.sha256" || true
```

실행 결과에는 반드시 다음을 명시한다.

```text
status=PASS|PARTIAL|BLOCKED|NOT_CHECKED
commands_sent_to_fc=0 또는 실제 기록
hardware_status=NOT_CHECKED|HARDWARE_PREFLIGHT|HARDWARE_PASS
software_commit
dataset_manifest
failed_checks
next_action
```

---

## 14. 타겟 PC 운영 명령 요약

타겟 PC에서 미흡사항을 자동으로 확인하려면 다음 명령을 먼저 실행한다. 이 명령은 설치하지 않고, 파일·도구·ROS·PX4·CUDA·데이터·빌드 증거를 점검하며, 결과를 `evidence/mission-check/`에 텍스트와 JSON으로 저장한다.

```bash
cd ~/src/Q250-V3-Opti
chmod +x scripts/mission_check.sh
Q250_ROOT="$PWD" ./scripts/mission_check.sh
```

출력의 의미:

```text
PASS        준비됨
WARN        실행은 가능할 수 있으나 운영 전 보완 필요
BLOCKED     필수 항목 누락; 다음 단계 진행 금지
NOT_CHECKED 아직 검증하지 않음
READINESS=BLOCKED/PARTIAL/BASELINE_PASS 전체 판정
```

`BLOCKED`와 `WARN`을 해결한 뒤 같은 명령을 다시 실행한다. `BASELINE_PASS`도 실기동 PASS가 아니며, 이후 PX4 SITL telemetry와 FC read-only preflight를 별도로 통과해야 한다.

```bash
# 1. 프로젝트 진입
cd ~/src/Q250-V3-Opti

# 2. 환경 활성화
source /opt/ros/humble/setup.bash
source .venv/bin/activate

# 3. 상세 SpecKit/Hermes baseline
Q250_ROOT="$PWD" ./scripts/preflight/check_speckit_readiness.sh

# 4. 통합 mission check
Q250_ROOT="$PWD" ./scripts/mission_check.sh

# 5. ROS workspace 빌드
cd ros2_ws
colcon build --symlink-install
source install/setup.bash

# 6. 테스트
cd ..
python -m pytest tests -q --disable-warnings

# 7. CUDA는 Jetson에서만
./build_cuda.sh Release

# 8. 실기체 전에는 항상 read-only preflight
python scripts/hardware_preflight.py --port <IDENTIFIED_FC> --baud 57600

# 9. 실제 FC 명령은 별도 승인 절차 없이는 실행하지 않는다.
#
# 10. 증거 파일 위치
# evidence/mission-check/<timestamp>.txt
# evidence/mission-check/<timestamp>.json
#
# 기존 상세 점검 명령:
# Q250_ROOT="$PWD" ./scripts/preflight/check_speckit_readiness.sh

# 11. 운영 상태를 직접 승격하지 않는다. 증거 기반으로 판정한다.
# CODE_READY -> SIM_READY -> GPU_READY -> HARDWARE_PREFLIGHT -> HARDWARE_PASS

# 12. 상태 승격은 실제 증거 확인 후 운영자가 결정한다.
```

---

## 15. 현재 남은 작업

1. 타겟 PC Ubuntu/WSL2의 실제 inventory 실행
2. PX4 v1.15.x 고정 커밋 확인
3. `ros2_ws` 의존성 설치와 `colcon build`
4. Q250 Gazebo SITL 실행
5. `/fmu/out/*`, `/clock`, 센서 topic 증거 확보
6. 외부 데이터셋 복원 및 SHA-256 manifest 생성
7. Jetson Orin에서 CUDA/TensorRT 실측
8. 실제 FC read-only heartbeat 확인
9. 각 단계 결과를 이 문서와 `evidence/`에 기록

**실기동은 1~8번이 완료되고 운용자 승인과 안전 절차가 확인된 뒤에만 별도 결정한다.**
