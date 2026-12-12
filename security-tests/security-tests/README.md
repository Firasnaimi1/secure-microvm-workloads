# Security tests

This directory measures how much isolation each environment provides around the
same three applications. The attacker already controls the application process,
so no application vulnerability has to be found: the entry point is the
`POST /debug/exec` command endpoint enabled with `ENABLE_VULN=1`.

The campaign is a full cross product: 15 attacks, 5 environments, 3
applications. Every run produces one JSON record, so the matrix can be rebuilt
without manual interpretation.

## Layout

| Path | Content |
|---|---|
| `attacks/` | Attack modules, runner, canary setup, control checker |
| `results/` | Collected JSON records, one file per environment, application and attack (225 files), plus `controls.txt` |
| `comparative/` | Generated attack matrix (`matrix.md`, `matrix.csv`) and its builder |
| `isolation/` | Isolation guarantees and the observed evidence for each one |
| `audits/` | Configuration audits (Docker Bench, Lynis helper) and raw reports |

## Environments

| Environment | Isolation layer |
|---|---|
| `container-default` | Docker defaults: root, no limits, shared bridge |
| `container-hardened` | Non-root, read-only, capabilities dropped, CPU/memory/PID limits, one network per application |
| `container-misconfig` | Positive control: privileged container with the Docker socket |
| `microvm` | Firecracker under the jailer, dedicated TAP and `/30`, nftables filtering, fixed-size data disk |
| `microvm-basic` | Firecracker without the jailer or network filtering |

## Quick start

```bash
bash security-tests/attacks/setup_canaries.sh up
ENABLE_VULN=1 bash target-apps/run-container.sh citizen-registry-api default up
python3 security-tests/attacks/run_attack.py \
    --env container-default --app citizen-registry-api
```

A campaign needs more than one application running because the network and
latency tests use a neighbour. Run one environment at a time on the lab host.

```bash
python3 security-tests/attacks/check_controls.py      # positive-control check
python3 security-tests/comparative/build_matrix.py    # rebuild matrix.md/csv
bash security-tests/audits/docker_bench.sh
python3 security-tests/audits/lynis_guest.py --env microvm --app citizen-registry-api --mode auto
```

For resource-impact stability, run the same category three times and keep the
per-run records:

```bash
bash security-tests/attacks/run_resource_stability.sh --env container-default --repeats 3
```

## Documentation

- `docs/03_methodologie_tests.md` describes the scenario, the attack catalog,
  the result schema, the safety limits and the control rule.
- `results/README.md` summarizes the collected snapshot and its limits.
- `comparative/matrix.md` is the per-application matrix; its README explains how
  to read it.
- `isolation/README.md` maps each MicroVM guarantee to concrete evidence.
- `audits/results/SUMMARY.md` summarizes the configuration audits.

Results are a snapshot of one lab host. Resource measurements in particular
depend on the host size; see `results/README.md` before comparing them.
