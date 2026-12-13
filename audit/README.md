# Audits

Internal security reviews of the contracts. They **do not replace** the independent audit required before production (§10.1).

| Report | Date | Scope | Result |
| --- | --- | --- | --- |
| [`AUDIT-01.md`](AUDIT-01.md) | 2026-11-10 | ZDAO, ZREC, Claim, Staking, deploy script, Merkle tooling | 10 findings: 8 fixed, 2 accepted risks, informational items partly open |

## Process

```mermaid
flowchart LR
    A[Manual review<br/>vs spec §8, §11] --> P[PoC per finding<br/>xfail strict]
    B[Slither] --> T[Triage]
    C[Differential fuzzing] --> T
    D[Stateful invariants] --> T
    T --> P
    P --> F{Decision}
    F -- fix --> X[Code change<br/>PoC becomes regression test]
    F -- accept --> Y[Documented risk<br/>PoC stays xfail strict]
```

Executable suites: [`tests/audit/`](../tests/audit/).

## Reproduce

```bash
.venv/bin/ape test tests/audit -rxX

python3 -m venv /tmp/slither-venv && /tmp/slither-venv/bin/pip install slither-analyzer
/tmp/slither-venv/bin/slither contracts/ --solc ~/.solcx/solc-v0.8.38 \
  --solc-remaps "@openzeppelin=$HOME/.ape/packages/projects/OpenZeppelin_openzeppelin-contracts/5_2_0" \
  --filter-paths "openzeppelin|mocks" --exclude-informational --exclude-optimization
```

Slither is kept in its own virtualenv to avoid dependency conflicts with Ape.
