# MicroVM Environment: Architecture and Hardening

This document describes the MicroVM environment used in this project: how
Firecracker boots a virtual machine, how storage and networking are wired, which
hardening layers are applied on top of the hypervisor, and how to verify them.
It also compares MicroVMs with containers, classical virtual machines and other
sandboxing solutions, and lists the practical limits of the approach.

## 1. What a MicroVM is

A MicroVM is a hardware-virtualized virtual machine built for a single
application and optimized for low overhead and fast startup. It keeps the strong
isolation boundary of a classic VM (a full guest kernel, separate address
spaces, virtual devices mediated by the hypervisor) while removing most of the
device emulation and firmware that a traditional hypervisor carries.

Firecracker is the VMM used here. It relies on KVM for CPU virtualization and
implements a deliberately small device model:

- `virtio-net` for networking,
- `virtio-block` for disks,
- a minimal serial console,
- a REST API over a Unix socket for control.

Each MicroVM runs in its own Firecracker process. There is no shared runtime,
no shared kernel and no daemon that multiplexes several guests: one process
hosts one VM, which keeps the process boundary equal to the isolation boundary.

## 2. Internal architecture

### The VMM process

Firecracker is written in Rust and is a single-purpose binary. For every VM it
creates:

- a control thread that serves the API and manages devices,
- one thread per vCPU,
- dedicated threads for the block and network devices.

The process owns the guest memory (allocated with `mmap`) and the KVM file
descriptor. Because the device model is minimal, the attack surface exposed to
the guest is much smaller than a full emulator such as QEMU.

### The control API

The VM is described and driven entirely through a JSON API served on a Unix
socket. Typical calls:

| Endpoint | Purpose |
|---|---|
| `PUT /boot-source` | kernel image and kernel command line |
| `PUT /machine-config` | vCPU count, memory size |
| `PUT /drives/<id>` | root and data block devices |
| `PUT /network-interfaces/<id>` | TAP device and MAC address |
| `PUT /actions` (`InstanceStart`) | start the guest |

In this project every VM is described by a JSON file under `microvm/config/`
(processors, memory, kernel, disks, network, hardening limits). The launchers
read that file and translate it into API calls, so the VM definition lives in
one place and is not duplicated in code.

### Boot sequence

1. The VMM opens the kernel image and the disks.
2. `InstanceStart` resets the vCPU and loads the kernel.
3. The guest kernel runs `/sbin/app-init` (set through `init=` on the command
   line), which:
   - brings up the loopback interface,
   - configures `eth0` with the guest address and the gateway,
   - mounts the writable data disk,
   - replaces itself with the application (gunicorn).
4. The application listens on its port and answers `GET /health`.

## 3. Storage model

Each VM has two disks:

- a **root filesystem** built from the application container image and
  exported to an `ext4` image. It is attached **read-only**
  (`is_read_only: true`): the running guest cannot modify its own code or
  binaries.
- a **data disk**, attached read-write, used for the application's persistent
  state (databases, uploads, reports). It is separate from the root filesystem
  so that code and data have different lifecycles.

The root filesystem is reproducible: it is produced from the same image the
container variant uses, so the application code, dependencies and user account
are identical across environments.

## 4. Networking

Each VM gets:

- its own TAP device attached to Firecracker,
- its own `/30` subnet with the host as gateway,
- a set of `nftables` rules that both filter and redirect traffic.

The host reaches the application only through a loopback port redirect
(`127.0.0.1:<port>` is DNAT-ed to the guest address). The guest cannot open
connections to the host, to other MicroVMs, or to arbitrary external services:
the `forward` chain defaults to `drop` and only allows the guest's own egress
and the return traffic.

The networking logic is isolated in `microvm/network/network.sh`, which reads
the per-application `runtime` block from the JSON config and creates or removes
the TAP device and the `nftables` table. Both launchers call it, so there is a
single implementation of the network rules.

## 5. Hardening model

Hardening is layered. Each layer removes a class of access even if another one
is bypassed.

### 5.1 The jailer

The jailer prepares a constrained environment and then executes Firecracker
inside it with dropped privileges:

- **chroot**: the process sees only the jail directory (kernel, disks, device
  nodes, socket, log). The host filesystem is not reachable.
