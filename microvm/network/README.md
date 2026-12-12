# Network layer for the MicroVMs

This directory holds the networking logic shared by every MicroVM. Each virtual
machine gets its own TAP device, its own `/30` subnet and a dedicated set of
`nftables` rules. The host can reach the application through a loopback port
redirect; the guest cannot reach the host, other MicroVMs or arbitrary external
services.

## Files

| File | Purpose |
|---|---|
| `network.sh` | Creates or removes the TAP device and the `nftables` table for one application. |

All parameters come from `microvm/config/<application>.json` (`runtime` block),
so the network stays consistent with the rest of the VM definition.

## Usage

```bash
bash microvm/network/network.sh <application> up
bash microvm/network/network.sh <application> up basic
bash microvm/network/network.sh <application> down
```

The optional `basic` mode keeps the TAP device, the loopback port redirect and
the masquerading, but does not install the `forward` filtering chain. It is used
by the unhardened baseline (`run-microvm-basic.sh`).

The MicroVM launchers call this script automatically, so it rarely needs to
be invoked by hand (it is useful for debugging or for cleaning up a failed run).

## Topology

```
 host                                  guest (MicroVM)
 ┌───────────────────────────┐         ┌───────────────────────────┐
 │ 127.0.0.1:<port>          │         │ eth0  <guest_ip>/30       │
 │        │ DNAT             │  TAP    │        │                  │
 │        └──────────────► ───┼─────────┼──► application :<port>    │
 │ <host_ip>/30 (gateway)    │         │ default route via host    │
 └───────────────────────────┘         └───────────────────────────┘
```

- One TAP device per application (`runtime.tap`).
- Dedicated `/30` subnet per application (`runtime.host_cidr`, `runtime.guest_ip`).
- The host side is the gateway of the guest.

## Rules applied by `network.sh`

`nftables` uses one table per application, named `microvm_<net_octet>`.

**Filtering (`forward` chain, default policy `drop`)**

- Drop traffic from the TAP towards any private range other than its own.
- Drop traffic that would loop back into the same TAP (VM-to-VM via the host).
- Allow the guest to reach the outside world only through the host (egress
  filtered here and by the MicroVM rate limiters).
- Allow return traffic (`established`, `related`) back to the guest.

**Input filtering (`input` chain)**

- Drop new connections initiated by the guest towards the host, so host
  services other than the loopback port redirect stay unreachable.
- Keep return traffic of the loopback port redirect working by accepting
  `established` and `related` packets on the TAP interface.

**Port redirection (`prerouting` / `output`)**

- `127.0.0.1:<port>` is DNAT-ed to `<guest_ip>:<port>` so the application is
  reachable on the host loopback only.

**Source NAT (`postrouting`)**

- Guest traffic leaving the host is masqueraded.
- Loopback traffic to the guest is SNAT-ed to the host gateway address.

## Isolation guarantees

- The guest cannot initiate connections to the host or to other MicroVMs.
- The guest is reachable only through the explicit loopback port redirect.
- Removing an application (`network.sh <application> down`) deletes its TAP
  device and its `nftables` table, leaving no residual state.
