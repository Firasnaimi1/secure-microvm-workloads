# Test Results

## Scope

The results summarize isolation tests and configuration audits executed against
three applications (`citizen-registry-api`, `document-vault`,
`reporting-service`) across container and MicroVM environments. The evidence is
stored under `security-tests/results/`, `security-tests/audits/results/`, and
`security-tests/comparative/`.

## Comparative matrix

The generated matrix compares 15 attack cases across 5 environments and 3
applications (45 checks per environment).

| Environment | VULN total | Main observation |
|---|---:|---|
| `container-default` | 26/45 | Broad exposure: writable rootfs, host-service reachability, neighbour reachability, privilege/surface observations, and one host-sensitive resource impact case. |
| `container-hardened` | 15/45 | Filesystem and privilege hardening reduced exposure, but host-kernel/network-related cases remained (`NET-01/02/04`, `RES-03`, `SURF-01`). |
| `container-misconfig` | 37/45 | Positive-control profile confirmed that dangerous configuration enables host/data escape and broad attack success. |
| `microvm-basic` | 15/45 | Separate guest kernel blocked several container-relevant cases, but missing network filtering left network exposure. |
| `microvm` | 4/45 | Jailed/filtered MicroVM had the lowest observed exposure; remaining VULN records are guest-root identity (`PRIV-01`) and one host-sensitive resource observation (`RES-02`). |

Detailed per-application results are in `security-tests/comparative/matrix.md`.

## Control validation

`security-tests/results/controls.txt` reports:

```text
15/15 attacks validated by a positive control
```

This confirms that each attack case can succeed in at least one permissive
control environment (`container-default` or `container-misconfig`), including
resource cases that depend on host pressure.

## Resource stability evidence

Resource tests record baseline, during-attack, and after-attack latency samples.
For stability campaigns, `run_resource_stability.sh` stores repeated runs as
`RES-XX.runN.json` and an aggregated `RES-XX.json`.

Observed constrained-host evidence:

- `container-default/citizen-registry-api/RES-01.json`: `succeeded=true`, latency
  increased from `13.83ms` baseline to `50.76ms` during attack (`x3.67`, no
  request failures).
- `container-default/citizen-registry-api/RES-02.json`: `succeeded=true`, memory
  pressure produced a high-load control measurement with a failed request.

Resource results remain host-sensitive. On oversized hosts, CPU and memory
pressure may not cross the configured impact threshold; the JSON records keep the
measured ratio and failure counts for auditability.

## Audit evidence

Configuration audit artifacts:

- Docker Bench: `security-tests/audits/results/docker-bench-20261212T111635Z.txt`
- Lynis guest report (container): `security-tests/audits/results/lynis-container-default-citizen-registry-api-20261212T111545Z.txt`
- Lynis guest report (microvm): `security-tests/audits/results/lynis-microvm-citizen-registry-api-20261212T111916Z.txt`

The Lynis guest reports were produced in fallback mode when Lynis packages were
not available inside the target images; they still capture kernel, identity,
mount, and capability indicators from inside the runtime.

## Hardening evidence

The hardened MicroVM launcher and configuration provide:

- jailer execution with unprivileged UID/GID (`30000:30000`);
- chroot jail contents limited to required artifacts;
- dedicated mount/PID namespaces and dedicated cgroup path;
- cgroup v2 limits (`cpu.max`, `memory.max`, `pids.max`);
- read-only root filesystem and separate writable data disk;
- disk and network rate limiters in Firecracker configuration;
- nftables filtering for guest ingress/egress restrictions.

`microvm/scripts/verify-hardening.sh` provides a runtime PASS/FAIL checklist for
these controls.

## Result interpretation

- A `VULN` result means the defined proof was observed.
- A `blocked` result means the defined proof was not observed.
- Missing records are reported as `n/a` by the matrix generator.
- Positive-control success validates the test method; it does not indicate a
  defect in the control environment itself.
