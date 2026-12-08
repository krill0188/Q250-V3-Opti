# Q250-V3-Opti — Windows 11 / WSL2 셋업 주의사항

> 작성: 2026-12-08 · 짝 문서: [`mission_check.md`](../mission_check.md)
>
> 이 문서는 `mission_check.md`를 **대체하지 않는다.** mission_check.md가 이미 다루는 WSL 설치·`/mnt/c`·GPU `/dev/dxg`·usbipd·Jetson 분리·BASELINE_PASS 의미는 그쪽을 따르고, 여기서는 **그대로 따라 하면 막히는 실무 함정과 사전 확정 항목**만 모은다.
>
> 안전 원칙은 mission_check.md와 동일하다. SITL/읽기 전용 식별까지만 다루며, FC 상태 변경 명령(ARM/TAKEOFF/LAND/RTL)은 운용자 승인 전에 보내지 않는다.

---

## 0. 시작 전에 반드시 확정할 3가지 (안 정하면 중간에 막힘)

| # | 확정 항목 | 왜 | 정본 후보 |
|---|---|---|---|
| A | **경로·모델명 규칙** | `mission_check.md`는 `~/src/Q250-V3-Opti`·`~/src/PX4-Autopilot`·`ros2_ws`·`gz_q250_v3_opti`. 하지만 `scripts/setup/00_wsl2_dev_pc.sh`의 `.bashrc`는 `~/PX4-Autopilot`·`~/ros2_px4_ws`·`PX4_SIM_MODEL=q250_v3_opti`. **둘이 충돌** → SITL이 경로/모델 못 찾음 | 한쪽으로 통일 후 시작 |
| B | **Python 정본 버전** | 레포에 `venv_py39`(3.9) 존재. Ubuntu 22.04 기본은 3.10. mission_check.md는 `python3 -m venv`(=3.10)로 안내 | voice DNN(DeepFilterNet/CT2) 의존이 3.9면 3.9로 통일 |
| C | **PX4 고정 태그** | mission_check.md §3.5는 `<PX4_V1_15_TAG_OR_COMMIT>` 플레이스홀더, setup 스크립트는 `--branch v1.15` | 정확한 태그/커밋 1개로 고정 (추측 금지) |

---

## 1. `scripts/setup/00_wsl2_dev_pc.sh` 알려진 문제

이 스크립트를 쓸 경우 **실행 전 수정** 필요.

| 위치 | 문제 | 조치 |
|---|---|---|
| 80번 줄 `code \  # VS Code...` | 백슬래시 줄 연속 뒤에 주석이 붙어 연속이 깨짐. `set -e`라 apt 실패 시 **스크립트 중단** | 그 줄의 `code`+주석 제거, VS Code는 수동 설치하거나 블록을 한 줄로 정리 |
| `apt install code` | `code` 패키지는 기본 apt 저장소에 없음(MS 저장소 필요) | Windows측 VS Code + `Remote - WSL` 확장 사용 권장 |
| `.bashrc` 경로 | 0-A의 경로 충돌을 그대로 주입 | 경로 규칙 확정 후 스크립트의 `PX4_DIR`/워크스페이스 경로도 맞춤 |

---

## 2. Git / 파일시스템 (WSL 고유)

| 주의 | 이유 / 조치 |
|---|---|
| **WSL ext4 안에서 clone** | `/mnt/c/...`에 두면 colcon·PX4 빌드가 수 배 느리고 `--symlink-install`·`chmod +x`가 깨짐. 반드시 `~/src/...` |
| **CRLF 차단** | Windows Git으로 받으면 `.sh`가 CRLF → 실행 시 `\r` 오류. WSL 안에서 clone + `git config --global core.autocrlf false`. 의심되면 `sed -i 's/\r$//' scripts/*.sh` |
| **exec 비트** | 스크립트에 `chmod +x` 후에도 `/mnt/c`(drvfs)에선 유지 안 됨. ext4면 정상 |
| **`.env.local`은 안 따라옴** | 600 권한·gitignore 대상이라 clone에 포함되지 않음. 새 PC에서 **비밀값 수동 재생성**. 키는 문서/채팅/커밋에 남기지 말 것 |