- **new mount namespace**: the jail's mounts are private to the VM process.
- **new PID namespace**: Firecracker becomes PID 1 of its own PID namespace; it
  cannot see or signal host processes, and host processes address it through a
  single host PID.
- **dedicated user**: the process runs as a non-root, unprivileged `uid/gid`
  (no login shell, no home). A compromise of the VMM does not give root.
- **capabilities dropped**: the effective capability set is empty
  (`CapEff = 0`).
- **resource limits**: file descriptor limits are applied through
  `setrlimit` before `exec`.
- **cgroups v2**: the process is placed in a dedicated leaf cgroup with CPU,
  memory and PID limits.

### 5.2 cgroups v2 limits

A dedicated leaf cgroup enforces:

| Controller | Meaning |
|---|---|
| `cpu.max` | CPU bandwidth quota (quota per period) |
| `memory.max` | hard memory ceiling for the VM process |
| `pids.max` | maximum number of host tasks (threads/processes) |

The memory limit must exceed the guest RAM size, because the account includes
the VMM overhead in addition to the guest memory. The limit is therefore set a
bit above `mem_size_mib`.

### 5.3 seccomp

Firecracker installs a seccomp-BPF filter that restricts the system calls each
of its threads may issue. The filter is applied by the VMM itself (release
builds ship a default profile per thread). After the guest has started, the
main thread reports `Seccomp: 2` and at least one active filter in
`/proc/<pid>/status`.

### 5.4 Read-only root filesystem

The root disk is attached read-only, so the guest cannot persist changes to its
own binaries or configuration. Persistence is limited to the separate data
disk, which is a different trust boundary.

### 5.5 Disk and network rate limiters

Firecracker supports token-bucket rate limiters on block devices and network
interfaces:

- the data disk has a bandwidth limiter (`rate_limiter`),
- the network interface has independent receive and transmit limiters
  (`rx_rate_limiter`, `tx_rate_limiter`).

Each bucket is defined by `size` (bytes), `one_time_burst` and `refill_time`
(milliseconds). This bounds the I/O a compromised application can generate,
protecting neighbouring workloads and the host.

### 5.6 Minimal guest services

The guest does not run an init system, a shell daemon, SSH, cron or any other
service. The only process tree is: kernel -> `app-init` -> the application.
There is no remote login path inside the guest and no background service to
disable, because none is installed.

## 6. Hardening checklist

The following controls can be verified on a running VM with
`microvm/scripts/verify-hardening.sh <application>`.

| Control | Expected | How it is verified |
|---|---|---|
| Dedicated non-root user | `Uid` equals the configured unprivileged id | `/proc/<pid>/status` |
| Empty capability set | `CapEff = 0000000000000000` | `/proc/<pid>/status` |
| seccomp enforced | `Seccomp: 2` and filter count >= 1 | `/proc/<pid>/status` |
| chroot / jail | process root differs from host root | `readlink /proc/<pid>/root` |
| Jail contents | kernel and disks present inside jail | jail root listing |
| Mount namespace | different from host mount namespace | `/proc/<pid>/ns/mnt` |
| PID namespace | different from host PID namespace | `/proc/<pid>/ns/pid` |
| Dedicated cgroup | process in `/firecracker/<application>` | `/proc/<pid>/cgroup` |
| CPU limit | `cpu.max` equals configured quota | cgroup file |
| Memory limit | `memory.max` equals configured ceiling | cgroup file |
| PID limit | `pids.max` equals configured value | cgroup file |
| Root filesystem read-only | root drive `is_read_only: true` | config |
| Disk rate limiter | data drive has a bandwidth bucket | config |
| Network rate limiters | interface has `rx`/`tx` buckets | config |
| Network isolation | host/VM egress filtered, only port redirect | `nftables` rules |
| Minimal services | only the application runs in the guest | guest process tree |

## 7. Comparison with other isolation mechanisms

| Mechanism | Isolation boundary | Overhead | Boot time | Typical use |
|---|---|---|---|---|
| Container (runc) | shared host kernel, namespaces + cgroups | very low | milliseconds | dense, trusted or low-risk workloads |
| Classic VM (QEMU/KVM) | full guest kernel, large device model | high | seconds | general purpose, rich devices |
| MicroVM (Firecracker) | full guest kernel, minimal device model | low | ~tens of ms | single-purpose, untrusted workloads |
| gVisor | user-space kernel, syscall interception | moderate | fast | stronger-than-container isolation with kernel compatibility |
| Kata Containers | lightweight VM behind a container runtime | moderate to high | ~hundreds of ms | container tooling with VM isolation |
| Unikernel | single address space, app compiled as kernel | very low | very fast | purpose-built, statically adapted applications |

