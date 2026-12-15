# Q250-V3-Opti CloudJetson CI/CD Architecture

## System Architecture Diagram

```mermaid
graph TB
    subgraph External["External Systems"]
        GH[GitHub Actions<br/>cloudjetson-provision.yml]
        CJAPI[CloudJetson API<br/>api.cloudjetson.com/v1]
        CJD[CloudJetson Dashboard<br/>app.cloudj.net]
    end

    subgraph CI["CI/CD Control Plane (GitHub)"]
        subgraph ProvisionJob["Provision Job<br/>ubuntu-latest"]
            SK[SSH Key Gen<br/>ed25519]
            UK[Upload SSH Key<br/>/ssh-keys]
            PI[Provision Instance<br/>/instances]
            HW[Hardware Verify<br/>ARM64/sm_87/DLA]
        end
        subgraph ValidateJob["Validate Job<br/>ubuntu-latest"]
            SS[SSH Setup<br/>ssh_jetson_setup.sh]
            DEP[Stage 1: Deploy<br/>rsync source+data]
            BLD[Stage 2: Build<br/>CUDA sm_87 Release]
            CAL[Stage 3: Calibrate<br/>TensorRT INT8]
            DLA[Stage 4: DLA Test<br/>Execution modes]
            PWR[Stage 5: Power/Thermal<br/>tegrastats MAXN]
            BEN[Stage 6: Benchmarks<br/>CUDA + TensorRT]
            PKG[Stage 7: Package<br/>Deploy tar.gz + SHA256]
        end
    end

    subgraph CloudJetson["CloudJetson AGX Orin 64GB<br/>(sm_87, 2 DLA cores)"]
        OS[Ubuntu 22.04 ARM64<br/>JetPack 6.x]
        CUDA[CUDA 12.x Toolkit]
        TRT[TensorRT 10.x]
        VEN[Python venv<br/>/opt/q250-venv]
        PROJ[Q250-V3-Opti Project<br/>/home/ubuntu/Q250-V3-Opti]
    end

    GH -->|workflow_dispatch| ProvisionJob
    ProvisionJob -->|1. Generate| SK
    SK -->|2. Upload| UK
    UK -->|3. Create| PI
    PI -->|4. Wait active| HW
    HW -->|5. Save artifact| ValidateJob
    ValidateJob -->|6. SSH connect| SS
    SS -->|7. Deploy| DEP
    DEP -->|8. Build| BLD
    BLD -->|9. Calibrate| CAL
    CAL -->|10. DLA test| DLA
    DLA -->|11. Power/thermal| PWR
    PWR -->|12. Benchmark| BEN
    BEN -->|13. Package| PKG
    PKG -->|14. Download artifact| GH

    PI -->|API call| CJAPI
    UK -->|API call| CJAPI
    HW -->|SSH verify| CloudJetson
    SS -->|SSH tunnel| CloudJetson

    classDef external fill:#e1f5fe,stroke:#01579b,stroke-width:2px
    classDef ci fill:#fff3e0,stroke:#e65100,stroke-width:2px
    classDef cloud fill:#f3e5f5,stroke:#4a148c,stroke-width:2px
    classDef os fill:#e8f5e9,stroke:#1b5e20,stroke-width:2px

    class GH,CJAPI,CJD external
    class ProvisionJob,ValidateJob,SK,UK,PI,HW,SS,DEP,BLD,CAL,DLA,PWR,BEN,PKG ci
    class CloudJetson cloud
    class OS,CUDA,TRT,VEN,PROJ os
```

## CI/CD Deployment Sequence Diagram

```mermaid
sequenceDiagram
    participant User as User/Trigger
    participant GH as GitHub Actions
    participant CJAPI as CloudJetson API
    participant CJI as CloudJetson Instance
    participant SSH as SSH Channel
    participant Jetson as Jetson Orin (sm_87)

    User->>GH: workflow_dispatch<br/>action: provision-and-validate
    GH->>GH: Verify CLOUDJETSON_API_KEY secret
    GH->>CJAPI: POST /ssh-keys (upload ed25519 pubkey)
    CJAPI-->>GH: key_id
    GH->>CJAPI: POST /instances<br/>{name, type: jetson-agx-orin-64gb,<br/> ssh_key_id, user_data, disk: 200GB}
    CJAPI-->>GH: instance_id
    loop Poll until active
        GH->>CJAPI: GET /instances/{id}
        CJAPI-->>GH: status=provisioning
    end
    CJAPI-->>GH: status=active, public_ip
    GH->>CJI: SSH: ubuntu@public_ip (cloud-init)
    CJI-->>GH: SSH ready (3-5 min)
    GH->>CJI: Verify: uname -m (aarch64)<br/>nvidia-smi (sm_87)<br/>tensorrt DLA cores
    CJI-->>GH: Hardware verified ✓
    GH->>GH: Save instance_info artifact
    GH->>SSH: ssh_jetson_setup.sh --stage all
    SSH->>Jetson: Stage 1: Deploy (rsync)
    Jetson-->>SSH: Source code deployed
    SSH->>Jetson: Stage 2: Build (CUDA sm_87)
    Jetson-->>SSH: libtrajectory_kernels.so ✓
    SSH->>Jetson: Stage 3: Calibrate (INT8 entropy+percentile)
    Jetson-->>SSH: .engine + .calib files ✓
    SSH->>Jetson: Stage 4: DLA Test
    Jetson-->>SSH: DLA cores=2, execution ✓
    SSH->>Jetson: Stage 5: Power/Thermal (MAXN, tegrastats)
    Jetson-->>SSH: 0 throttle, ≤85°C ✓
    SSH->>Jetson: Stage 6: Benchmarks (CUDA+TensorRT)
    Jetson-->>SSH: Performance metrics ✓
    SSH->>Jetson: Stage 7: Package (tar.gz + SHA256)
    Jetson-->>SSH: q250-v3-opti-gpu-*.tar.gz ✓
    SSH->>GH: scp download package
    GH-->>User: Validation complete<br/>Artifacts: package, checksum, logs
```

