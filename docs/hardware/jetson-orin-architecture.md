# Jetson Orin (sm_87) Phase 2 타겟별 검증 아키텍처

이 문서는 물리적 Jetson Orin 하드웨어 조달 및 Phase 2 타겟별 DoD 검증을 위한 시스템, 시퀀스, 배포 다이어그램을 Mermaid 형식으로 제공합니다.

---

## 1. 시스템 아키텍처 다이어그램

```mermaid
graph TB
    subgraph Cloud["클라우드 (Phase 1 - AWS g5.xlarge, sm_86)"]
        GH[GitHub Actions]
        GH -->|self-hosted runner| G5[AWS g5.xlarge<br/>A10G, sm_86<br/>CUDA 12.2 + TensorRT]
        G5 -->|5 CI 품질 게이트| G5_OK[Track A DoD 80% 완료]
    end

    subgraph OnPrem["현장/온프레미스 (Phase 2 - Jetson Orin, sm_87)"]
        JET[Jetson Orin<br/>sm_87, Ampere<br/>JetPack 6.x]
        JET -->|DLA 코어 2개| DLA[DLA 실행/레이어 할당]
        JET -->|INT8 캘리브레이션| CAL[TensorRT INT8 .calib 캐시]
        JET -->|전력/열| PWR[tegrastats 프로파일링<br/>MAXN 모드]
        JET -->|ARM64 배포| ARM[ARM64 네이티브 바이너리]
    end

    subgraph Dev["개발 PC (WSL2 / macOS)"]
        DEV[코드 작성, 단위 테스트, SITL]
        DEV -->|Git push| GH
        DEV -->|SSH + rsync| JET
    end

    Dev -->|결과 검증| GH
    Dev -->|배포 패키지 수신| JET

    DLA -->|DLA 벤치마크 결과| JET_OK[Track B DoD 20% 완료]
    CAL -->|엔진 생성 검증| JET_OK
    PWR -->|전력/열 로그| JET_OK
    ARM -->|SHA256 체크섬| JET_OK

    G5_OK -->|Phase 1 완료| PHASE2[Phase 2 게이트 개방]
    PHASE2 -->|물리적 하드웨어 필요| JET

    style Cloud fill:#e1f5fe,stroke:#01579b,stroke-width:2px
    style OnPrem fill:#fff3e0,stroke:#e65100,stroke-width:2px
    style Dev fill:#f3e5f5,stroke:#4a148c,stroke-width:2px
    style JET_OK fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px
```

---

## 2. Jetson Orin 검증 파이프라인 시퀀스 다이어그램

```mermaid
sequenceDiagram
    participant Dev as 개발 PC
    participant SSH as SSH 연결<br/>(id_ed25519_q250)
    participant Jet as Jetson Orin<br/>(sm_87, JetPack 6.x)
    participant NVPM as nvpmodel<br/>(MAXN 모드)
    participant TRT as TensorRT<br/>(INT8 + DLA)
    participant TGT as tegrastats<br/>(전력/열 모니터링)

    Dev->>SSH: 1. 연결 테스트<br/>ssh -i id_ed25519_q250 jetson@host
    SSH->>Jet: SSH 인증 성공
    Jet-->>SSH: 연결 OK

    Dev->>Jet: 2. 소스 코드 배포<br/>rsync (build, venv, .git 제외)
    Jet-->>Dev: 배포 완료

    Dev->>Jet: 3. CUDA 커널 빌드<br/>./build_cuda.sh Release (sm_87)
    Jet->>Jet: nvcc 컴파일 (Ampere 아키텍처)
    Jet-->>Dev: libtrajectory_kernels.so 생성

    Dev->>Jet: 4. CUDA 백엔드 확인<br/>trajectory_bindings.py
    Jet-->>Dev: backend: cuda

    Dev->>NVPM: 5. 전원 모드 설정<br/>nvpmodel -m 0 (MAXN)
    NVPM-->>Dev: MAXN 모드 활성화

    Dev->>TRT: 6. INT8 캘리브레이션<br/>Entropy + Percentile 99.9%
    TRT->>TRT: .calib 캐시 생성
    TRT->>TRT: .engine 파일 생성
    TRT-->>Dev: 엔진 파일 2개 출력

    Dev->>TRT: 7. DLA 실행 테스트<br/>DLA 코어 2개 사용
    TRT->>TRT: INT8 레이어 DLA 할당
    TRT-->>Dev: DLA 벤치마크 결과

    Dev->>TGT: 8. 전력/열 프로파일링 시작<br/>tegrastats --interval 1000
    TGT->>TGT: 전압, 전력, 온도 로깅
    Dev->>Jet: 9. 성능 벤치마크 실행<br/>CUDA 커널 + TensorRT 추론
    TGT-->>Dev: 전력/열 로그 수집 완료
    Dev->>TGT: 10. tegrastats 중지

    Dev->>Jet: 11. 배포 패키지 생성<br/>tar.gz + SHA256 체크섬
    Jet-->>Dev: q250-v3-opti-gpu-YYYYMMDD.tar.gz
    Dev-->>Dev: 패키지 다운로드 및 검증

    note over Dev,Jet: Phase 2 타겟별 DoD 검증 완료<br/>DLA + INT8 + 전력/열 + ARM64 배포
```

