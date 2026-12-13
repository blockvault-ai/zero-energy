# Tests

Python tests run with `ape test` (pytest + Ape fixtures). Each test runs on a chain snapshot, so session-scoped deployments are shared but state changes never leak between tests.

## Run

```bash
.venv/bin/ape test                                   # all suites, local EthTester
.venv/bin/ape test tests/test_staking.py             # one file
.venv/bin/ape test tests/test_claim.py::test_double_claim_reverts
.venv/bin/ape test tests/audit -rxX                  # audit suites, show xfail reasons

./scripts/start_fork.sh &                            # Base mainnet fork
.venv/bin/ape test --network base:mainnet-fork:foundry
pkill -f "anvil --fork-url"
```

The audit suites need `hypothesis` (`.venv/bin/pip install hypothesis`).

## Layout

| Path | Covers | Tests |
| --- | --- | --- |
| [`test_zdao.py`](test_zdao.py) | Decimals, MAX_SUPPLY, staking reserve split, burn semantics, roles | 14 |
| [`test_zrec.py`](test_zrec.py) | Decimals, origin accounting, origin-bound minter roles | 11 |
| [`test_claim.py`](test_claim.py) | Presale ZDAO/ZREC, Merits, proofs, window, odd trees, root governance | 15 |
| [`test_staking.py`](test_staking.py) | Reward math, positions, withdrawals, vesting, ceilings, parameters, pause, Claim integration | 56 |
| [`test_fork.py`](test_fork.py) | End-to-end claim on a Base mainnet fork (skipped elsewhere) | 2 |
| [`audit/`](audit/) | Differential fuzzing, stateful invariants, exploit regressions | 23 |
| [`utils/`](utils/) | Merkle tree generator shared by tests | — |
| [`conftest.py`](conftest.py) | Fixtures | — |

## Fixtures

```mermaid
flowchart TB
    A[admin · accounts 0] --> ZD[zdao]
    A --> ZR[zrec]
    M[minter · accounts 1] -. MINTER_ROLE .-> ZD
    M -. "GENESIS + ENERGY minter" .-> ZR
    ZD --> ST[staking<br/>real Staking]
    ZR --> ST
    M -. CLAIM_ROLE .-> ST
    ST -. "stakingMinter" .-> ZD
    MS["mock_staking<br/>MockStaking"] --> CL[claim]
    ZD --> CL
    ZR --> CL
```

| Fixture | Value |
| --- | --- |
| `admin` | `accounts[0]`, admin of every test contract, also governance and root setter for `claim` |
| `minter` | `accounts[1]`; emulates Claim and Energy Issuance (holds ZDAO `MINTER_ROLE`, both ZREC minter roles, Staking `CLAIM_ROLE`) |
| `alice`, `bob` | `accounts[2]`, `accounts[3]` — participants |
| `treasury`, `burn_vault`, `dev_fund` | `accounts[4..6]` — fee recipients |
| `zdao`, `zrec` | Fresh tokens |
| `staking` | Real `Staking`, genesis = fixture time, set as ZDAO `stakingMinter` |
| `mock_staking`, `claim` | `Claim` wired to `MockStaking` |
| `deploy_claim(project, admin, zdao, zrec, staking)` | Helper: a `Claim` wired to any staking contract (used for real-Staking integration) |

## Conventions

- **Units**: tests use `ZREC = 10**3`, `ZDAO = 10**8`; Merkle leaves use whole tokens.
- **Time travel**: `chain.pending_timestamp = t` sets the next transaction's time; `chain.mine(timestamp=t)` mines a block at `t` before calling a view.
- **Expected values** for rewards are computed with `staking.rewardFor(...)` or the exact model in [`audit/model.py`](audit/model.py), never with floats.
- **Accepted risks** are `xfail(strict=True)` tests that assert the secure behavior: if the behavior changes, the suite fails and the marker must be reviewed.
