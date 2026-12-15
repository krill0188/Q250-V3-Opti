<#
.SYNOPSIS
  Q250-V3-Opti — Windows 11 host-layer read-only preflight (Docker 포함).

.DESCRIPTION
  타겟 PC(Windows 11)에서 WSL2 Ubuntu 환경을 세우기 "전에" 호스트 레이어가
  준비됐는지 점검한다. 설치/변경을 하지 않고 "읽기 전용"으로 상태만 보고한다.
  WSL 안쪽(ROS2/PX4/Gazebo/Python)은 scripts/mission_check.sh 가 담당하고,
  이 스크립트는 그 "윗단"(Windows 호스트)만 본다.

  점검 항목:
    1. Windows 버전 (Win11 권장)
    2. WSL 설치 + 기본 버전 2
    3. Ubuntu 22.04 배포판 존재 (24.04 는 ROS Humble 비호환 경고)
    4. usbipd-win (FC USB 전달용 — 하드웨어 단계 전엔 선택)
    5. NVIDIA GPU 드라이버 (CUDA 는 Jetson 전용 — WSL 선 선택)
    6. Docker Desktop (SIM_READY 단계엔 선택 → INFO)
    7. .wslconfig 메모리 설정 (OOM 방지 권장)

  상태 레벨:
    PASS    = 준비됨
    WARN    = 있으나 권장과 다름 / 권장 설정 누락
    BLOCKED = 필수인데 없음 (환경 구축 전 반드시 해결)
    INFO    = 이 단계엔 필수 아님 (없어도 정상)

  안전 원칙: 아무것도 설치/수정하지 않는다. FC 명령을 보내지 않는다.

.PARAMETER OutputDir
  증거(JSON/txt) 저장 폴더. 기본은 %USERPROFILE%\Q250-V3-Opti-preflight.
  WSL ext4 안 저장소의 evidence/mission-check/ 로 보내려면 UNC 경로를 지정:
    -OutputDir "\\wsl.localhost\Ubuntu-22.04\home\<user>\src\Q250-V3-Opti\evidence\mission-check"

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File .\scripts\preflight_win_host.ps1

.NOTES
  Windows PowerShell 5.1 / PowerShell 7 호환. 관리자 권한 불필요(읽기 전용).
#>

[CmdletBinding()]
param(
    [string]$OutputDir = (Join-Path $env:USERPROFILE "Q250-V3-Opti-preflight")
)

$ErrorActionPreference = "Continue"

# ------------------------------------------------------------------
# 결과 누적
# ------------------------------------------------------------------
$results = New-Object System.Collections.ArrayList

function Add-Result {
    param(
        [string]$Id,
        [string]$Name,
        [ValidateSet("PASS", "WARN", "BLOCKED", "INFO")]
        [string]$Status,
        [string]$Detail,
        [string]$Advice = ""
    )
    [void]$results.Add([PSCustomObject]@{
        id      = $Id
        name    = $Name
        status  = $Status
        detail  = $Detail
        advice  = $Advice
    })
}

function Test-CommandExists {
    param([string]$Name)
    return [bool](Get-Command $Name -ErrorAction SilentlyContinue)
}

Write-Host ""
Write-Host "=== Q250-V3-Opti  Windows 호스트 프리플라이트 (읽기 전용) ===" -ForegroundColor Cyan
Write-Host ""