---

## 3. 배포 토폴로지 다이어그램

```mermaid
graph TD
    subgraph GitHub["GitHub Cloud"]
        GH[GitHub Actions 워크플로우]
        GH_SECRETS[GitHub Secrets<br/>JETSON_HOST, JETSON_KEY_BASE64<br/>JETSON_USER, JETSON_PORT]
    end

    subgraph AWS["AWS Cloud (Phase 1)"]
        G5[g5.xlarge 인스턴스<br/>A10G, sm_86<br/>자기 호스팅 CI 러너]
    end

    subgraph LocalNet["로컬 네트워크 (Phase 2)"]
        JETSON[Jetson Orin<br/>sm_87, JetPack 6.x<br/>IP: 192.168.x.x]
        JET_SSH[SSH 서버<br/>포트 22, 키 기반 인증]
        JET_NET[netplan 정적 IP]
        JET_PWR[nvpmodel MAXN]
    end

    subgraph DevBox["개발 PC"]
        DEV[개발자 워크스테이션<br/>macOS / WSL2]
        SSH_KEY[~/.ssh/id_ed25519_q250]
    end

    GH -->|쿠다 빌드 job| G5
    GH -->|Jetson 검증 트리거| JETSON
    GH_SECRETS -.->|인증 정보 주입| JETSON

    DEV -->|SSH + rsync| JET_SSH
    DEV -->|Git push| GH
    JET_SSH -->|netplan| JET_NET
    JET_NET -->|전원 제어| JET_PWR
    JET_SSH -->|파이프라인 실행| JETSON

    style GitHub fill:#f9f,stroke:#333,stroke-width:2px
    style AWS fill:#e1f5fe,stroke:#01579b,stroke-width:2px
    style LocalNet fill:#fff3e0,stroke:#e65100,stroke-width:2px
    style DevBox fill:#f3e5f5,stroke:#4a148c,stroke-width:2px
```

---

## 4. Phase 1 / Phase 2 게이트 기준

```mermaid
graph LR
    subgraph Phase1["Phase 1: AWS g5.xlarge (sm_86)"]
        P1_G1[Gate 1: CUDA 멀티아키텍처 빌드]
        P1_G2[Gate 2: Python CUDA 백엔드 로드]
        P1_G3[Gate 3: pytest 비-CUDA 테스트]
        P1_G4[Gate 4: TensorRT INT8 GPU 캘리브레이션]
        P1_G5[Gate 5: 아티팩트 캐시 라운드트립]
    end

    subgraph Phase2["Phase 2: Jetson Orin (sm_87)"]
        P2_G1[Gate 1: DLA 실행/레이어 할당 벤치마크]
        P2_G2[Gate 2: 네이티브 INT8 .calib 캐시 생성]
        P2_G3[Gate 3: TensorRT 엔진 생성 (ARM64)]
        P2_G4[Gate 4: 전력/열 프로파일링 (tegrastats, MAXN)]
        P2_G5[Gate 5: ARM64 네이티브 배포 바이너리 검증]
        P2_G6[Gate 6: 시스템 전체 검증 (jetson_verify.sh)]
    end

    P1_G1 --> P1_G2 --> P1_G3 --> P1_G4 --> P1_G5
    P1_G5 -->|Phase 1 완료| P2_G1
    P2_G1 --> P2_G2 --> P2_G3 --> P2_G4 --> P2_G5 --> P2_G6

    style Phase1 fill:#e1f5fe,stroke:#01579b,stroke-width:2px
    style Phase2 fill:#fff3e0,stroke:#e65100,stroke-width:2px
```

---

## 5. 하드웨어 조달 체크리스트

| 항목 | 상태 | 비고 |
|------|------|------|
| Jetson Orin 하드웨어 구매 | ⬜ 미완료 | AGX 또는 Developer Kit |
| JetPack 6.x 설치 | ⬜ 미완료 | 하드웨어 수령 후 |
| netplan 정적 IP 구성 | ⬜ 미완료 | 네트워크 접근 필요 |
| SSH 키 기반 인증 | ⬜ 미완료 | id_ed25519_q250 |
| MAXN 전원 모드 확인 | ⬜ 미완료 | nvpmodel -m 0 |
| DLA 펌웨어 확인 | ⬜ 미완료 | TensorRT DLA API |
| GitHub Secrets 등록 | ⬜ 미완료 | JETSON_HOST, JETSON_KEY_BASE64 |
| ssh_jetson_setup.sh 전체 파이프라인 테스트 | ⬜ 미완료 | 6단계 모두 성공 필요 |
| ADR-2026-11-28-001 승인 기록 | ✅ 완료 | docs/adr/2026-11-28-jetson-orin-procurement.md |

---

*문서 버전: 1.0 | 작성일: 2026-11-28 | 작성자: Architect (설계자)*
