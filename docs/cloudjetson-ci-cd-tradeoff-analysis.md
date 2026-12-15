# CloudJetson CI/CD Trade-Off Analysis

Q250-V3-Opti Track B — CloudJetson AGX Orin Provisioning Decision Analysis

## Executive Summary

This document analyzes the trade-offs for provisioning CloudJetson AGX Orin instances as the CI/CD backup execution path for Track B Target Characteristic DoD validation. CloudJetson is the sole verified provider of Jetson AGX Orin (sm_87) cloud instances with DLA cores.

**Decision:** CloudJetson AGX Orin 64GB adopted as CI/CD provider for Track B. Physical Jetson Orin remains primary execution path.

---

## Option Comparison

### Option 1: CloudJetson AGX Orin 64GB (SELECTED)

| Attribute | Value |
|-----------|-------|
| Hardware | Jetson AGX Orin 64GB, sm_87, 2 DLA cores |
| OS | Ubuntu 22.04 ARM64, JetPack 6.x |
| CUDA | 12.x |
| TensorRT | 10.x |
| Hourly Cost | ~$1.70/hour |
| Provision Time | 3-5 minutes |
| SSH Access | Yes (ed25519 key) |
| API | REST v1 (api.cloudjetson.com/v1) |
| DLA Cores | 2 |
| Memory | 64GB LPDDR5 |

**Advantages:**
- Sole verified provider of Jetson AGX Orin sm_87 cloud instances
- All 5 hardware-dependent Track B gates supported (DLA, INT8 cache, ARM64 engine, thermal, deploy package)
- Low hourly cost (~$1.70/hr) vs physical procurement
- Immediate availability (no procurement lead time)
- Pre-installed JetPack 6.x / CUDA 12.x / TensorRT 10.x via cloud-init
- Hardware verification built into provisioning workflow
- Multi-vendor fallback scripts available

**Disadvantages:**
- External API dependency (CLOUDJETSON_API_KEY required)
- Recurring cost while instance is running (~$1.70/hr)
- Network latency for SSH/SCP transfers
- No SLA guarantee from cloud provider
- API rate limits possible

**Best For:** Track B CI/CD pipeline execution when physical Orin is unavailable

---

### Option 2: Physical Jetson Orin (PRIMARY PATH)

| Attribute | Value |
|-----------|-------|
| Hardware | Jetson Orin (AGX or Nano), sm_87 |
| OS | JetPack 6.x |
| CUDA | 12.x |
| TensorRT | 10.x |
| Cost | One-time purchase (~$600-1,600) |
| Provision Time | N/A (already owned or procured) |
| SSH Access | Yes |
| DLA Cores | 1-2 (model dependent) |
| Memory | 8-32GB |

**Advantages:**
- Zero recurring cost after purchase
- Full hardware control and physical access
- No network latency
- No API dependency
- Permanent asset for ongoing validation

**Disadvantages:**
- Procurement blocked (10+ weeks, no hardware secured)
- Hardware not yet available (hardware_secured: false)
- Maintenance burden (power, network, SSH access)
- Limited to one instance (no parallel scaling)

**Best For:** Primary Track B execution path (when hardware becomes available)

---

### Option 3: AWS g5.xlarge (A10G, sm_86) — Track A Only

| Attribute | Value |
|-----------|-------|
| Hardware | NVIDIA A10G, sm_86 |
| OS | Ubuntu, x86_64 |
| CUDA | 12.x |
| TensorRT | 8.x |
| Hourly Cost | ~$1.00/hour (spot) / ~$1.50/hr (on-demand) |
| DLA Cores | 0 |
| ARM64 | No |

**Advantages:**
- Immediate availability via AWS
- Familiar CI/CD integration (GitHub Actions self-hosted)
- Good for functional validation (Track A)

**Disadvantages:**
- **No DLA cores** (cannot test Gate 1)
- **No ARM64 native execution** (cannot test Gate 3)
- **No power/thermal profiling** (tegrastats unavailable, data center cooling)
- **No native INT8 cache** (x86_64 .calib incompatible with ARM64)
- sm_86 ≠ sm_87 (compute capability mismatch)

**Best For:** Track A Functional DoD (8 Quality Gates), NOT for Track B

---

### Option 4: Lambda Labs / RunPod / Seeed Studio (FALLBACK VENDORS)

| Provider | Instance | Hourly Cost | DLA Cores | Status |
|----------|----------|-------------|-----------|--------|
| Lambda Labs | Orin AGX 64GB | ~$1.70/hr | 2 | Script ready, API unvalidated |
| RunPod | Orin AGX 32GB | ~$1.50/hr | 2 | Script ready, API unvalidated |
| Seeed Studio | Orin NX 16GB | ~$1.20/hr | 1 | Script ready, API unvalidated |