Key differences for this project:

- **vs containers**: a container shares the host kernel, so a kernel exploit or
  a privileged misconfiguration crosses the boundary. A MicroVM keeps a full
  guest kernel and KVM boundary, so kernel-level compromise of the guest does
  not directly reach the host.
- **vs classic VMs**: a MicroVM removes firmware, a general device model and
  most emulated hardware. The result is a much smaller attack surface, lower
  memory footprint and faster startup, at the cost of limited device support.
- **vs gVisor / Kata**: those aim to run unmodified container images with
  different trade-offs. Here the goal is a minimal, single-application VM with
  a hardened jailer and explicit resource limits.

## 8. Limits and trade-offs

- **Host kernel is in the trusted base**: KVM and the host kernel mediate the
  boundary. Kernel vulnerabilities and hardware side channels (e.g. speculative
  execution) must be mitigated at the host level (microcode, kernel patches).
- **Limited device model**: no GPU, no complex PCI, no USB. Workloads needing
  rich hardware cannot run unchanged.
- **Compatibility**: the guest needs a compatible kernel and a root filesystem
  that boots with the provided `init`. Applications that require a full init
  system or exotic kernel features need adaptation.
- **Operational cost of the jailer**: preparing the jail requires privileges
  (root) to create namespaces, cgroups and the chroot. The VMM itself then runs
  unprivileged, but the launch path is privileged.
- **Memory overhead vs guest size**: the cgroup memory ceiling must cover guest
  RAM plus VMM overhead, which is small but not zero.
- **No built-in orchestration**: scheduling, scaling and multi-tenant
  placement must be provided by an external layer.

## 9. Operations

### 9.1 Building images

`microvm/scripts/build-rootfs.sh <application>` exports the application image,
converts it to an `ext4` root filesystem, installs the init script, and creates
the separate data image.

### 9.2 Running a VM

Three launchers are provided:

- `microvm/scripts/run-microvm-basic.sh <application> up|down` runs Firecracker
  directly with no network filtering and no I/O rate limiters. It is the
  unhardened baseline used to show what the hardening controls add.
- `microvm/scripts/run-microvm.sh <application> up|down` runs Firecracker
  directly on the host, without the jailer, but keeps the filtered network and
  the rate limiters.
- `microvm/scripts/run-microvm-jailed.sh <application> up|down` runs
  Firecracker through the jailer with chroot, namespaces, cgroups v2, the
  unprivileged user and rate limiters. This is the hardened mode.

The `POST /debug/exec` endpoint is disabled by default. To enable it without
rebuilding the root filesystem, set `"enable_vuln": true` in the application's
`runtime` block, or launch with `ENABLE_VULN=1`. The launcher then appends
`LAB_VULN=1` to the kernel command line, and the init script exports
`ENABLE_VULN=1` to the application.

All of them wait for `GET /health` and clean up the VM, the TAP device and the
`nftables` rules on `down`.

### 9.3 Logs and metrics

For each application, the launchers write under `microvm/logs/<application>/`:

| File | Content |
|---|---|
| `firecracker.log` | Firecracker structured log |
| `firecracker.stdout.log` | direct-mode console output |
| `jailer.out` | jailer output for the hardened mode |
| `metrics.json` | startup and hardening metrics |

`metrics.json` records the application, the mode, the start timestamp, the time
to health in milliseconds, the process id, the effective uid, the seccomp mode,
and, in hardened mode, the jail root and the enforced cgroup limits.

### 9.4 Verifying hardening

```bash
microvm/scripts/verify-hardening.sh <application>
```

prints a `PASS`/`FAIL` line for each control of the checklist and exits
non-zero if any check fails.

## 10. References

- A. Agache et al., *Firecracker: Lightweight Virtualization for Serverless
  Applications*, NSDI 2020.
- Firecracker documentation: <https://firecracker-microvm.github.io/>
- Firecracker `jailer` and seccomp documentation (GitHub repository docs).
- NIST SP 800-190, *Application Container Security Guide* (for the container
  comparison baseline).
- OWASP Top 10 (for the application-level threat context).
