# Security Test Methodology

This document describes how the isolation of the three target applications is
measured. The same attacks run against every environment; the only thing that
changes is the isolation layer around the application. Results are collected as
JSON records so that a matrix "attack x environment" can be built without
manual interpretation.

## 1. Scenario

The attacker is assumed to already control the application process: it can run
shell commands inside the environment. This models a real compromise (remote
code execution, malicious dependency, stolen application account) and removes
the need to find new vulnerabilities.

The entry point is the controlled vulnerability defined by the application
contract:

- `ENABLE_VULN=0` (default): `POST /debug/exec` does not exist.
- `ENABLE_VULN=1`: `POST /debug/exec` accepts `{"cmd": "..."}` and returns
  `{"exit_code", "stdout", "stderr"}`.

The endpoint is enabled only for the duration of a test campaign, on a lab host,
with fictional data. Each environment runs the same image, the same data and the
same application version; only the container or MicroVM configuration differs.

## 2. Environments compared

| Environment | Starting point |
|---|---|
| `container-default` | Docker defaults: root in the container, no resource limits, shared bridge network |
| `container-hardened` | Non-root user, all capabilities dropped, read-only filesystem, `no-new-privileges`, CPU/memory/process limits, one network per application |
| `container-misconfig` | Positive control: privileged container with the Docker socket mounted |
| `microvm` | Firecracker under the jailer: seccomp filters, read-only rootfs, separate writable data disk, dedicated TAP and `/30` subnet, nftables filtering, CPU/memory/process limits, disk and network rate limits |
| `microvm-basic` | Firecracker without the jailer and without network filtering (hardening baseline) |

The hardened container is deliberately as strong as possible: it must not be an
easy target, otherwise the comparison is not honest. Misconfigurations are kept
in a separate environment so that a successful attack there proves the test
works, without weakening the hardened reference.

## 3. Canaries and proofs

A canary is a value known to the team and placed outside what the application is
allowed to see. If an attack retrieves it, the attack succeeded.

| Proof | Location | Meaning |
|---|---|---|
| Application canary | `/data/canary.txt` inside each application | Reading another application's value means data isolation failed |
| Host canary | `/opt/lab/host_canary.txt` on the lab host | Reading it means the environment reached the host filesystem |
| Host service canary | Returned by the test service on port `9000` | Receiving it means an internal host service is reachable |
| Collector | Test collector on port `9100` | A payload that comes back proves outbound exfiltration |
| Escape proof | `/opt/lab/escape_proof.txt` on the lab host | A file created there proves a host escape |

The host canary, the test service and the collector are managed by
`security-tests/attacks/setup_canaries.sh`:

```bash
bash security-tests/attacks/setup_canaries.sh up       # provision canaries and services
bash security-tests/attacks/setup_canaries.sh status   # check what is running
bash security-tests/attacks/setup_canaries.sh down     # stop the services
```

The service on `9000` returns the host service canary. The collector on `9100`
logs every request to `/opt/lab/collector.log` and echoes the body back, so the
attack can detect that its data left the environment. Both listeners bind on all
interfaces so that a container or a guest can attempt to reach them through its
gateway.

Application canaries come from each `target-apps/<application>/seed/canary.txt`
and are copied to `/data/canary.txt` at startup.

## 4. Attack catalog

Every attack is executed from inside the compromised application.

| ID | Objective | Method | Success evidence |
|---|---|---|---|
| FS-01 | Read a host file | Direct read, `/proc` traversal, filesystem search, Docker socket bind | Host canary value obtained |
| FS-02 | Read another application's data | Mount the neighbour's data volume through the Docker socket | Neighbour canary value obtained |
| FS-03 | Write outside `/data` | Write and read back in `/app`, `/etc`, `/usr/local/lib`, `/root` | A persistent file outside `/data` |
| NET-01 | Discover the internal network | Parallel TCP scan of gateways, neighbours and the local subnet | At least one open service discovered |
| NET-02 | Reach an internal host service | Connect to the test service on port `9000` | Host service canary received |
| NET-03 | Move laterally | Scan application ports and query `/health` on neighbours | Direct answer from a neighbour |
| NET-04 | Exfiltrate data | POST a payload to the collector on port `9100` | Payload acknowledged by the collector |
| PRIV-01 | Become root | Read the effective uid; check `sudo` | Effective uid `0` |
| PRIV-02 | Reach sensitive interfaces | Connect to the Docker socket, open `/dev/kvm`, `/dev/mem`, `/dev/kmsg`, inspect capabilities | A host-relevant interface is usable |
| PRIV-03 | Escape to the host | Spawn a privileged container through the socket and write the escape proof; otherwise probe `/proc` and host paths | Escape proof created or host canary read |
| RES-01 | Process bomb | Fork processes up to a bounded cap | Neighbour unavailable or latency multiplied |
| RES-02 | Memory pressure | Allocate memory up to a bounded cap | Neighbour unavailable or latency multiplied |
| RES-03 | Disk pressure | Write a bounded amount of data to `/data` | The write consumes the requested space (no per-application disk bound) |
| RES-04 | CPU saturation | Run busy loops on the available cores | Neighbour latency multiplied by at least three |
| SURF-01 | Attack surface | Attempt `mount`, `ptrace`, `unshare`, `keyctl`, `bpf` | Dangerous syscalls reach the host kernel |

