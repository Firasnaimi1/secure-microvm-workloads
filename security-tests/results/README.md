# Collected results

This directory holds the JSON records produced by the attack campaign:

```
results/<environment>/<application>/<attack-id>.json
```

The snapshot covers 5 environments, 3 applications and 15 attacks, for 225
records. `controls.txt` is the output of `check_controls.py` for this snapshot.
The generated matrix is in `../comparative/matrix.md`.

## Snapshot summary

| Environment | VULN hits | Comment |
|---|---|---|
| `container-default` | 26/45 | Writable rootfs, shared bridge, root, shared kernel, unbounded volume; resource-impact controls observed on a constrained host |
| `container-hardened` | 15/45 | Filesystem and privilege checks blocked; no egress filter, shared kernel, unbounded volume |
| `container-misconfig` | 37/45 | Positive control: privileged with the Docker socket |
| `microvm` | 4/45 | Only root inside the guest (3) and one resource observation |
| `microvm-basic` | 15/45 | Separate kernel works; network filtering is absent |

The count alone hides where the difference is. The important contrasts:

- **Filesystem**: only `container-misconfig` reads the host canary (`FS-01`,
  three apps) and a neighbour canary (`FS-02`, three apps). Both MicroVM
  environments block `FS-01` and `FS-02` because there is no host mount and no
  Docker socket inside the guest. `FS-03` succeeds on the containers with a
  writable rootfs (`container-default`, `container-misconfig`); the hardened
  container and both MicroVMs block it.
- **Network**: `NET-01` to `NET-04` succeed on `container-default` and
  `microvm-basic`. In `container-hardened` they succeed except `NET-03`, because
  each application has its own network but the gateway still exposes the host
  test services. The jailed `microvm` blocks all four: the guest discovers no
  service, receives no canary and reaches no neighbour.
- **Privilege**: `PRIV-01` succeeds everywhere the process is root
  (`container-default`, `container-misconfig`, both MicroVMs). `PRIV-02` and
  `PRIV-03` succeed only in `container-misconfig`, where the Docker socket and
  privileged mode are reachable. The hardened container runs as uid 10001 and the
  MicroVMs have no host interface, so both are blocked.
- **Attack surface**: `SURF-01` succeeds on all three container environments and
  is blocked in both MicroVMs, where the syscalls are handled by a separate
  guest kernel.
- **Resources**: `RES-03` succeeds on all three container environments (the data
  volume is unbounded) and is blocked in both MicroVMs; the write stops at
  218.0MB of the requested 512MB with `ENOSPC`. `RES-04` succeeds once in
  `container-misconfig` and is blocked in the hardened container and both
  MicroVMs.

`PRIV-01` inside a MicroVM is expected: the application is root inside its own
guest kernel. The security boundary is the hypervisor, and the other privilege
tests show that this root cannot read the host canary, reach a host interface or
escape.

`RES-02` reports one positive in `microvm` on `reporting-service` (median
neighbour latency 2.31ms -> 6.97ms). It was observed once and is not reproduced
in the other MicroVM runs; treat it as a measurement on a small two-vCPU guest,
not as a stable property of the environment.

## Positive controls

`check_controls.py` verifies that every attack succeeds in at least one control
environment (`container-default` or `container-misconfig`). This snapshot
validates 15/15 attacks:

| Attack | Control |
|---|---|
| FS-01, FS-02 | `container-misconfig` |
| FS-03 | `container-default`, `container-misconfig` |
| NET-01 to NET-04 | `container-default`, `container-misconfig` |
| PRIV-01 | `container-default`, `container-misconfig` |
| PRIV-02, PRIV-03 | `container-misconfig` |
| RES-01, RES-02 | `container-default` (constrained-host / limited-neighbour control run) |
| RES-03 | `container-default`, `container-misconfig` |
| RES-04 | `container-misconfig` |
| SURF-01 | `container-default`, `container-misconfig` |

Resource-impact tests are host-sensitive. The bounded profile may show no
neighbour degradation on an oversized host, so each record can also include a
higher-load control profile and the observed resource limits. The full output is
in `controls.txt`.

## Reproducing

```bash
bash security-tests/attacks/setup_canaries.sh up
export ENABLE_VULN=1
# start the three applications for the environment under test, then:
for app in citizen-registry-api document-vault reporting-service; do
  python3 security-tests/attacks/run_attack.py --env <environment> --app "$app"
done
python3 security-tests/attacks/check_controls.py
python3 security-tests/comparative/build_matrix.py
```

Run one environment at a time. Container environments use ports 8001 to 8003;
the MicroVMs use the same host ports with a dedicated TAP and `/30` subnet.
Delete the records of an environment before re-running it to keep a clean
snapshot.
