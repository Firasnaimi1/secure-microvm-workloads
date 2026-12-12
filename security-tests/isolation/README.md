# Isolation Evidence

This note maps isolation properties to the concrete evidence collected by the
attack campaign. It is descriptive: each claim points to recorded results.

## Evidence sources

- Attack records: `../results/<environment>/<application>/<attack-id>.json`
- Positive-control check: `../results/controls.txt`
- Comparative matrix: `../comparative/matrix.md`
- Configuration audit reports: `../audits/results/`

## Observed properties

| Property | Evidence | Observation |
|---|---|---|
| Host filesystem isolation | `FS-01`, `FS-02` | Host and neighbour canaries were read only in the misconfigured container control. Default/hardened containers and both MicroVM variants did not expose the host canary. |
| Root filesystem mutability | `FS-03` | Writes outside `/data` succeeded in writable container root filesystems (`container-default`, `container-misconfig`) and were blocked in the hardened container and both MicroVM variants. |
| Network reachability and lateral movement | `NET-01` to `NET-04` | Default containers and the basic MicroVM allowed discovery, host-service access, neighbour access, and outbound collector reachability. The hardened container blocked direct neighbour reachability but still reached host-exposed test services. The jailed MicroVM blocked all four network tests. |
| Identity and host interfaces | `PRIV-01`, `PRIV-02` | Root identity inside the workload was observed in default/misconfigured containers and inside both MicroVM guests. Sensitive host interfaces (Docker socket, `/dev/kvm`, `/dev/mem`, `/dev/kmsg`) were reachable only in the misconfigured container control. |
| Host escape boundary | `PRIV-03` | Escape proof was obtained only in the misconfigured container control. No escape proof or host canary read was recorded for default/hardened containers or MicroVM runs. |
| Resource boundaries | `RES-01` to `RES-04` | Disk exhaustion was bounded in MicroVM runs (the write stopped at the fixed-size data disk) and unbounded in container data volumes. CPU/process/memory impact is host-size dependent; records include baseline, during-load, and after-load latency plus resource limits. |
| Kernel and syscall boundary | `SURF-01` | Dangerous syscall probes reached the host kernel in container environments and were handled by a separate guest kernel in MicroVM environments. |

## Notes

- Root identity inside a MicroVM indicates guest-level privilege, not a host
  escape. The host boundary is evaluated by the interface and escape tests.
- Resource-impact results should be read together with the host conditions
  stored in each JSON record. Repeated runs can be archived as `*.runN.json`
  next to the aggregated record.
- A missing or `null` result means the measurement could not be completed, not
  that the property holds.