---

## 3. WSL2 리소스 / GUI

| 항목 | 주의 |
|---|---|
| **메모리 OOM** | PX4+Gazebo+`colcon -j` 동시 실행 시 기본 WSL(RAM 50%)에서 OOM. `C:\Users\<user>\.wslconfig`:<br>`[wsl2]`<br>`memory=16GB`<br>`swap=8GB`<br>`processors=8`<br>저장 후 PowerShell `wsl --shutdown` → 재기동 |
| **systemd 적용** | `/etc/wsl.conf`에 `systemd=true` 넣은 뒤 **`wsl --shutdown` 후 재기동**해야 `systemctl`·`journalctl`(ddslog/mavlog 별칭) 동작 |
| **Gazebo GUI** | Win11 WSLg로 창은 뜨지만 Harmonic 렌더가 GL 때문에 죽을 수 있음. 안 뜨면 `export LIBGL_ALWAYS_SOFTWARE=1`(느림) 또는 headless `gz sim -s` + 토픽 검증으로 대체 |
| **Ubuntu 버전** | `wsl --install`만 하면 최신(24.04)이 깔릴 수 있음 → **ROS 2 Humble은 22.04 전용**. 반드시 `-d Ubuntu-22.04` |

---

## 4. PX4 SITL — stock PX4엔 Q250 모델이 없다

- `mission_check.md` §8.2의 `PX4_SIM_MODEL=q250_v3_opti_gz make px4_sitl gz_q250_v3_opti`는 **Q250 기체/모델이 PX4 ROMFS(airframes)와 Gazebo 리소스에 등록돼 있어야** 동작한다.
- stock PX4 v1.15에는 없다. 프로젝트의 PX4 패치/airframe 등록 또는 `simulation/models` + `GZ_SIM_RESOURCE_PATH` 연결이 선행돼야 한다.
- 그래서 §8.2는 반드시 먼저 `make list_config_targets | grep -E 'q250|gz'`로 **실제 target 존재를 확인한 뒤에만** 실행. 없으면 모델 등록부터.

---

## 5. CUDA / TensorRT — WSL ≠ Jetson (가장 많이 착각)

| 사실 | 의미 |
|---|---|
| mission_check.md §10 PASS 조건이 **`Target CUDA architecture: 87`(sm_87 = Jetson Orin, ARM64)** | WSL2는 x86_64 + 데스크톱 GPU(sm_86/89 등). **아키텍처가 다름** |
| TensorRT 엔진은 아키텍처·TRT 버전 간 **이식 불가** | WSL에서 만든 `.engine`/INT8을 **Jetson으로 복사 금지**. sm_87 엔진은 **Jetson 본체에서** 생성 |
| 결론 | WSL2에서 CUDA/TensorRT 단계는 **BLOCKED 유지**가 정상. WSL은 ROS2/PX4/Gazebo SITL·코드 검토용. `GPU_READY` 판정은 Jetson에서만 |

---

## 6. `scripts/hardware_preflight.py` 전용 주의사항

**코드 재검증 결론: 진짜 읽기 전용이다.** `wait_heartbeat()`로 수신만 하고, `heartbeat_send`·ARM·파라미터·미션 등 어떤 송신 호출도 없다(`commandsSent=[]` 보장). 아래는 **실행 환경 함정**.

