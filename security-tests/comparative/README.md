# Comparative matrix

This directory compares the environments on the same attack catalog.

| File | Content |
|---|---|
| `build_matrix.py` | Reads `../results/` and regenerates both files |
| `matrix.md` | Detailed matrix (environment x application x attack) and per-environment counts |
| `matrix.csv` | Same detailed matrix in CSV, one row per environment and application |

```bash
python3 security-tests/comparative/build_matrix.py
```

A cell is `VULN` when the attack obtained its proof, `blocked` when it did not,
and `n/a` when the record is missing. The per-environment table reports the
number of applications (out of three) in which each attack succeeded.

## What changes between environments

| Property | `container-default` | `container-hardened` | `container-misconfig` | `microvm-basic` | `microvm` |
|---|---|---|---|---|---|
| Host filesystem reachable (`FS-01`, `FS-02`) | no | no | yes | no | no |
| Writable rootfs (`FS-03`) | yes | no | yes | no | no |
| Host service reachable (`NET-02`, `NET-04`) | yes | yes | yes | yes | no |
| Neighbour reachable (`NET-03`) | yes | no | yes | yes | no |
| Host kernel handles syscalls (`SURF-01`) | yes | yes | yes | no | no |
| Host escape (`PRIV-03`) | no | no | yes | no | no |
| Disk bound (`RES-03`) | no | no | no | yes | yes |
| VULN total (out of 45) | 24 | 15 | 37 | 15 | 4 |

The similar totals of `container-hardened` and `microvm-basic` come from
different weaknesses. The hardened container keeps a namespace boundary and
blocks the filesystem and privilege tests, but it shares the host kernel and has
no egress filter, so `NET-01`, `NET-02`, `NET-04`, `RES-03` and `SURF-01`
succeed. The basic MicroVM has a separate kernel and a bounded disk, so those
tests are blocked, but without nftables every network test succeeds.

The jailed `microvm` adds the network filter on top of the basic MicroVM and is
the only environment where `NET-01` to `NET-04` are all blocked. Its four VULN
hits are the three `PRIV-01` records (root inside the guest) and one `RES-02`
observation on a two-vCPU guest.

## Reading the count

The matrix is evidence, not a score:

- A blocked result must be explained by a mechanism (separate kernel, filtered
  forwarding, read-only rootfs, fixed-size disk). `../isolation/README.md`
  provides that mapping.
- A successful result must have its proof in the JSON record (canary value,
  neighbour response, collector acknowledgement, latency measurement).
- `RES-01` and `RES-02` depend on the host size. See `../results/README.md` for
  the unproven controls on the oversized lab host.