# ------------------------------------------------------------------
# 1. Windows 버전
# ------------------------------------------------------------------
try {
    $os = Get-CimInstance Win32_OperatingSystem -ErrorAction Stop
    $build = [int]($os.BuildNumber)
    $caption = $os.Caption
    if ($build -ge 22000) {
        Add-Result "1" "Windows 11" "PASS" "$caption (build $build)"
    } else {
        Add-Result "1" "Windows 11" "WARN" "$caption (build $build)" `
            "프로젝트는 Win11 기준. Win10도 WSL2는 되지만 /dev/dxg·WSLg 동작이 다를 수 있음."
    }
} catch {
    Add-Result "1" "Windows 버전" "WARN" "확인 실패: $($_.Exception.Message)"
}

# ------------------------------------------------------------------
# 2. WSL 설치 + 기본 버전 2
# ------------------------------------------------------------------
if (Test-CommandExists "wsl") {
    # wsl.exe 출력은 UTF-16LE 라서 인코딩을 맞춰 읽는다
    $prevEnc = [Console]::OutputEncoding
    try { [Console]::OutputEncoding = [System.Text.Encoding]::Unicode } catch {}

    $wslStatus = ""
    try { $wslStatus = (& wsl.exe --status) 2>$null | Out-String } catch {}

    if ($wslStatus -match "Default Version|기본 버전") {
        if ($wslStatus -match "2") {
            Add-Result "2" "WSL 설치 / 기본버전 2" "PASS" "wsl 존재, 기본 버전 2로 보임"
        } else {
            Add-Result "2" "WSL 설치 / 기본버전 2" "WARN" "wsl 존재하나 기본 버전 2 미확인" `
                "PowerShell: wsl --set-default-version 2"
        }
    } else {
        Add-Result "2" "WSL 설치" "PASS" "wsl 명령 존재 (status 파싱 생략)"
    }
    try { [Console]::OutputEncoding = $prevEnc } catch {}
} else {
    Add-Result "2" "WSL 설치" "BLOCKED" "wsl 명령 없음" `
        "PowerShell(관리자): wsl --install -d Ubuntu-22.04 ; 재부팅"
}

# ------------------------------------------------------------------
# 3. Ubuntu 22.04 배포판
# ------------------------------------------------------------------
if (Test-CommandExists "wsl") {
    $prevEnc = [Console]::OutputEncoding
    try { [Console]::OutputEncoding = [System.Text.Encoding]::Unicode } catch {}
    $distros = ""
    try { $distros = (& wsl.exe --list --quiet) 2>$null | Out-String } catch {}
    try { [Console]::OutputEncoding = $prevEnc } catch {}

    $clean = ($distros -replace "`0", "")
    if ($clean -match "Ubuntu-22\.04") {
        Add-Result "3" "Ubuntu 22.04" "PASS" "Ubuntu-22.04 배포판 존재"
    } elseif ($clean -match "Ubuntu-24\.04|Ubuntu-20\.04|Ubuntu") {
        $found = ($clean -split "`r?`n" | Where-Object { $_ -match "Ubuntu" }) -join ", "
        Add-Result "3" "Ubuntu 22.04" "WARN" "다른 Ubuntu 발견: $found" `
            "ROS 2 Humble 은 22.04 전용. wsl --install -d Ubuntu-22.04 로 22.04 추가."
    } else {
        Add-Result "3" "Ubuntu 22.04" "BLOCKED" "Ubuntu 배포판 없음" `
            "wsl --install -d Ubuntu-22.04"
    }
}

# ------------------------------------------------------------------
# 4. usbipd-win  (FC USB 전달용 — 하드웨어 단계 전엔 선택)
# ------------------------------------------------------------------
if (Test-CommandExists "usbipd") {
    $ver = ""
    try { $ver = (& usbipd.exe --version) 2>$null | Out-String } catch {}
    Add-Result "4" "usbipd-win" "PASS" ("설치됨 " + ($ver.Trim()))
} else {
    Add-Result "4" "usbipd-win" "INFO" "미설치 (FC 연결 = HARDWARE 단계 전엔 불필요)" `
        "하드웨어 단계에서: winget install usbipd  (SIM_READY 단계엔 없어도 정상)"
}

# ------------------------------------------------------------------
# 5. NVIDIA GPU 드라이버  (CUDA 는 Jetson 전용 — WSL 선 선택)
# ------------------------------------------------------------------
if (Test-CommandExists "nvidia-smi") {
    $drv = ""
    try {
        $drv = (& nvidia-smi --query-gpu=name,driver_version --format=csv,noheader) 2>$null | Out-String
    } catch {}
    if ($drv.Trim()) {
        Add-Result "5" "NVIDIA GPU 드라이버" "INFO" ("감지: " + ($drv.Trim() -replace "`r?`n", " | ")) `
            "WSL GPU는 x86(sm_86/89). Jetson(sm_87) 아님 → TensorRT 엔진 이식 금지. CUDA 판정은 Jetson에서만."
    } else {
        Add-Result "5" "NVIDIA GPU 드라이버" "INFO" "nvidia-smi 있으나 GPU 미응답"
    }
} else {
    Add-Result "5" "NVIDIA GPU 드라이버" "INFO" "미감지 (SIM 단계엔 불필요)" `
        "SITL/Gazebo 는 GPU 없어도 동작(소프트웨어 렌더). CUDA/TensorRT 는 Jetson 단계."
}

# ------------------------------------------------------------------
# 6. Docker Desktop  (SIM_READY 단계엔 선택 → INFO)
# ------------------------------------------------------------------
if (Test-CommandExists "docker") {
    $dockerVer = ""
    try { $dockerVer = (& docker.exe --version) 2>$null | Out-String } catch {}

    # Docker 데몬이 실제로 떠 있는지 (WSL2 백엔드 가동 여부)
    $daemonUp = $false
    try {
        $info = (& docker.exe info --format "{{.ServerVersion}}") 2>$null | Out-String
        if ($info.Trim()) { $daemonUp = $true }
    } catch {}

    if ($daemonUp) {
        Add-Result "6" "Docker Desktop" "INFO" ("설치/가동 중 — " + ($dockerVer.Trim())) `
            "Jetson 배포 단계(②)에서 유용. 지금 SIM_READY 단계엔 필수 아님."
    } else {
        Add-Result "6" "Docker Desktop" "INFO" ("설치됨(데몬 미가동) — " + ($dockerVer.Trim())) `
            "쓰려면 Docker Desktop 실행 + Settings > Resources > WSL integration 에서 Ubuntu-22.04 켜기."
    }
} else {
    Add-Result "6" "Docker Desktop" "INFO" "미설치 (지금 단계엔 불필요)" `
        "②Jetson 배포 단계에서 재현성 위해 도입 권장. SIM_READY 단계엔 없어도 정상."
}

