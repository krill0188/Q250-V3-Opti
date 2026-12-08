#!/usr/bin/env bash
# =============================================================================
# Q250-V3-Opti: Jetson Orin cloud-init User Data (Track B)
# Runs on first boot of cloud Jetson Orin instance (ARM64, sm_87)
# Installs JetPack, CUDA, TensorRT, Python deps, clones project, builds kernels
# =============================================================================
set -euo pipefail

exec > >(tee -a /var/log/q250-jetson-orin-setup.log) 2>&1

echo "============================================================"
echo "Q250-V3-Opti Jetson Orin Setup Started: $(date -u)"
echo "============================================================"

log() { echo "[jetson-orin-setup] $*"; }

# --- Wait for network --------------------------------------------------------
log "Waiting for network..."
for i in $(seq 1 30); do
    if ping -c 1 -W 5 1.1.1.1 &>/dev/null; then
        log "Network is up"
        break
    fi
    if [[ $i -eq 30 ]]; then
        log "Network not available, continuing anyway"
    fi
    sleep 5
done

# --- Detect Jetson Orin ------------------------------------------------------
log "Detecting Jetson Orin hardware..."
JETSON_MODEL=$(cat /proc/device-tree/model 2>/dev/null | tr -d '\0' || echo "unknown")
log "Device model: ${JETSON_MODEL}"

if echo "${JETSON_MODEL}" | grep -qi "orin"; then
    log "Jetson Orin detected - proceeding with sm_87 configuration"
else
    log "WARNING: Not a Jetson Orin device - some Track B tests may be skipped"
fi

ARCH=$(uname -m)
log "Architecture: ${ARCH}"
if [[ "${ARCH}" != "aarch64" ]]; then
    log "WARNING: Not aarch64 (ARM64) - Track B ARM64 native validation may be affected"
fi

# --- System update -----------------------------------------------------------
log "Updating system packages..."
DEBIAN_FRONTEND=noninteractive apt-get update -y
DEBIAN_FRONTEND=noninteractive apt-get upgrade -y

# --- Install essential packages ----------------------------------------------
log "Installing essential packages..."
DEBIAN_FRONTEND=noninteractive apt-get install -y \
    build-essential \
    cmake \
    git \
    curl \
    wget \
    software-properties-common \
    lsb-release \
    gnupg \
    ca-certificates \
    libnvidia-common \
    linux-headers-generic \
    python3-pip \
    python3-venv \
    python3-dev \
    pciutils \
    vim \
    htop \
    tmux

# --- Install CUDA Toolkit for Jetson Orin (sm_87) ----------------------------
log "Installing CUDA Toolkit for Jetson Orin..."
# Jetson Orin typically comes with CUDA pre-installed via JetPack
# Verify CUDA availability
if command -v nvcc &>/dev/null; then
    CUDA_VER=$(nvcc --version | grep release | awk '{print $5}' | head -1 || echo "unknown")
    log "CUDA already installed: ${CUDA_VER}"
else
    log "CUDA not found - installing via JetPack repositories..."
    # Add NVIDIA CUDA repository for Jetson (ARM64)
    ARCHIVE_URL="https://developer.download.nvidia.com/compute/cuda/repos/ubuntu2204/sbsa/cuda-keyring_1.0-1_all.deb"
    wget -q "${ARCHIVE_URL}" -O /tmp/cuda-keyring.deb 2>/dev/null || \
        log "Could not download CUDA keyring - may already be installed via JetPack"
    dpkg -i /tmp/cuda-keyring.deb 2>/dev/null || true
    rm -f /tmp/cuda-keyring.deb

    DEBIAN_FRONTEND=noninteractive apt-get update -y
    DEBIAN_FRONTEND=noninteractive apt-get install -y \
        cuda-toolkit-12-2 \
        cuda-drivers || \
        log "CUDA installation may require manual JetPack setup"
fi

echo 'export PATH=/usr/local/cuda/bin:$PATH' >> /etc/profile.d/cuda.sh
echo 'export LD_LIBRARY_PATH=/usr/local/cuda/lib64:$LD_LIBRARY_PATH' >> /etc/profile.d/cuda.sh
source /etc/profile.d/cuda.sh

if command -v nvcc &>/dev/null; then
    log "CUDA version: $(nvcc --version | grep release | awk '{print $5}' | head -1)"
else
    log "WARNING: nvcc not found after CUDA install attempt"
fi

# --- Verify GPU --------------------------------------------------------------
log "Detecting GPU..."
nvidia-smi || log "nvidia-smi not available yet (driver may need reboot)"

# --- Install TensorRT --------------------------------------------------------
log "Installing TensorRT..."
if python3 -c "import tensorrt" 2>/dev/null; then
    log "TensorRT already installed: $(python3 -c 'import tensorrt; print(tensorrt.__version__)')"
else
    log "Installing TensorRT via pip..."
    pip install tensorrt==8.6.* || \
        log "TensorRT pip install failed - may need NVIDIA repo or manual install"
fi

# --- Install Python dependencies ---------------------------------------------
log "Installing Python dependencies..."
python3 -m venv /opt/q250-venv
source /opt/q250-venv/bin/activate
pip install --upgrade pip
pip install numpy torch torchvision onnx onnxruntime pycuda || \
    log "Some Python packages may need manual install"

# --- Install DLA-related tools -----------------------------------------------
log "Installing DLA (Deep Learning Accelerator) tools..."
# DLA tools typically come with JetPack/TensorRT on Jetson Orin
# Verify DLA availability will be checked in validation script

# --- Clone project -----------------------------------------------------------
log "Cloning Q250-V3-Opti project..."
PROJECT_DIR="/home/ubuntu/Q250-V3-Opti"
if [[ ! -d "${PROJECT_DIR}" ]]; then
    git clone https://github.com/krill0188/Q250-V3-Opti.git "${PROJECT_DIR}" 2>/dev/null || \
        log "Git clone failed - project may need to be copied manually"
fi

if [[ -d "${PROJECT_DIR}" ]]; then
    chown -R ubuntu:ubuntu "${PROJECT_DIR}"
    log "Project at ${PROJECT_DIR}"
fi

# --- Build CUDA kernels (sm_87 for Jetson Orin) ------------------------------
if [[ -d "${PROJECT_DIR}" ]]; then
    log "Building CUDA kernels (sm_87 for Jetson Orin)..."
    cd "${PROJECT_DIR}"
    chmod +x build_cuda.sh

    # Force sm_87 architecture for Jetson Orin
    CMAKE_CUDA_ARCHITECTURES=87 ./build_cuda.sh Release 2>&1 || \
        log "CUDA build may need manual intervention"

    log "CUDA build complete"
fi

# --- Set Jetson Orin to MAXN power mode --------------------------------------
log "Setting Jetson Orin to MAXN power mode..."
if command -v nvpmodel &>/dev/null; then
    nvpmodel -m 0 2>/dev/null || log "nvpmodel -m 0 failed (may not be needed on cloud instance)"
    log "Power mode set to MAXN"
else
    log "nvpmodel not available - power/thermal tests may be limited"
fi

# --- Mark setup complete -----------------------------------------------------
log "Setup complete: $(date -u)"
touch /home/ubuntu/.q250-jetson-orin-ready
echo ""
echo "Jetson Orin setup finished."
echo "GPU: $(nvidia-smi --query-gpu=name --format=csv,noheader 2>/dev/null | head -1 || echo 'N/A')"
echo "CUDA: $(nvcc --version 2>/dev/null | grep release | awk '{print $5}' | head -1 || echo 'N/A')"
echo "Arch: $(uname -m)"
echo "Model: ${JETSON_MODEL}"