## CI/CD Deployment Topology

```mermaid
graph LR
    subgraph UserLaptop["User Laptop (macOS)"]
        UL[Hermes Agent<br/>Architect profile]
        SSHK[SSH Key<br/>~/.ssh/q250_jetson_orin_cloudjetson_key]
    end

    subgraph GitHubCloud["GitHub Cloud"]
        GHA[GitHub Actions Runner<br/>ubuntu-latest]
        WF1[cloudjetson-provision.yml]
        WF2[jetson-validation.yml]
        ART[Artifacts<br/>30-day retention]
    end

    subgraph CloudJetsonCloud["CloudJetson Cloud (us-west-2)"]
        CJI[AGX Orin 64GB Instance<br/>Public IP: dynamic]
        CJNet[VPC Network]
    end

    subgraph JetsonOrin["Jetson Orin (sm_87) On-Instance"]
        OS[Ubuntu 22.04 ARM64]
        JP[JetPack 6.x]
        CUDA[CUDA 12.x]
        TRT[TensorRT 10.x]
        VENV[venv /opt/q250-venv]
        PROJ[Q250-V3-Opti Project]
        BUILD[build/ libtrajectory_kernels.so]
        TRTM[ tensorrt_models/ *.engine *.calib]
        PROF[ profiling/ tegrastats logs]
        PKG[ deploy_package/ q250-v3-opti-gpu-*.tar.gz]
    end

    UL -->|SSH key| SSHK
    SSHK -->|upload via API| GHA
    GHA -->|API calls| CJI
    CJI -->|cloud-init| OS
    OS -->|pre-installed| JP
    JP -->|includes| CUDA
    CUDA -->|includes| TRT
    GHA -->|SSH tunnel| JetsonOrin
    JetsonOrin -->|rsync| PROJ
    PROJ -->|build| BUILD
    PROJ -->|calibrate| TRTM
    PROJ -->|profile| PROF
    PROJ -->|package| PKG
    PKG -->|scp download| GHA
    GHA -->|upload| ART

    style UserLaptop fill:#f9f9f9,stroke:#333
    style GitHubCloud fill:#fffdef,stroke:#2089FF,stroke-width:2px
    style CloudJetsonCloud fill:#e3f2fd,stroke:#1565C0,stroke-width:2px
    style JetsonOrin fill:#e8f5e9,stroke:#2E7D32,stroke-width:2px
```

## Technology Stack Versions

| Layer | Component | Version | Source |
|-------|-----------|---------|--------|
| Cloud | CloudJetson API | v1 | api.cloudjetson.com/v1 |
| Instance | Jetson AGX Orin 64GB | sm_87, 2 DLA cores | CloudJetson catalog |
| OS | Ubuntu 22.04 ARM64 | LTS | JetPack 6.x base |
| GPU Stack | JetPack | 6.x | Pre-installed on image |
| GPU Stack | CUDA Toolkit | 12.x | JetPack 6.x |
| GPU Stack | TensorRT | 10.x | JetPack 6.x |
| Python | CPython | 3.11+ | venv /opt/q250-venv |
| Build | CMake | 3.x | apt package |
| Build | CUDA Arch | sm_87 | CMAKE_CUDA_ARCHITECTURES=87 |
| SSH | Key type | ed25519 | ssh-keygen |
| CI | GitHub Actions | ubuntu-latest | .github/workflows/ |
| Pipeline Stages | 7 stages | deploy→build→calibrate→dla→power_thermal→benchmark→package | ssh_jetson_setup.sh |

## CI/CD Configuration

### Required GitHub Secrets
| Secret | Description | Source |
|--------|-------------|--------|
| `CLOUDJETSON_API_KEY` | CloudJetson API key (gpu:create, gpu:read, gpu:destroy) | https://cloudjetson.com/settings/api-keys |

### Workflow Triggers
- `cloudjetson-provision.yml`: `workflow_dispatch` with inputs (action, instance_type, region, disk_size, validation_stage, dry_run)
- `jetson-validation.yml`: `workflow_dispatch`, `schedule` (weekly Mon 02:00 UTC), `push` tags (v*)

### Pipeline Stages (ssh_jetson_setup.sh)
1. **deploy** — rsync source code, checkpoints, calibration data
2. **build** — `CMAKE_CUDA_ARCHITECTURES=87 ./build_cuda.sh Release`
3. **calibrate** — TensorRT INT8 entropy + percentile 99.9%
4. **dla** — DLA core detection + mode validation
5. **power_thermal** — MAXN mode + tegrastats (≤85°C, 0 throttle)
6. **benchmark** — CUDA kernel + TensorRT inference benchmarks
7. **package** — Deploy package with SHA256 manifest

### Artifacts
- `.cloudjetson_instance_info` — Instance ID, IP, key path, region, type
- `q250-v3-opti-gpu-*.tar.gz` — Deploy package (artifacts, engines, calibs)
- `q250-v3-opti-gpu-*.tar.gz.sha256` — Checksum file
- `tegrastats_*.log` — Power/thermal profiling data
- `reports/dla_mode_validation.json` — DLA execution report