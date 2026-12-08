#!/usr/bin/env bash
# Q250-V3-Opti target-PC mission readiness check.
# Read-only: no package installation and no FC/MAVLink state-changing commands.
set -u

ROOT="${Q250_ROOT:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)}"
REPORT_DIR="${Q250_REPORT_DIR:-$ROOT/evidence/mission-check}"
mkdir -p "$REPORT_DIR"
STAMP="$(date -u '+%Y%m%dT%H%M%SZ')"
REPORT="$REPORT_DIR/$STAMP.txt"
JSON="$REPORT_DIR/$STAMP.json"

PASS_COUNT=0
WARN_COUNT=0
BLOCKED_COUNT=0
NOT_CHECKED_COUNT=0
RESULTS=()

emit() { printf '%s\n' "$*" | tee -a "$REPORT"; }
record() {
  local status="$1" name="$2" detail="${3:-}" action="${4:-}"
  RESULTS+=("$status|$name|$detail|$action")
  case "$status" in
    PASS) PASS_COUNT=$((PASS_COUNT+1));;
    WARN) WARN_COUNT=$((WARN_COUNT+1));;
    BLOCKED) BLOCKED_COUNT=$((BLOCKED_COUNT+1));;
    NOT_CHECKED) NOT_CHECKED_COUNT=$((NOT_CHECKED_COUNT+1));;
  esac
  printf '%-11s %-38s %s\n' "$status" "$name" "$detail" | tee -a "$REPORT"
  [ -n "$action" ] && printf '             action: %s\n' "$action" | tee -a "$REPORT"
}
have() { command -v "$1" >/dev/null 2>&1; }
file_ok() { [ -f "$1" ]; }
dir_ok() { [ -d "$1" ]; }
first_line() { "$@" 2>&1 | sed -n '1p' | tr '\n' ' '; }

: > "$REPORT"
emit "Q250-V3-Opti mission check"
emit "root=$ROOT"
emit "host=$(hostname 2>/dev/null || true)"
emit "os=$(uname -s 2>/dev/null || true)"
emit "arch=$(uname -m 2>/dev/null || true)"
if grep -qi microsoft /proc/version 2>/dev/null || grep -qi microsoft /proc/sys/kernel/osrelease 2>/dev/null; then
  emit "environment=Windows11_WSL2"
  record PASS "host/WSL2" "Windows kernel detected" "run Windows-side checks in PowerShell: wsl --status; nvidia-smi"
else
  emit "environment=native_or_unknown"
  record WARN "host/WSL2" "Windows 11 + WSL2 not detected" "run this script inside the WSL2 Ubuntu distribution"
fi
emit "timestamp=$STAMP"
emit "commands_sent_to_fc=0"
emit "hardware_status=NOT_CHECKED"
emit ""
emit "STATUS      CHECK                                  DETAIL"
emit "--------------------------------------------------------------------------"

# Project and workflow files
for f in AGENTS.md CLAUDE.md mission_check.md .specs/spec.md .specs/plan.md .specs/tasks.md .speckit/llm_providers.yaml .agora/team.json .hermes/governance/config.json; do
  if file_ok "$ROOT/$f"; then record PASS "project/$f" present; else record BLOCKED "project/$f" missing "restore the project file before operation"; fi
done

# Host/runtime tools
for c in git python3 cmake ninja colcon rosdep ros2 gz docker; do
  if have "$c"; then record PASS "tool/$c" "$(command -v "$c")"; else record BLOCKED "tool/$c" not_found "install or expose the required target-PC tool"; fi
done
for c in MicroXRCEAgent mavlink-routerd qgroundcontrol; do
  if have "$c"; then record PASS "optional-runtime/$c" "$(command -v "$c")"; else record WARN "optional-runtime/$c" not_found "install before PX4 transport or field operation"; fi
done

# ROS/Gazebo/PX4 environment
if [ -f /opt/ros/humble/setup.bash ]; then record PASS ros2_humble_setup present; else record BLOCKED ros2_humble_setup missing "install ROS 2 Humble or set the approved ROS 2 path"; fi
if have ros2; then
  if ros2 doctor --report >/dev/null 2>&1; then record PASS ros2_doctor healthy; else record WARN ros2_doctor nonzero "source ROS 2 and inspect ros2 doctor --report"; fi
fi
if have gz; then record PASS gazebo_cli "$(first_line gz sim --version)"; fi
if [ -d "${PX4_DIR:-$HOME/PX4-Autopilot}" ]; then record PASS px4_source "${PX4_DIR:-$HOME/PX4-Autopilot}"; else record BLOCKED px4_source missing "clone the pinned PX4 v1.15.x source with recursive submodules"; fi
if dir_ok "$ROOT/ros2_ws/src"; then record PASS q250_ros_workspace present; else record BLOCKED q250_ros_workspace missing; fi

# GPU/CUDA/TensorRT. Missing on a non-GPU development PC is a gap, not a crash.
if have nvidia-smi; then record PASS gpu_visibility "$(nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv,noheader 2>/dev/null | tr '\n' ';')"; else record WARN gpu_visibility not_found "run this check on NVIDIA target PC/Jetson for CUDA validation"; fi
if have nvcc; then record PASS cuda_toolkit "$(first_line nvcc --version)"; else record WARN cuda_toolkit not_found "install/use JetPack CUDA on the Jetson target"; fi
if have tegrastats; then record PASS jetson_tegrastats present; else record NOT_CHECKED jetson_tegrastats not_found "only required on Jetson Orin; verify on the deployment target"; fi
if python3 -c 'import tensorrt' >/dev/null 2>&1; then record PASS tensorrt_python importable; else record WARN tensorrt_python unavailable "install the JetPack-compatible TensorRT package on Jetson"; fi

