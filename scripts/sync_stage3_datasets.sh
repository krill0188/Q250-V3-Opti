#!/bin/bash
# =============================================================================
# Stage 3 Calibration Data - FALCON/FAN-GHETS24 타겟 동기화 스크립트
# Jetson Orin (sm_87) 타겟으로 데이터셋 전송 준비
# 사용법: ./sync_stage3_datasets.sh [대상디렉토리]
# =============================================================================

set -euo pipefail

RED='\033[0;31m'; GREEN='\033[0;32m'; YELLOW='\033[1;33m'; BLUE='\033[0;34m'; NC='\033[0m'
log_info()  { echo -e "${BLUE}[INFO]${NC} $*"; }
log_ok()    { echo -e "${GREEN}[OK]${NC} $*"; }
log_warn()  { echo -e "${YELLOW}[WARN]${NC} $*"; }
log_err()   { echo -e "${RED}[ERR]${NC} $*"; }

# 경로 설정
FALCON_SRC="${HOME}/data/additional_datasets/FALCON/falcon.csv"
FANGHETS_SRC="${HOME}/data/additional_datasets/FAN-GHETS24/finished_dataset"
DRONE_AUDIO_STAGE3="${HOME}/data/drone_datasets/processed/drone_audio_stage3"

DEST_BASE="${1:-${HOME}/q250_stage3_transfer}"
TIMESTAMP=$(date +%Y%m%d_%H%M%S)
PACKAGE_DIR="${DEST_BASE}/stage3_calibration_${TIMESTAMP}"

log_info "Stage 3 Calibration 데이터 동기화 패키징 시작"
log_info "대상: ${PACKAGE_DIR}"

mkdir -p "${PACKAGE_DIR}"

# ---------------------------------------------------------------------------
# 1. FALCON 데이터셋 (침입탐지, 표형)
# ---------------------------------------------------------------------------
log_info "1. FALCON 데이터셋 복사 중..."
if [ -f "${FALCON_SRC}" ]; then
    mkdir -p "${PACKAGE_DIR}/falcon"
    cp "${FALCON_SRC}" "${PACKAGE_DIR}/falcon/falcon.csv"
    FALCON_SIZE=$(du -h "${FALCON_SRC}" | cut -f1)
    log_ok "FALCON 완료: falcon.csv (${FALCON_SIZE})"
else
    log_err "FALCON 원본을 찾을 수 없음: ${FALCON_SRC}"
fi

# ---------------------------------------------------------------------------
# 2. FAN-GHETS24 데이터셋 (공격 분류, 시퀀스)
# ---------------------------------------------------------------------------
log_info "2. FAN-GHETS24 데이터셋 복사 중..."
if [ -d "${FANGHETS_SRC}" ]; then
    mkdir -p "${PACKAGE_DIR}/fanghets24"
    rsync -av --progress "${FANGHETS_SRC}/" "${PACKAGE_DIR}/fanghets24/"
    FANGHETS_SIZE=$(du -sh "${FANGHETS_SRC}" | cut -f1)
    SEQ_COUNT=$(find "${FANGHETS_SRC}" -name "*.parquet" | wc -l)
    log_ok "FAN-GHETS24 완료: ${SEQ_COUNT} parquet 파일 (${FANGHETS_SIZE})"
else
    log_err "FAN-GHETS24 원본을 찾을 수 없음: ${FANGHETS_SRC}"
fi

# ---------------------------------------------------------------------------
# 3. DroneAudioDataset Stage 3 전처리 결과 (멜-스펙트로그램 .npy)
# ---------------------------------------------------------------------------
log_info "3. DroneAudioDataset Stage 3 전처리 결과 복사 중..."
if [ -d "${DRONE_AUDIO_STAGE3}" ]; then
    mkdir -p "${PACKAGE_DIR}/drone_audio_stage3"
    rsync -av --progress "${DRONE_AUDIO_STAGE3}/" "${PACKAGE_DIR}/drone_audio_stage3/"
    NPY_COUNT=$(find "${DRONE_AUDIO_STAGE3}" -name "*.npy" | wc -l)
    DA_SIZE=$(du -sh "${DRONE_AUDIO_STAGE3}" | cut -f1)
    log_ok "DroneAudioDataset Stage 3 완료: ${NPY_COUNT}개 .npy 샘플 (${DA_SIZE})"
else
    log_err "Stage 3 전처리 결과를 찾을 수 없음: ${DRONE_AUDIO_STAGE3}"
