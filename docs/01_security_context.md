# Security Context and Target Applications

## Context

Sensitive workloads that process personal or confidential data need isolation
controls that limit the impact of an application compromise. A compromised
service should not be able to read other workloads' data, reach internal
services, gain host-level privileges, or exhaust shared resources.

## Security risks

| Risk | Impact on a sensitive workload |
|---|---|
| Application vulnerabilities | Command injection, SQL injection, unsafe file handling, or insecure endpoints can give an attacker code execution inside the workload. |
| Data exposure | Personal records, documents, or imported datasets can be read or exfiltrated. |
| Privilege escalation | A workload process may gain excessive privileges inside its runtime or reach privileged interfaces. |
| Isolation failure | A compromise may cross the runtime boundary and access host files or controls. |
| Lateral movement | A compromised workload may discover or call neighbouring services on internal networks. |
| Resource exhaustion | CPU, memory, disk, or process pressure can degrade co-located workloads. |
| Supply-chain risk | Vulnerable base images or dependencies can introduce exploitable weaknesses. |
| Insufficient auditability | Missing logs and traceability make abuse harder to detect and investigate. |

## Target applications

Three small Flask applications represent different data and risk profiles. All
use fictional data and expose the same operational contract (`/health`, `/data`
storage, stdout logs, and an optional debug execution endpoint enabled only for
controlled tests).

| Application | Role | Main security concern | Host port |
|---|---|---|---|
| `citizen-registry-api` | REST API backed by SQLite for citizen records and token authentication | Personal data exposure and query/input abuse | 8001 |
| `document-vault` | Document upload, listing, metadata, and download service | Unsafe file handling and uncontrolled file access/storage growth | 8002 |
| `reporting-service` | CSV import and statistics/report generation service | Untrusted file parsing and resource consumption | 8003 |

### Selection rationale

The three applications cover distinct sensitive-data workflows:

- structured personal records with authentication and role checks;
- file ingestion and retrieval with filename/content validation;
- user-supplied data processing with CPU, memory, and disk cost.

This combination exercises filesystem, network, privilege, and resource
isolation with the same test harness.

## Common assumptions

- The workload is already compromised and can execute shell commands through a
  controlled test endpoint enabled only during campaigns.
- The same application image and data model are used across compared
  environments; only the isolation/runtime configuration changes.
- Secrets used as proof are canary values placed outside the workload's
  legitimate access path.
- The evaluation focuses on isolation and configuration behavior, not on finding
  new vulnerabilities in the hypervisor or kernel.

## Threat model

Detailed STRIDE threat models for the three applications are documented in
`docs/theory/03_stride_threat_model.md`. That model defines assets, trust
boundaries, expected controls, and the tests used as evidence.
