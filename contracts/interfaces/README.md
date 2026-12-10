# Interfaces

## IStaking

[`IStaking.sol`](IStaking.sol) is the minimal surface `Claim` needs from the Official Staking System. Keeping it narrow lets `Claim` be tested against [`MockStaking`](../mocks/) and keeps the coupling explicit.

| Function | Used by `Claim` for |
| --- | --- |
| `depositMerits(account, amount)` | Opening a locked Merits position after minting `amount` ZREC to the staking contract (§5.5) |
| `genesis()` | Reading the TGE date `t0`, so the Claim window and the staking schedules share one reference (§5.2) |

```mermaid
sequenceDiagram
    participant C as Claim
    participant S as IStaking
    Note over C,S: constructor
    C->>S: genesis()
    S-->>C: t0 (stored as immutable)
    Note over C,S: Merits claim
    C->>S: depositMerits(account, amount)
    Note over S: requires CLAIM_ROLE and the ZREC<br/>already held by the staking contract
```

Implementations: [`Staking`](../Staking.sol) (production), [`MockStaking`](../mocks/MockStaking.sol) (tests).