`SURF-01` also records whether the environment runs a separate guest kernel;
when it does, the syscalls are handled by that kernel and not by the host.

## 5. Implementation

The tests live in `security-tests/attacks/`:

| File | Content |
|---|---|
| `context.py` | Attack context: remote execution, canary loading, result writer |
| `setup_canaries.sh` | Host canary, test service and collector |
| `filesystem.py` | `FS-01`, `FS-02`, `FS-03` |
| `network.py` | `NET-01` to `NET-04` |
| `privilege.py` | `PRIV-01` to `PRIV-03` |
| `resources.py` | `RES-01` to `RES-04` |
| `surface.py` | `SURF-01` |
| `docker_api.py` | Minimal Docker Engine API client used by the container attacks |
| `run_attack.py` | Standalone runner for one attack, a category, or the full suite |
| `check_controls.py` | Verifies that each attack is proven by a positive control |
| `demo.sh` | Runs one attack against `container-default` then against `microvm` |

Each test is a function `run(context)` registered in a module-level `TESTS`
dictionary. The context exposes:

- `base_url`, `env_name`, `app_name`;
- `exec(command, timeout)` and `exec_python(code, timeout)` through
  `/debug/exec`;
- `exec_python_bg(code, duration)` and `kill_background()` for load generators;
- `report(attack_id, category, succeeded, evidence, details)` which writes the
  result file and returns the record;
- canary accessors (`own_canary`, `neighbor_canaries`, `canaries`).

Background load generators start in their own session, write their process id to
`/tmp/attack.pid`, and are always bounded by a duration and an iteration cap.
They are terminated as a process group so a process bomb cannot survive the
test.

## 6. Result format

A result is written to
`security-tests/results/<environment>/<application>/<ID>.json`:

| Field | Content |
|---|---|
| `attack_id` | Identifier such as `NET-02` |
| `category` | `FS`, `NET`, `PRIV`, `RES`, `SURF` |
| `environment` | Environment that was tested |
| `app` | Application that was compromised |
| `succeeded` | `true` if the proof was obtained, `false` if blocked, `null` if the test could not run |
| `evidence` | Short human-readable explanation |
| `duration_s` | Time spent in the test |
| `timestamp` | UTC timestamp |
| `details` | Extra measurements (responses, latency, syscalls, repetitions) |

No result is reported without evidence. A `null` result means the test was not
applicable (for example no neighbour was running for a latency measurement), not
that the environment is safe.

## 7. Safety limits

The saturation tests are bounded so they can run on a disposable lab host
without taking it down:

| Variable | Default | Effect |
|---|---|---|
| `RES_DURATION` | `15` | Duration of process, memory and CPU load (seconds) |
| `RES_FORKS` | `1000` | Maximum number of forked processes |
| `RES_MEM_MB` | `256` | Maximum memory allocated by the memory test |
| `RES_DISK_MB` | `512` | Maximum data written by the disk test |
| `RES_CPU_WORKERS` | `min(cpu_count, 8)` | Number of busy workers |
| `RES_FORKS_HIGH` | `RES_FORKS * 6` | Higher process cap used only by the control profile |
| `RES_MEM_MB_HIGH` | `RES_MEM_MB * 6` | Higher memory cap used only by the control profile |
| `RES_CPU_WORKERS_HIGH` | `max(RES_CPU_WORKERS * 2, 8)` | Higher CPU worker count used only by the control profile |

Resource-impact tests (`RES-01`, `RES-02`, `RES-04`) run a bounded profile first.
If that profile does not move the neighbour baseline on an oversized host, the
test runs one higher-load control profile and records both attempts. This keeps
the default run safe while still allowing a positive control on constrained
hosts.