fi

# ---------------------------------------------------------------------------
# 4. 동기화 매니페스트 생성
# ---------------------------------------------------------------------------
log_info "4. 동기화 매니페스트 생성 중..."
cat > "${PACKAGE_DIR}/SYNC_MANIFEST.txt" <<MANIFEST
=================================================================
Stage 3 Calibration Data Sync Manifest
Generated: $(date)
Target: Jetson Orin (sm_87, JetPack 6.x)
=================================================================

[FALCON - Intrusion Detection]
Source: ${HOME}/data/additional_datasets/FALCON/falcon.csv
Format: CSV (2,427 rows x 82 columns, 3 classes)
Target path on Jetson: ~/data/additional_datasets/FALCON/falcon.csv
Config: training_pipeline/config/falcon.yaml

[FAN-GHETS24 - Attack Classification]
Source: ${HOME}/data/additional_datasets/FAN-GHETS24/finished_dataset
Format: Parquet sequences (481 sequences, 4 classes: Benign/PD/Tdrp/Sele)
Target path on Jetson: ~/data/additional_datasets/FAN-GHETS24/finished_dataset
Config: training_pipeline/config/fanghets.yaml

[DroneAudioDataset Stage 3 - Mel-Spectrogram Calibration Data]
Source: ${HOME}/data/drone_datasets/processed/drone_audio_stage3/
Format: Individual .npy files, shape (1, 157, 40), dtype float32
Target path on Jetson: ~/data/drone_datasets/processed/drone_audio_stage3/
Binary: 11,704 samples (unknown vs yes_drone)
Multiclass: 11,704 samples (unknown vs bebop_1 vs membo_1)
Total: 23,408 calibration samples
Use case: TensorRT INT8 calibration (IInt8EntropyCalibrator2)

[Sync Instructions]
1. Transfer package to Jetson Orin (USB, scp, or rsync over SSH)
2. Extract: tar -xzf stage3_calibration_<timestamp>.tar.gz -C ~/
3. Verify checksums: sha256sum -c *.sha256
4. Run preprocessing verification on target:
   python3 -c "import numpy as np; d=np.load('<path>/sample.npy'); print(d.shape)"
   Expected: (1, 157, 40)
5. FALCON/FAN-GHETS24: Update config paths in training_pipeline/config/*.yaml
   to point to the new target locations

[Hardware Note]
Jetson Orin hardware not currently available. This package is prepared
for transfer when hardware is secured. See parent task t_216c51a6 for
hardware acquisition status.
MANIFEST

# ---------------------------------------------------------------------------
# 5. 압축 및 체크섬
# ---------------------------------------------------------------------------
log_info "5. 압축 생성 중..."
cd "${DEST_BASE}"
PACKAGE_NAME="stage3_calibration_${TIMESTAMP}.tar.gz"
tar -czf "${PACKAGE_NAME}" -C "${PACKAGE_DIR}" .
PACKAGE_SIZE=$(du -h "${PACKAGE_NAME}" | cut -f1)
log_ok "압축 완료: ${PACKAGE_NAME} (${PACKAGE_SIZE})"

log_info "6. 체크섬 생성 중..."
sha256sum "${PACKAGE_NAME}" > "${PACKAGE_NAME}.sha256"
log_ok "SHA256: $(cut -d' ' -f1 "${PACKAGE_NAME}.sha256")"

# ---------------------------------------------------------------------------
# 완료
# ---------------------------------------------------------------------------
echo ""
echo "=========================================="
echo -e "${GREEN}Stage 3 Calibration 데이터 패키징 완료!${NC}"
echo "=========================================="
echo "패키지: ${DEST_BASE}/${PACKAGE_NAME}"
echo "크기: ${PACKAGE_SIZE}"
echo "체크섬: ${PACKAGE_NAME}.sha256"
echo ""
echo "타겟 PC 전송 및 설치:"
echo "  1. 패키지를 Jetson Orin으로 전송 (scp/rsync/USB)"
echo "  2. 타겟에서 압축 해제: tar -xzf ${PACKAGE_NAME} -C ~/"
echo "  3. 체크섬 검증: sha256sum -c ${PACKAGE_NAME}.sha256"
echo "  4. FALCON/FAN-GHETS24 설정 경로 업데이트"
echo "  5. DroneAudioDataset .npy 샘플로 TensorRT INT8 캘리브레이션 실행"
echo ""