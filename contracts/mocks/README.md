# Mocks

Test doubles. **Never deploy them to a live network**: they have no access control.

## MockStaking

[`MockStaking.sol`](MockStaking.sol) implements [`IStaking`](../interfaces/) with no logic beyond bookkeeping, so `Claim` can be tested in isolation.

| Member | Behavior |
| --- | --- |
| `constructor(genesis)` | Stores the `t0` that `Claim` reads |
| `depositMerits(account, amount)` | Adds `amount` to `meritsDeposited[account]`. Anyone can call it |
| `meritsDeposited(account)` | Total recorded for `account` |

```mermaid
flowchart LR
    T[tests/test_claim.py] --> C[Claim]
    C -- depositMerits --> M[MockStaking]
    T -- "assert meritsDeposited(account)" --> M
```

Used by the `mock_staking` and `claim` fixtures in [`tests/conftest.py`](../../tests/conftest.py). Integration tests that need real positions use the `staking` fixture (the actual `Staking` contract) instead.