| 항목 | 주의 / 조치 |
|---|---|
| **의존성 선설치** | `pymavlink` 없으면 즉시 exit 2. venv에서 `pip install 'pymavlink>=2.4.41' pyserial` 먼저 |
| **WSL USB 전달** | WSL2는 USB 시리얼을 기본으로 못 봄. Windows PowerShell(관리자): `usbipd list` → `usbipd bind --busid <B> --autoattach` → `usbipd attach --wsl --busid <B>` |
| **`/dev/serial/by-id/` 비어 있음** | usbipd attach 후에도 WSL에선 by-id 심링크가 **대개 안 생김**. 문서 예시의 `--port /dev/serial/by-id/<...>` 대신 `ls /dev/ttyACM* /dev/ttyUSB*`로 실제 노드 확인 후 `--port /dev/ttyACM0` 사용 |
| **권한(Permission denied)** | `/dev/ttyACM0` 열 때 권한 오류 → `sudo usermod -aG dialout $USER` 후 **로그아웃/재로그인**(또는 `wsl --shutdown`) |
| **포트 선점** | 시리얼은 한 프로세스만 점유. QGroundControl·MAVLink Router·다른 터미널이 포트를 잡고 있으면 실패(`autoreconnect=False`라 재시도 안 함). 먼저 다 종료 |
| **baud** | USB CDC(ttyACM)는 baud 무시되지만, SiK 텔레메트리(ttyUSB)는 `--baud 57600` 일치 필요. 기본 57600 |
| **타임아웃** | 기본 `--heartbeat-timeout 5`는 FC 부팅/라디오 링크엔 짧을 수 있음. 안 잡히면 `--heartbeat-timeout 10` |
| **종료 코드** | `0`=CONNECTED, `1`=NO_HEARTBEAT, `2`=의존성/장치 오류. CI·게이트에서 이 코드로 분기 |

### 하드웨어 없이 스크립트 로직만 WSL에서 검증 (안전)

FC 없이도 **SITL MAVLink UDP**를 대상으로 돌리면 송신 0건 그대로 heartbeat 수신 경로를 확인할 수 있다. (PX4 SITL 가동 중일 때)

```bash
python scripts/hardware_preflight.py --port udp:127.0.0.1:14550 --heartbeat-timeout 10
```

실제 FC 포트가 하나로 식별되지 않으면 **포트 후보를 순회하지 말고 중지**한다(문서 §11 원칙).

---

## 7. Python 의존성 설치 시 (WSL x86)

| 주의 | 내용 |
|---|---|
| `requirements.txt`의 `torch>=2.0` | WSL x86에선 CUDA 휠(수 GB) 당겨옴. GPU 안 쓸 거면 CPU 휠로 설치 고려 |
| `opencv-python` | `libGL.so` 필요 → `sudo apt install -y libgl1` 없으면 import 에러 |
| `mavsdk` | 설치 시 백엔드 바이너리 내려받음. 네트워크/프록시 환경 확인 |
| venv ↔ ROS | `source /opt/ros/humble/setup.bash` → `source .venv/bin/activate` **순서 유지**. 반대로 하면 ROS의 시스템 python이 앞섬 |

---

## 8. 권장 진행 순서 (요약)

```
PowerShell(관리자): wsl --install -d Ubuntu-22.04 ; wsl --set-default-version 2
→ .wslconfig 메모리 설정 + wsl --shutdown
→ WSL 안에서 git clone (ext4, autocrlf=false)
→ 0-A/0-B/0-C 확정 (경로·Python·PX4 태그)
→ 00_wsl2_dev_pc.sh §1 버그 수정 후 실행 → wsl --shutdown → 재기동
→ ./scripts/mission_check.sh (BLOCKED/WARN 해소하며 반복)
→ Q250 PX4 모델 등록 확인 → SITL → /fmu/out/*·/clock·센서 토픽 = SIM_READY
→ (Jetson 별도) CUDA/TensorRT = GPU_READY
→ FC usbipd attach → hardware_preflight.py (읽기 전용) = HARDWARE_PREFLIGHT
→ 운용자 승인·안전절차 후에만 그 이상
```

**WSL2의 `BASELINE_PASS`/`SIM_READY`는 Jetson·실기동 PASS가 아니다.** 상태 승격은 항상 증거 기반으로 운용자가 결정한다.