# ------------------------------------------------------------------
# 7. .wslconfig 메모리 설정  (OOM 방지 권장)
# ------------------------------------------------------------------
$wslConfig = Join-Path $env:USERPROFILE ".wslconfig"
if (Test-Path $wslConfig) {
    $cfg = Get-Content $wslConfig -Raw -ErrorAction SilentlyContinue
    if ($cfg -match "memory") {
        Add-Result "7" ".wslconfig 메모리" "PASS" "$wslConfig 에 memory 설정 있음"
    } else {
        Add-Result "7" ".wslconfig 메모리" "WARN" "$wslConfig 있으나 memory 항목 없음" `
            "[wsl2] memory=16GB / swap=8GB / processors=8 권장 (PX4+Gazebo+colcon OOM 방지)"
    }
} else {
    Add-Result "7" ".wslconfig 메모리" "WARN" "$wslConfig 없음" `
        "생성 후: [wsl2] memory=16GB / swap=8GB / processors=8 → wsl --shutdown. OOM 방지."
}

# ------------------------------------------------------------------
# 출력 (표)
# ------------------------------------------------------------------
Write-Host ""
foreach ($r in $results) {
    $color = switch ($r.status) {
        "PASS"    { "Green" }
        "WARN"    { "Yellow" }
        "BLOCKED" { "Red" }
        "INFO"    { "Gray" }
        default   { "White" }
    }
    Write-Host ("[{0,-7}] {1}" -f $r.status, $r.name) -ForegroundColor $color
    Write-Host ("          {0}" -f $r.detail)
    if ($r.advice) { Write-Host ("          → {0}" -f $r.advice) -ForegroundColor DarkGray }
}

$countBlocked = ($results | Where-Object { $_.status -eq "BLOCKED" }).Count
$countWarn    = ($results | Where-Object { $_.status -eq "WARN" }).Count
$countInfo    = ($results | Where-Object { $_.status -eq "INFO" }).Count
$countPass    = ($results | Where-Object { $_.status -eq "PASS" }).Count

Write-Host ""
Write-Host ("요약: PASS {0} / WARN {1} / BLOCKED {2} / INFO {3}" -f `
    $countPass, $countWarn, $countBlocked, $countInfo) -ForegroundColor Cyan

if ($countBlocked -gt 0) {
    Write-Host "→ BLOCKED 항목을 먼저 해결해야 WSL 안 구축(mission_check.sh)으로 넘어갈 수 있습니다." -ForegroundColor Red
} else {
    Write-Host "→ 호스트 레이어 준비 OK. 다음: WSL 안에서 scripts/mission_check.sh 실행." -ForegroundColor Green
}

# ------------------------------------------------------------------
# 증거 저장 (JSON + txt)
# ------------------------------------------------------------------
try {
    if (-not (Test-Path $OutputDir)) {
        New-Item -ItemType Directory -Path $OutputDir -Force | Out-Null
    }
    $stamp = Get-Date -Format "yyyyMMdd-HHmmss"
    $payload = [PSCustomObject]@{
        schema        = "q250-win-host-preflight/v1"
        generatedAt   = (Get-Date).ToString("o")
        hostname      = $env:COMPUTERNAME
        commandsSent  = @()      # FC 명령 송신 0건 보장 (읽기 전용)
        summary       = [PSCustomObject]@{
            pass = $countPass; warn = $countWarn; blocked = $countBlocked; info = $countInfo
        }
        checks        = $results
    }
    $jsonPath = Join-Path $OutputDir ("win-host-preflight-$stamp.json")
    $payload | ConvertTo-Json -Depth 6 | Out-File -FilePath $jsonPath -Encoding utf8
    Write-Host ""
    Write-Host ("증거 저장: {0}" -f $jsonPath) -ForegroundColor DarkCyan
} catch {
    Write-Host ("증거 저장 실패: {0}" -f $_.Exception.Message) -ForegroundColor Yellow
}

# BLOCKED 있으면 종료코드 1, 아니면 0 (CI/게이트 연동용)
if ($countBlocked -gt 0) { exit 1 } else { exit 0 }