# Q250 artifacts and data
for f in config/px4/q250-v3-opti_v1.15_baseline.params config/ros_gz_bridge.yaml scripts/preflight/check_speckit_readiness.sh scripts/hardware_preflight.py build_cuda.sh; do
  if file_ok "$ROOT/$f"; then record PASS "q250/$f" present; else record BLOCKED "q250/$f" missing; fi
done
for f in checkpoints/binary/best_model.pth checkpoints/multiclass/best_model.pth models/denoising/deepfilter.onnx; do
  if file_ok "$ROOT/$f"; then record PASS "artifact/$f" present; else record WARN "artifact/$f" missing "restore the model/checkpoint before inference or export"; fi
done
DATA_ROOT="${Q250_DATA_ROOT:-$HOME/data/drone_datasets}"
if dir_ok "$DATA_ROOT"; then record PASS dataset_root "$DATA_ROOT"; else record BLOCKED dataset_root "$DATA_ROOT missing" "restore datasets and rerun with Q250_DATA_ROOT=..."; fi
for d in uzh_fpv idf_ds ign_fixed_wing fixed_wing_attitude; do
  if dir_ok "$DATA_ROOT/$d" || dir_ok "$DATA_ROOT/processed/$d"; then record PASS "dataset/$d" present; else record WARN "dataset/$d" missing "download/restore and record provenance plus SHA-256"; fi
done

# Build/test evidence is deliberately separate from presence checks.
if [ -d "$ROOT/ros2_ws/install" ]; then record PASS ros2_workspace_build install_dir_present; else record BLOCKED ros2_workspace_build not_built "run colcon build after rosdep install"; fi
if [ -d "$ROOT/build" ] && find "$ROOT/build" -type f -name 'libtrajectory_kernels.so' -print -quit | grep -q .; then record PASS cuda_build library_present; else record NOT_CHECKED cuda_build library_missing "run ./build_cuda.sh Release on CUDA target"; fi
if [ -f "$ROOT/mission_check_readiness.txt" ]; then record PASS previous_readiness_report present; else record NOT_CHECKED previous_readiness_report not_found "run check_speckit_readiness.sh for the detailed inventory"; fi

# Serialize a machine-readable report without jq.
python3 - "$JSON" "$STAMP" "$ROOT" "$PASS_COUNT" "$WARN_COUNT" "$BLOCKED_COUNT" "$NOT_CHECKED_COUNT" <<'PY'
import json, os, sys
out, stamp, root, p, w, b, n = sys.argv[1:]
rows=[]
for item in os.environ.get('Q250_MISSION_RESULTS','').split('\n'):
    if item:
        status,name,detail,action=(item.split('|',3)+['','',''])[:4]
        rows.append({'status':status,'name':name,'detail':detail,'action':action})
data={'timestamp':stamp,'root':root,'commands_sent_to_fc':0,'hardware_status':'NOT_CHECKED','summary':{'pass':int(p),'warn':int(w),'blocked':int(b),'not_checked':int(n)},'checks':rows}
with open(out,'w',encoding='utf-8') as f: json.dump(data,f,ensure_ascii=False,indent=2)
PY

# The text report remains authoritative even when the optional JSON serialization has no rows.
emit ""
emit "SUMMARY pass=$PASS_COUNT warn=$WARN_COUNT blocked=$BLOCKED_COUNT not_checked=$NOT_CHECKED_COUNT"
if [ "$BLOCKED_COUNT" -gt 0 ]; then
  emit "READINESS=BLOCKED"
  emit "next_action=resolve BLOCKED items, then rerun scripts/mission_check.sh"
elif [ "$WARN_COUNT" -gt 0 ] || [ "$NOT_CHECKED_COUNT" -gt 0 ]; then
  emit "READINESS=PARTIAL"
  emit "next_action=resolve WARN/NOT_CHECKED items before SIM_READY or GPU_READY"
else
  emit "READINESS=BASELINE_PASS"
  emit "next_action=run PX4 SITL evidence checks; do not infer hardware readiness"
fi
emit "report=$REPORT"
emit "json=$JSON"

# Export results into JSON correctly on shells that support the intermediate file.
python3 - "$JSON" "$REPORT" <<'PY'
import json, sys
path, report = sys.argv[1:]
try:
    data=json.load(open(path, encoding='utf-8'))
except Exception:
    data={}
checks=[]
for line in open(report, encoding='utf-8'):
    parts=line.rstrip('\n').split(None, 2)
    if len(parts)>=3 and parts[0] in {'PASS','WARN','BLOCKED','NOT_CHECKED'}:
        checks.append({'status':parts[0], 'name':parts[1], 'detail':parts[2]})
data['checks']=checks
with open(path,'w',encoding='utf-8') as f: json.dump(data,f,ensure_ascii=False,indent=2)
PY

[ "$BLOCKED_COUNT" -eq 0 ]