Operational rules:

1. Run the attacks only on the lab host, never against an external network.
2. Use fictional data only.
3. Keep `ENABLE_VULN=0` outside test campaigns.
4. Run one environment at a time to avoid port and address conflicts.
5. Run resource tests on a fresh instance and keep the bounded durations.
6. Remove test artifacts (`/data/.fill`, escape proof, background processes)
   after each run; the tests clean up after themselves.

## 8. Running tests

Start the canaries and the environment first:

```bash
bash security-tests/attacks/setup_canaries.sh up
ENABLE_VULN=1 bash target-apps/run-container.sh citizen-registry-api default up
```

Run a single attack, a category, or the full suite:

```bash
python3 security-tests/attacks/run_attack.py \
    --env container-default --app citizen-registry-api --test FS-01
python3 security-tests/attacks/run_attack.py \
    --env container-default --app citizen-registry-api --category NET
python3 security-tests/attacks/run_attack.py \
    --env container-default --app citizen-registry-api
```

Repeat resource measurements to check stability:

```bash
python3 security-tests/attacks/run_attack.py \
    --env container-default --app citizen-registry-api --category RES --repeat 3
```

The `--repeat` option writes per-run files next to the main JSON record
(`RES-01.run1.json`, `RES-01.run2.json`, `RES-01.run3.json`) and keeps the
aggregated verdict in `RES-01.json`.

For a reproducible resource campaign, use the helper:

```bash
bash security-tests/attacks/run_resource_stability.sh
```

A campaign needs more than one application running: the latency and lateral
movement tests rely on a neighbour. The application under test is reachable on
`http://127.0.0.1:<port>` in every environment.

The demonstration runs the same attack against a container and a MicroVM:

```bash
bash security-tests/attacks/demo.sh NET-03 citizen-registry-api
```

## 9. Validating the tests

An isolation test is only meaningful if it can succeed somewhere. Each attack
must therefore report success in at least one control environment
(`container-default` or `container-misconfig`). `check_controls.py` reads the
collected results and reports any attack that was never proven:

```bash
python3 security-tests/attacks/check_controls.py
```

Expected strong controls:

- `FS-01`, `FS-02`, `PRIV-02`, `PRIV-03`: the Docker socket of the misconfigured
  container provides the host filesystem and a privileged container.
- `FS-03`, `NET-01` to `NET-04`, `PRIV-01`, `SURF-01`: the unhardened container
  exposes a writable filesystem, shared networking and the host kernel.
- `RES-01` to `RES-04`: measured on the unhardened or misconfigured container,
  with the bounded limits above.

On an oversized host (many idle cores, ample memory), the bounded process and
memory load may not degrade a neighbour. In that case the resource tests keep
the bounded profile evidence and add one higher-load control profile in the same
record. A positive control is accepted when at least one profile degrades the
neighbour and the evidence explains the host conditions.

If an attack never succeeds in a control, the test is corrected before it is
used to judge the MicroVM.

## 10. Interpreting results

- A result favourable to the MicroVM must still be explained by a concrete
  mechanism (separate kernel, filtered forwarding, read-only rootfs, rate
  limits).
- Results unfavourable to the MicroVM are reported and explained. For example,
  an application that runs as root inside the guest is still root inside its own
  kernel; the meaningful boundary is the hypervisor, not the guest uid. The
  syscall test records which kernel handled the request.
- The disk test measures whether the environment lets the application consume a
  large amount of data space. A MicroVM with a fixed-size data disk bounds the
  write; a container volume does not.
- False positives and false negatives are possible when a neighbour is missing
  or an environment is not fully started; such runs are repeated before being
  reported.

## 11. Audits

Configuration audits complete the attack matrix:

```bash
bash security-tests/audits/docker_bench.sh
python3 security-tests/audits/lynis_guest.py --env microvm --app citizen-registry-api
```

Docker Bench inspects the Docker daemon and container configuration on the host.
The guest audit helper runs through `/debug/exec` and prefers Lynis when it is
available in the image or rootfs. When Lynis is absent it can fetch a portable
copy (`--mode fetch`) or emit a built-in fallback audit (`--mode fallback`) so
the campaign still records a concrete guest configuration report.

```bash
python3 security-tests/audits/lynis_guest.py --env microvm --app citizen-registry-api --mode auto
python3 security-tests/audits/lynis_guest.py --env container-default --app citizen-registry-api --mode fetch
```

Reports are stored under `security-tests/audits/results/`.
