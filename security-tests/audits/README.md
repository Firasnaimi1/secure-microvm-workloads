# Configuration audits

Two complementary audits document the configuration of the environments that
the attack campaigns exercise.

| Audit | Target | Tool |
|---|---|---|
| `docker_bench.sh` | Docker daemon and container configuration on the lab host | Docker Bench for Security |
| `lynis_guest.py` | The system inside a running application environment | Lynis |

Reports are written to `results/`.

## Docker Bench for Security

```bash
bash security-tests/audits/docker_bench.sh
```

The script runs the official `docker/docker-bench-security` container with read
access to the host configuration. The report is saved as
`results/docker-bench-<timestamp>.txt`. It is meant to be executed on the lab
host, with the Docker daemon running.

## Lynis inside an environment

```bash
python3 security-tests/audits/lynis_guest.py --env microvm --app citizen-registry-api --mode auto
```

The script reaches the application through `/debug/exec`, so the environment
must be running with `ENABLE_VULN=1`. It prefers Lynis when installed. If Lynis
is missing, `--mode fetch` attempts to download a portable copy into the guest
temporary directory, and `--mode fallback` records a built-in configuration
audit (identity, mounts, writable paths, capabilities, listeners, SUID files).

```bash
python3 security-tests/audits/lynis_guest.py --env microvm --app citizen-registry-api --mode fetch
python3 security-tests/audits/lynis_guest.py --env container-default --app citizen-registry-api --mode fallback
```

## Notes

- Audits are read-only for the application configuration; they do not change
  the environment under test.
- Findings are descriptive: they complement the attack matrix but are not a
  pass/fail criterion on their own.
- Keep the raw reports so a result can be traced back to the configuration that
  produced it.
