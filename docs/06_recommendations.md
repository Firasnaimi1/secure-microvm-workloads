# Recommendations

## Runtime hardening

- Prefer the jailed MicroVM profile for sensitive workloads. It combines a
  separate guest kernel, chroot jail, unprivileged VMM execution, cgroup v2
  limits, read-only root filesystem, rate limiters, and filtered networking.
- Keep the debug execution endpoint disabled outside controlled test campaigns.
  The `ENABLE_VULN` flag and `/debug/exec` route must not be enabled in normal
  runtime configurations.
- Treat container hardening as a minimum baseline, not a complete boundary.
  Non-root, dropped capabilities, read-only rootfs, seccomp, and resource limits
  reduce exposure but do not remove host-kernel sharing.

## Container configuration

- Avoid privileged containers, host namespace sharing, and Docker socket mounts.
  The misconfigured profile demonstrates that these settings can expose host
  files and control interfaces.
- Use per-application networks and explicit egress rules. Default bridge
  networking allowed host-service and neighbour reachability in the measured
  baseline.
- Apply CPU, memory, PID, and filesystem limits by default. Resource limits
  reduce denial-of-service impact and make exhaustion attempts observable.
- Keep root filesystems read-only where possible and mount only required writable
  paths.

## MicroVM configuration

- Keep nftables filtering enabled for production-like MicroVM runs. The basic
  MicroVM profile showed that removing filtering reopens network exposure.
- Keep Firecracker disk and network rate limiters configured for each workload.
  Fixed-size writable disks and bandwidth buckets constrain abuse impact.
- Preserve minimal device and boot configuration. Unneeded devices, writable
  kernel artifacts, or relaxed jail settings increase attack surface.
- Run hardening verification after startup (`microvm/scripts/verify-hardening.sh`)
  and retain the generated logs/metrics.

## Application security

- Add authentication and authorization to `document-vault` and
  `reporting-service` before any non-lab deployment.
- Add TLS for service-to-client traffic carrying credentials or sensitive data.
- Validate and constrain uploads: file type, size, filename, and storage quota.
- Keep dependencies and base images pinned and scanned regularly (pip-audit,
  Trivy, Docker Bench, Lynis).
- Limit error detail returned to clients and keep structured audit logs for
  authentication, file access, imports, and administrative actions.

## Test and operations

- Run the positive-control validation before interpreting blocked results.
  Control evidence confirms that the attack harness is functional.
- Re-run CPU and memory stability tests on resource-constrained hosts when
  measuring denial-of-service impact. Resource outcomes are host-sensitive.
- Store raw JSON results, audit outputs, and generated matrices as evidence.
  Manual conclusions should be traceable to a recorded artifact.
- Rebuild matrices after new campaigns so reported counts match the current
  result set.
