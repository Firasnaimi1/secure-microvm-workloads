<div align="center">

# Secure MicroVM Workloads

<img src="https://readme-typing-svg.demolab.com?font=Fira+Code&weight=600&size=22&pause=1000&color=F97316&center=true&vCenter=true&width=900&lines=Isolation+testing+for+sensitive+workloads;Containers+vs+Firecracker+MicroVMs;Reproducible+attack+evidence+%7C+Hardened+runtime+profiles" alt="Typing SVG" />

<p>
  <img alt="Linux" src="https://img.shields.io/badge/Linux-KVM-0B3D2E?style=for-the-badge&logo=linux&logoColor=white" />
  <img alt="Firecracker" src="https://img.shields.io/badge/Firecracker-MicroVM-FF6A00?style=for-the-badge&logo=fire&logoColor=white" />
  <img alt="Docker" src="https://img.shields.io/badge/Docker-Containers-2496ED?style=for-the-badge&logo=docker&logoColor=white" />
  <img alt="Python" src="https://img.shields.io/badge/Python-3.10%2B-3776AB?style=for-the-badge&logo=python&logoColor=white" />
</p>

<p>
  <a href="#overview">Overview</a> •
  <a href="#architecture">Architecture</a> •
  <a href="#quick-start">Quick Start</a> •
  <a href="#security-tests">Security Tests</a> •
  <a href="#results-snapshot">Results Snapshot</a> •
  <a href="#documentation">Documentation</a>
</p>

</div>

---

## Overview

**Secure MicroVM Workloads** is a lab project for evaluating runtime isolation of sensitive applications across container and Firecracker MicroVM configurations. The same application images are executed in multiple environments, then exercised with a controlled attack suite that records measurable evidence.

The repository includes:

- three Flask target applications with fictional data
- container runtime profiles (`default`, `hardened`, `misconfig`)
- Firecracker MicroVM launchers (`basic`, filtered, jailed)
- an attack harness with JSON evidence, controls, audits, and comparative matrix

## Target Applications

| Application | Profile | Port | Data / Risk Focus |
|---|---|---:|---|
| `citizen-registry-api` | SQLite-backed registry API | 8001 | personal records, token-protected endpoints |
| `document-vault` | document upload/download service | 8002 | file handling, storage access |
| `reporting-service` | CSV import and reporting service | 8003 | untrusted input parsing, resource usage |

All applications expose `GET /health` and store runtime data under `/data`. A debug execution endpoint exists only when `ENABLE_VULN=1` for controlled lab campaigns.

## Architecture

```mermaid
flowchart LR
    A[Target App Images] --> B[Container Profiles]
    A --> C[Firecracker MicroVM Profiles]
    B --> D[Attack Harness]
    C --> D
    D --> E[JSON Evidence]
    E --> F[Controls + Comparative Matrix]
    D --> G[Audit Reports]
    F --> H[Docs / Results]
    G --> H
```

### Runtime Profiles

| Environment | Description |
|---|---|
| `container-default` | Docker defaults, shared bridge network, writable root filesystem |
| `container-hardened` | non-root, read-only rootfs, dropped capabilities, `no-new-privileges`, resource limits, per-app network |
| `container-misconfig` | privileged container with Docker socket mount (positive control) |
| `microvm-basic` | Firecracker without jailer and without network filtering |
| `microvm` | Firecracker with jailer, chroot, namespaces, cgroups v2, seccomp, filtered network, rate limiters |

## Quick Start

### Prerequisites

- Linux host with KVM (`/dev/kvm`) for MicroVM runs
- Docker
- Python 3.10+
- `jq`, `curl`, `nft`, `iptables` (MicroVM/network scripts)

### 1) Build application images

```bash
./target-apps/build-all.sh
```

### 2) Run a container profile

```bash
./target-apps/run-container.sh citizen-registry-api default up
./target-apps/smoke_test.sh 8001
./target-apps/run-container.sh citizen-registry-api default down
```

### 3) Build and run a MicroVM

```bash
./microvm/scripts/get-firecracker.sh
./microvm/scripts/get-kernel.sh
sudo ./microvm/scripts/build-rootfs.sh citizen-registry-api
sudo ENABLE_VULN=1 ./microvm/scripts/run-microvm-jailed.sh citizen-registry-api up
```

Stop the MicroVM:

```bash
sudo ./microvm/scripts/run-microvm-jailed.sh citizen-registry-api down
```

## Security Tests

Provision host-side canaries and test services:

```bash
bash security-tests/attacks/setup_canaries.sh up
```

Run a single attack:

```bash
python3 security-tests/attacks/run_attack.py --env container-default --app citizen-registry-api --test FS-03
```

Run the full suite for one environment/application:

```bash
python3 security-tests/attacks/run_attack.py --env container-default --app citizen-registry-api --all
```

Run the demo flow:

```bash
bash security-tests/attacks/demo.sh
```

Validate positive controls and regenerate the comparative matrix:

```bash
python3 security-tests/attacks/check_controls.py
python3 security-tests/comparative/build_matrix.py
```

## Results Snapshot

| Environment | VULN / 45 | Notes |
|---|---:|---|
| `container-default` | 26 | broad writable/network/surface exposure |
| `container-hardened` | 15 | reduced filesystem/privilege exposure; host-kernel/network cases remain |
| `container-misconfig` | 37 | positive-control misconfiguration |
| `microvm-basic` | 15 | separate guest kernel, but no network filtering |
| `microvm` | 4 | lowest observed exposure in the measured matrix |

Detailed results: [`security-tests/comparative/matrix.md`](security-tests/comparative/matrix.md)

## Repository Layout

```text
.
├── docs/                    Architecture, methodology, results, recommendations
├── microvm/                 Firecracker configs, scripts, network, image build assets
├── security-tests/
│   ├── attacks/             Attack modules and campaign helpers
│   ├── audits/              Audit scripts and reports
│   ├── comparative/         Matrix generator and outputs
│   ├── isolation/           Isolation evidence notes
│   ├── reports/             Report index
│   └── results/             JSON evidence by environment/application
└── target-apps/             Application source, Dockerfiles, local runners
```

## Documentation

- [`docs/01_security_context.md`](docs/01_security_context.md)
- [`docs/02_microvm_theorie.md`](docs/02_microvm_theorie.md)
- [`docs/03_methodologie_tests.md`](docs/03_methodologie_tests.md)
- [`docs/04_architecture.md`](docs/04_architecture.md)
- [`docs/05_results.md`](docs/05_results.md)
- [`docs/06_recommendations.md`](docs/06_recommendations.md)
- [`docs/theory/03_stride_threat_model.md`](docs/theory/03_stride_threat_model.md)

## Safety Note

This repository contains controlled security test tooling and a debug execution endpoint intended for isolated lab environments only. Do not expose lab services or test endpoints to untrusted networks.
