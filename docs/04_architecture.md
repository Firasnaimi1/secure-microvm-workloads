# Architecture

## Overview

The project evaluates the same three application workloads under different
runtime isolation configurations. The architecture is split into target
applications, container runtime profiles, MicroVM runtime profiles, and a
security test harness.

```text
target-apps/                 Application images and local container launcher
microvm/                     Kernel/rootfs build, VM configs, network, launchers
security-tests/              Attacks, audits, results, comparative matrix, evidence notes
docs/                        Security context, theory, methodology, results, recommendations
```

## Target application layer

Each application is a small Flask service packaged with a Dockerfile and a
Python dependency set (`Flask==3.1.3`, `gunicorn==27.0.1`). The common runtime
contract is:

- `GET /health` returns a health response.
- Application data is stored under `/data`.
- Logs are emitted to stdout.
- `POST /debug/exec` is available only when `ENABLE_VULN=1`.

`target-apps/build-all.sh` builds `lab/citizen-registry-api`,
`lab/document-vault`, and `lab/reporting-service`. `target-apps/run-container.sh`
starts a selected application in one of three container profiles:

| Profile | Purpose | Main controls |
|---|---|---|
| `default` | Baseline container behavior | Docker defaults, shared bridge network, writable root filesystem |
| `hardened` | Defensive container configuration | non-root user, read-only rootfs, dropped capabilities, `no-new-privileges`, resource limits, per-app network |
| `misconfig` | Positive control | privileged container, host Docker socket mount, disabled confinement options |

## MicroVM layer

The MicroVM layer runs the same application images inside Firecracker guests.

### Build artifacts

- `microvm/scripts/get-firecracker.sh` and `microvm/scripts/get-kernel.sh`
  fetch pinned Firecracker and kernel artifacts.
- `microvm/scripts/build-rootfs.sh` exports an application image into an ext4
  root filesystem, installs `microvm/scripts/init.sh` as `/sbin/app-init`, and
  creates a separate writable data disk.
- `microvm/config/<application>.json` defines runtime values, Firecracker API
  payloads, rate limiters, and hardened-mode settings.

### Network

`microvm/network/network.sh` creates one TAP device and one `/30` subnet per
application. The host exposes the guest application through a loopback port
redirect. In filtered mode, nftables rules drop guest-to-host initiation,
guest-to-private-range lateral movement, and same-TAP forwarding while allowing
established return traffic and controlled egress. The `basic` mode keeps TAP,
NAT, and port redirection but omits the forward/input filtering chain.

### Launch modes

| Launcher | Isolation level | Characteristics |
|---|---|---|
| `run-microvm-basic.sh` | Baseline MicroVM | Firecracker started directly, no jailer, no network filtering, no disk or network rate limiters |
| `run-microvm.sh` | Filtered MicroVM | Firecracker started directly, filtered network and rate limiters enabled |
| `run-microvm-jailed.sh` | Hardened MicroVM | Firecracker started through jailer with chroot, namespaces, cgroup v2 limits, unprivileged UID/GID, seccomp, filtered network, rate limiters |

`microvm/scripts/verify-hardening.sh` checks the hardened runtime against
expected process, namespace, cgroup, and jail properties.

## Security test layer

The `security-tests/` directory contains the test harness used for evidence
collection.

- `attacks/` contains the attack modules (`filesystem.py`, `network.py`,
  `privilege.py`, `resources.py`, `surface.py`), the common context, campaign
  entry points, canary setup, and control validation.
- `audits/` contains Lynis and Docker Bench wrappers and saved audit reports.
- `results/` stores per-environment JSON records and the control summary.
- `comparative/` stores the generated matrix (`matrix.md`, `matrix.csv`).
- `isolation/` summarizes isolation properties and observed evidence.

## Evidence flow

1. Build application images and runtime artifacts.
2. Start a target environment for an application.
3. Provision canaries and host-side test services with `setup_canaries.sh`.
4. Run selected attacks with `run_attack.py` or the demo/campaign scripts.
5. Store JSON results under `security-tests/results/<environment>/<application>/`.
6. Regenerate control and matrix summaries with `check_controls.py` and
   `build_matrix.py`.
7. Collect configuration and audit evidence from scripts and audit outputs.