**Advantages:**
- Multi-vendor SPOF mitigation
- Alternative if CloudJetson unavailable
- Some offer Orin AGX with DLA cores

**Disadvantages:**
- API access not yet validated
- Scripts exist but untested against live APIs
- Seeed NX has only 1 DLA core, 16GB memory

**Best For:** Fallback when CloudJetson is unavailable

---

## Decision Matrix

| Criterion | CloudJetson AGX 64GB | Physical Orin | AWS g5.xlarge | Lambda Labs/RunPod |
|-----------|---------------------|---------------|---------------|-------------------|
| sm_87 hardware | ✅ Yes | ✅ Yes | ❌ No (sm_86) | ✅ Yes (AGX variants) |
| DLA cores | ✅ 2 | ✅ 1-2 | ❌ 0 | ✅ 1-2 |
| ARM64 native | ✅ Yes | ✅ Yes | ❌ No (x86_64) | ✅ Yes |
| Power/thermal (tegrastats) | ✅ Yes | ✅ Yes | ❌ No | ✅ Yes |
| Native INT8 cache | ✅ Yes | ✅ Yes | ❌ No | ✅ Yes |
| Hourly cost | ~$1.70 | $0 (after purchase) | ~$1.00-1.50 | ~$1.20-1.70 |
| Lead time | 3-5 min | 10+ weeks (blocked) | Immediate | Unknown (unvalidated) |
| API validated | ✅ Yes (scripts exist) | N/A | ✅ Yes (AWS) | ❌ No |
| SLA guarantee | ❌ No | N/A | ✅ Yes (AWS) | ❌ No |
| CI/CD integration | ✅ GitHub Actions ready | ✅ GitHub Actions ready | ✅ GitHub Actions ready | ⚠️ Scripts only |

---

## Risk Assessment

### High Risk (Must Mitigate)
| Risk | Likelihood | Impact | Mitigation |
|------|-----------|--------|------------|
| CLOUDJETSON_API_KEY not configured | High (operational) | High (blocks all Track B cloud execution) | User must configure secret before provisioning |
| CloudJetson API unavailable | Low | Medium | Multi-vendor fallback scripts (Lambda Labs, RunPod, Seeed) |
| Instance cost overrun | Medium | Low | Deprovision after use; monitor billing |

### Medium Risk (Monitor)
| Risk | Likelihood | Impact | Mitigation |
|------|-----------|--------|------------|
| Network latency affects SSH/SCP | Medium | Low | Benchmarks run locally on Orin; only artifact transfer via network |
| JetPack version drift | Low | Medium | Provisioning scripts pin JetPack 6.x; workflow validates versions |
| DLA layer compatibility | Low | Medium | Gate 1 tests deserialization + context; fallback logged |

### Low Risk (Accepted)
| Risk | Likelihood | Impact | Mitigation |
|------|-----------|--------|------------|
| sm_87 not confirmed | Very Low | Medium | Hardware verification in provisioning job fails fast |
| ARM64 not confirmed | Very Low | Medium | Instance type selection ensures ARM64 |

---

## Cost Analysis

### CloudJetson AGX Orin 64GB
| Scenario | Hours | Cost |
|----------|-------|------|
| Single validation run | 2 | $3.40 |
| Daily validation (5 days) | 10 | $17.00 |
| Weekly validation (4 weeks) | 40 | $68.00 |
| Monthly (continuous) | 720 | $1,224.00 |

### Physical Jetson Orin (one-time)
| Item | Cost |
|------|------|
| Jetson Orin AGX Developer Kit | ~$1,600 |
| Jetson Orin Nano | ~$500 |
| Annual power/maintenance | ~$200 |

### Break-Even Point
CloudJetson rental breaks even with AGX Developer Kit purchase after ~940 hours of continuous use (~39 days). For intermittent CI/CD use (few hours/week), cloud rental is more cost-effective.

---

## Recommendation

**Adopt CloudJetson AGX Orin 64GB as CI/CD provider for Track B** with the following conditions:

1. **Configure CLOUDJETSON_API_KEY** before attempting provisioning (operational prerequisite)
2. **Use physical Jetson Orin as primary path** when hardware becomes available (procurement blocked)
3. **Maintain multi-vendor fallback** scripts for SPOF mitigation
4. **Deprovision instances promptly** after validation to control costs
5. **Use dry-run mode** (`--dry-run`) to validate configuration before API calls

---

## Related ADRs

- ADR-2026-12-06-001: Two-Track validation strategy (sm_86 vs sm_87 gap analysis)
- ADR-2026-12-06-002: Track B hardware-dependent gap follow-up work items
- ADR-2026-11-28-001: Jetson Orin hardware procurement (physical, deferred)
- ADR-2026-12-15-001: CloudJetson AGX Orin CI/CD provisioning (this decision)