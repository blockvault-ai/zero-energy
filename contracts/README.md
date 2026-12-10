# Contracts

Solidity `0.8.38`, EVM `cancun`, OpenZeppelin Contracts `5.2.0`, built with Ape (`ape-solidity`). Target network: **Base**.

Every rule below references the authoritative specification in [`../docs`](../docs) (section numbers such as `§6.2`, invariants such as `I-3`).

## Contents

| File | Contract | Role in the protocol | Spec |
| --- | --- | --- | --- |
| [`ZDAO.sol`](ZDAO.sol) | `ZDAO` | Governance and incentive token, hard-capped at 1B | §2 |
| [`ZREC.sol`](ZREC.sol) | `ZREC` | Energy asset (1 ZREC = 1 MWh), no cap, accounting by origin | §3 |
| [`Claim.sol`](Claim.sol) | `Claim` | Genesis Claim: resolves Presale (TOKEN ZERO) and Merits allocations from a Merkle root | §5 |
| [`Staking.sol`](Staking.sol) | `Staking` | Official Staking System: deposit ZREC, earn ZDAO | §6 |
| [`governance/`](governance/) | `ZeroTimelock` | Holds every admin right; all changes are queued publicly | §8.3 |
| [`interfaces/`](interfaces/) | `IStaking` | What `Claim` needs from `Staking` | — |
| [`mocks/`](mocks/) | `MockStaking` | Test double. **Never deploy** | — |

Not implemented yet: Energy Issuance (§4), Energy Certification NFT (§3.7), Treasury multisig (§10.3), Energy Oracles registry (§4.3), DAO voting (§8.1).

## System overview

```mermaid
flowchart LR
    P[Participant]
    C[Claim]
    D["ZDAO<br/>8 decimals · max 1B"]
    R["ZREC<br/>3 decimals · no cap"]
    S[Staking]
    F["Fee sinks<br/>treasury · burn vault · dev fund"]

    P -- "claim(amount, kind, asZrec, proof)" --> C
    C -- "mint: Presale as ZDAO" --> D
    C -- "mint: Presale / Merits as ZREC" --> R
    C -- "depositMerits" --> S
    P -- "deposit · withdraw ZREC" --> S
    S -- "mintStakingReward" --> D
    S -- "2% immediate-withdrawal fee in ZREC" --> F
```

Every contract is administered by `ZeroTimelock`; see [Permissions](#permissions).

## Permissions

State after [`scripts/deploy.py`](../scripts/deploy.py). No minting permission is held by an individual (§8.2); the deployer ends with no role.

| Contract | Role | Holder | Allows |
| --- | --- | --- | --- |
| `ZDAO` | `DEFAULT_ADMIN_ROLE` | Timelock | Grant/revoke `MINTER_ROLE`, set `stakingMinter` once |
| `ZDAO` | `stakingMinter` (address, set once) | `Staking` | `mintStakingReward` against the 500M reserve |
| `ZDAO` | `MINTER_ROLE` | `Claim` (+ future strategic issuance) | `mint`, limited to the non-staking 500M |
| `ZREC` | `DEFAULT_ADMIN_ROLE` | Timelock | Grant/revoke minter roles |
| `ZREC` | `GENESIS_MINTER_ROLE` | `Claim` | Mint with origin `PRESALE` or `MERITS` |
| `ZREC` | `ENERGY_MINTER_ROLE` | *unassigned* (future Energy Issuance) | Mint with origin `ENERGY` |
| `Claim` | `DEFAULT_ADMIN_ROLE` | Timelock | `updateMerkleRoot` |
| `Claim` | `ROOT_SETTER_ROLE` | Root operator | `setMerkleRoot` once, then the role is revoked automatically |
| `Staking` | `DEFAULT_ADMIN_ROLE` | Timelock | Role management, `extendPause` |
| `Staking` | `PARAMS_ROLE` | Timelock | Fee, fee split, recipients, withdrawal timing (within ranges) |
| `Staking` | `PAUSER_ROLE` | Protocol Committee | `pause` (≤ 72 h, then 7-day cooldown), `unpause` |
| `Staking` | `CLAIM_ROLE` | `Claim` | `depositMerits` |

```mermaid
flowchart TB
    G["GOVERNANCE<br/>proposer + executor"] --> T[ZeroTimelock<br/>48h minimum delay]
    K[Protocol Committee] -- PAUSER_ROLE --> S
    O[Root operator] -- "ROOT_SETTER_ROLE (one shot)" --> C
    T -- DEFAULT_ADMIN_ROLE --> D[ZDAO]
    T -- DEFAULT_ADMIN_ROLE --> R[ZREC]
    T -- "DEFAULT_ADMIN_ROLE · PARAMS_ROLE" --> S[Staking]
    T -- DEFAULT_ADMIN_ROLE --> C[Claim]
    C -- MINTER_ROLE --> D
    C -- GENESIS_MINTER_ROLE --> R
    C -- CLAIM_ROLE --> S
    S -- stakingMinter --> D
```

## Units

| Asset | Decimals | Minimum unit | Note |
| --- | --- | --- | --- |
| ZREC | 3 | 0.001 ZREC = 1 kWh | 1 ZREC = 1 MWh (§3.1) |
| ZDAO | 8 | 0.00000001 ZDAO | |

- Merkle leaves store amounts in **whole tokens** (1 TOKEN ZERO = 1 ZDAO = 1 ZREC). `Claim` scales: ZDAO `× 1e8`, ZREC `× 1e3`.
- Staking converts with `DECIMALS_FACTOR = 1e5`: 1 ZREC unit staked one full year earns 1e5 ZDAO units, i.e. **1 ZREC → 1 ZDAO per year 1**.
- All rounding is down (in favor of the protocol), except the immediate-withdrawal fee, which rounds up.

---

## ZDAO

ERC-20 + `ERC20Burnable` + `AccessControl`. Anyone can burn their own ZDAO.

### Supply model

The 1B cap is split in two independent budgets. The staking half is enforced inside the token, so it does not depend on the staking code being correct (§11.1).

```mermaid
flowchart TB
    M["MAX_SUPPLY · 1,000,000,000 ZDAO<br/>checked on every mint (I-1)"]
    M --> R["Staking reserve · 500,000,000<br/>only stakingMinter can mint<br/>stakingMinted only grows (I-3)"]
    M --> N["Non-staking room · 500,000,000<br/>MINTER_ROLE: Claim Presale, strategic<br/>burning gives room back (I-2)"]
```

```
nonStakingCapacity = MAX_SUPPLY − totalSupply − (STAKING_RESERVE − stakingMinted)
```

Worked example:

| Step | totalSupply | stakingMinted | nonStakingCapacity |
| --- | --- | --- | --- |
| Start | 0 | 0 | 500M |
| Claim mints 200M Presale ZDAO | 200M | 0 | 300M |
| Staking mints 50M rewards | 250M | 50M | 300M |
| Holders burn 30M | 220M | **50M** (unchanged) | 330M |

Burning returns capacity to `MAX_SUPPLY` and to non-staking minters, but never to the staking reserve: `stakingMinted` is not reduced.

### Functions

| Function | Access | Behavior |
| --- | --- | --- |
| `setStakingMinter(addr)` | admin | Binds the reserve to `Staking`. Irreversible, one call |
| `mint(to, amount)` | `MINTER_ROLE` | Reverts `staking reserve protected` if `amount > nonStakingCapacity()` |
| `mintStakingReward(to, amount)` | `stakingMinter` | `stakingMinted += amount`, reverts above 500M |
| `burn` / `burnFrom` | holder | Standard OpenZeppelin |
| `nonStakingCapacity()` | view | See formula above |

---

## ZREC

ERC-20 + `AccessControl`, no supply cap. One fungible token: provenance is accounting only, restrictions live in staking positions (I-6, §3.2).

The minting role depends on the declared origin, so a Genesis minter cannot inflate the Energy aggregate (§3.4):

```mermaid
flowchart LR
    G[GENESIS_MINTER_ROLE<br/>Claim] -- "Origin.PRESALE" --> Z[ZREC.mint]
    G -- "Origin.MERITS" --> Z
    E[ENERGY_MINTER_ROLE<br/>future Energy Issuance] -- "Origin.ENERGY" --> Z
    Z --> I["issued[origin] += amount<br/>event Minted(to, amount, origin)"]
```

| Function | Access | Behavior |
| --- | --- | --- |
| `mint(to, amount, origin)` | role for that origin | Mints and adds to `issued[origin]` |
| `issued(origin)` | view | Cumulative ZREC issued per origin (`0` Presale, `1` Merits, `2` Energy) |

ZREC has no burn function yet; it will be needed by the Energy Certification NFT (§3.7).

---

## Claim

Resolves each Genesis allocation exactly once (I-5), during a 6-month window from the TGE.

### Inputs

- **Leaf**: `keccak256(bytes.concat(keccak256(abi.encode(account, amount, kind))))` — OpenZeppelin `StandardMerkleTree` format. Generator: [`tests/utils/merkle.py`](../tests/utils/).
- **One allocation per `(account, kind)`**. Consumption is stored as `claimed[account][kind]`, independent of the tree layout, so republishing the root can never re-enable a consumed allocation.
- **`t0`** is read from `staking.genesis()` at construction. Window: `t0 ≤ now ≤ t0 + 180 days`. After it, claims revert unconditionally (Milestone 1, §8.6).

### Root lifecycle

```mermaid
stateDiagram-v2
    [*] --> Unset
    Unset --> Published: setMerkleRoot(root)<br/>ROOT_SETTER_ROLE, once, role revoked
    Published --> Published: updateMerkleRoot(root)<br/>timelock only, emits MerkleRootUpdated
    note right of Published
        claimed[account][kind] survives every update
    end note
```

### Claim flow

```mermaid
sequenceDiagram
    participant U as Participant
    participant C as Claim
    participant D as ZDAO
    participant R as ZREC
    participant S as Staking

    U->>C: claim(amount, kind, asZrec, proof)
    C->>C: window open · root set · not claimed · proof valid
    C->>C: claimed[msg.sender][kind] = true
    alt Presale, asZrec = false
        C->>D: mint(user, amount × 1e8)
    else Presale, asZrec = true
        C->>R: mint(user, amount × 1e3, PRESALE)
    else Merits (asZrec must be true)
        C->>R: mint(Staking, amount × 1e3, MERITS)
        C->>S: depositMerits(user, amount × 1e3)
        Note over S: new MERITS position<br/>6-month cliff, earns from day one
    end
    C-->>U: event Claimed
```

| Allocation | Choice | Result |
| --- | --- | --- |
| Presale (TOKEN ZERO) | ZDAO | Free ZDAO to the participant (§5.4) |
| Presale (TOKEN ZERO) | ZREC | Free ZREC to the participant, no lock |
| Merits | ZREC only | ZREC locked in a Merits staking position (§5.5) |

### Reverts

| Message | Cause |
| --- | --- |
| `Claim: window closed` | Before `t0` or after `t0 + 180 days` |
| `Claim: root not set` | Root not published yet |
| `Claim: already claimed` | This `(account, kind)` was consumed |
| `Claim: invalid proof` | Wrong amount, kind, caller or proof |
| `Claim: merits must be ZREC` | Merits with `asZrec = false` |

---

## Staking

ZREC is deposited, ZDAO is earned. The only path to the 500M reward reserve (§6).

### Positions

Every deposit is an independent position with its own age (§6.4).

| Field | Meaning |
| --- | --- |
| `owner`, `kind` | `FREE` (voluntary deposit) or `MERITS` (created by `Claim`) |
| `start` | Age reference for rewards and Merits vesting. Never reset |
| `lastUpdate` | Last reward settlement |
| `amount` | Earning principal |
| `requested` | Principal reserved by a pending withdrawal request. **Does not earn** |
| `initialAmount`, `withdrawn` | Merits vesting base and principal already paid out |
| `owed`, `claimed` | Accrued ZDAO not minted yet / ZDAO minted to the owner |

```mermaid
flowchart LR
    IN["deposit (FREE)<br/>depositMerits (MERITS)"] --> A["amount<br/>earning"]
    A -- requestWithdrawal --> Q["requested<br/>not earning"]
    Q -- cancelWithdrawal --> A
    Q -- "executeWithdrawal<br/>within window · 0% fee" --> OUT[owner wallet]
    A -- "withdrawImmediate<br/>fee rounded up" --> OUT
    A -- "withdrawImmediate fee" --> FEE[fee sinks]
    A -. accrues .-> OW[owed ZDAO]
    OW -- "claimRewards<br/>≤ minting capacity" --> CL[claimed ZDAO in wallet]
```

`totalStaked` = Σ (`amount` + `requested`) = ZREC held by the contract.

### Reward model (§6.2, I-11)

Linear in time, with an annual rate that halves each year of the position's age: 100%, 50%, 25%, …

$$reward = amount \cdot \sum_{n \ge 1} \frac{t_n}{Y \cdot 2^{\,n-1}}$$

`rewardFor(amount, elapsed)` uses the closed form, with `k` full years and remainder `rem`:

$$reward = amount \cdot 10^5 \cdot \frac{(2^{k+1}-2)\,Y + rem}{Y \cdot 2^k}$$

```mermaid
%%{init: {"themeVariables": {"xyChart": {"plotColorPalette": "#B88A2E"}}}}%%
xychart-beta
    title "Cumulative ZDAO per 1 ZREC staked"
    x-axis "Years in staking" [0, 1, 2, 3, 4, 5]
    y-axis "ZDAO" 0 --> 2
    line [0, 1, 1.5, 1.75, 1.875, 1.9375]
```

| Staked | Time | Reward |
| --- | --- | --- |
| 1,000 ZREC | 6 months | 500 ZDAO |
| 1,000 ZREC | 1 year | 1,000 ZDAO |
| 1,000 ZREC | 2 years | 1,500 ZDAO |
| 1,000 ZREC | 3 years | 1,750 ZDAO |

Accrual stops after 64 years (the remainder is below 2⁻⁶³ of the principal), so the total stays below 2× principal.

**Settlement.** Before any change of `amount`, the position books `rewardFor(amount, now − start) − rewardFor(amount, lastUpdate − start)` into `owed`. The differences telescope, so claiming often or withdrawing in parts never yields more than holding (verified by [`tests/audit`](../tests/audit/)).

### Issuance limits (§6.3, I-3, I-4)

```
mintingCapacity = min( yearCeiling(y) − yearMinted[y],
                       500M − stakingMinted,
                       MAX_SUPPLY − totalSupply )
yearCeiling(y)  = 250M >> y        (y = 0-based year since genesis)
```

```mermaid
%%{init: {"themeVariables": {"xyChart": {"plotColorPalette": "#B88A2E"}}}}%%
xychart-beta
    title "Annual minting ceiling (millions of ZDAO)"
    x-axis ["Year 1", "Year 2", "Year 3", "Year 4", "Year 5"]
    y-axis "Millions of ZDAO" 0 --> 260
    bar [250, 125, 62.5, 31.25, 15.625]
```

The ceiling is a **hard cap at mint time**: `claimRewards` mints at most `mintingCapacity`; the rest stays in `owed` and can be minted against a later year's ceiling. Example with 300M ZREC staked from genesis and never withdrawn:

| Year | Accrued in the year | Ceiling | Minted if claimed in time | Owed carried |
| --- | --- | --- | --- | --- |
| 1 | 300M | 250M | 250M | 50M |
| 2 | 150M | 125M | 125M | 75M |
| 3 | 75M | 62.5M | 62.5M | 87.5M |

Accepted risks (see [`../audit/AUDIT-01.md`](../audit/AUDIT-01.md)): the ceiling is first-come-first-served within a year (AUD-06), and `owed` can exceed the remaining reserve (AUD-10). Neither can break the 500M reserve or the yearly ceiling.

### Merits vesting (§5.5)

Measured from the position's `start` (the claim date). No principal can leave during the 6-month cliff, by either withdrawal route; then 2% of the initial allocation per completed month (`MONTH = 365 days / 12`).

```mermaid
%%{init: {"themeVariables": {"xyChart": {"plotColorPalette": "#2E7DB8"}}}}%%
xychart-beta
    title "Merits principal available (% of initial allocation)"
    x-axis "Months since claim" [0, 4, 8, 12, 16, 20, 24, 28, 32, 36, 40, 44, 48, 52, 56]
    y-axis "Available %" 0 --> 100
    line [0, 0, 4, 12, 20, 28, 36, 44, 52, 60, 68, 76, 84, 92, 100]
```

`withdrawable = vested − withdrawn − requested`. Rewards accrue on the whole position from day one and are free to claim at any time (§6.5).

### Withdrawals (§6.6)

```mermaid
sequenceDiagram
    participant U as Owner
    participant S as Staking

    rect rgb(235, 245, 255)
    Note over U,S: Requested · 0% fee
    U->>S: requestWithdrawal(id, amount)
    Note over S: amount → requested (stops earning)<br/>executableAt = now + 14 d<br/>expiresAt = executableAt + 3 d
    U->>S: executeWithdrawal(id) within the window
    S-->>U: amount ZREC
    Note over U,S: expired or changed mind → cancelWithdrawal(id)
    end

    rect rgb(255, 243, 230)
    Note over U,S: Immediate · fee on principal
    U->>S: withdrawImmediate(id, amount)
    S-->>U: amount − fee
    S-->>S: fee split to treasury, burn vault, dev fund, LP
    end
```

One active request per position. The immediate fee is `ceil(amount × immediateFeeBps / 10,000)`; the treasury receives any rounding dust.

```mermaid
pie showData title Immediate-withdrawal fee split (initial)
    "DAO Treasury" : 40
    "ZDAO acquisition and burn (burn vault)" : 40
    "Development and infrastructure" : 20
```

### Emergency pause (§8.4)

```mermaid
stateDiagram-v2
    [*] --> Active
    Active --> Paused: pause(d ≤ 72h) · Committee
    Paused --> Paused: extendPause(≤ 72h) · DAO timelock
    Paused --> Cooldown: expiry or unpause()
    Cooldown --> Active: after 7 days
```

During the cooldown nobody can pause: the Committee is blocked by `PAUSE_COOLDOWN` and `extendPause` requires an active pause. Every extension goes through the timelock, so the DAO must queue it at least 48 h before the pause would end.

| Blocked while paused | Never blocked |
| --- | --- |
| `deposit`, `claimRewards`, `requestWithdrawal`, `executeWithdrawal`, `withdrawImmediate` | `depositMerits` (Merits claims keep working), `cancelWithdrawal`, governance setters |

A withdrawal window that falls inside a pause can expire; recover it with `cancelWithdrawal` and request again.

### Governance parameters (§11.2)

| Setter (`PARAMS_ROLE`) | Initial | Allowed range |
| --- | --- | --- |
| `setImmediateFee(bps)` | 200 (2%) | 50 – 500 (0.5% – 5%) |
| `setFeeSplit(treasury, burn, dev, lp)` | 4000 / 4000 / 2000 / 0 | Must sum 10,000; LP share needs an LP recipient |
| `setFeeRecipients(t, b, d, l)` | constructor | Non-zero treasury, burn vault, dev fund |
| `setWithdrawalTiming(wait, window)` | 14 d / 3 d | wait 1 – 30 d, window 1 – 7 d |

### Main views

| View | Returns |
| --- | --- |
| `positionsOf(owner)` | Position ids of an owner |
| `positions(id)`, `withdrawalRequests(id)` | Raw position and request |
| `pendingRewards(id)` | `owed` + accrued since last settlement (before ceilings) |
| `withdrawable(id)`, `vestedAmount(id)` | Principal available now / Merits vested amount |
| `rewardFor(amount, elapsed)` | Pure reward formula |
| `mintingCapacity()`, `currentYear()`, `yearCeiling(y)`, `yearMinted(y)` | Ceiling state |
| `stakingMinted()`, `pendingStakingReserve()` | Reserve state |

---

## Invariants map (§11.1)

| Invariant | Enforced in |
| --- | --- |
| I-1 `totalSupply ≤ 1B` | `ZDAO._update` on every mint |
| I-2 burn restores `MAX_SUPPLY` room, not the reserve | `ERC20Burnable`; `stakingMinted` never decreases (`ZDAO`, `Staking`) |
| I-3 500M only for staking | `ZDAO.mintStakingReward` (only `stakingMinter`, cumulative cap) + `ZDAO.mint` bounded by `nonStakingCapacity` |
| I-4 halving annual ceiling | `Staking._mintRewards`: `yearMinted[y] ≤ yearCeiling(y)` |
| I-5 allocation consumed once | `Claim.claimed[account][kind]` |
| I-6 ZREC single fungible asset | One `ZREC` token; lock lives in `Staking` positions |
| I-7, I-8, I-9 energy uniqueness | Energy Issuance — not implemented |
| I-10 DAO is the supreme authority | `ZeroTimelock` holds admin rights (voting contract pending) |
| I-11 linear halving reward | `Staking.rewardFor`, constants only, no parameters |

## Known limitations

- AUD-06 / AUD-10 accepted (see above).
- The burn-vault share of the fee arrives in ZREC; nothing buys and burns ZDAO yet (§2.6).
- ZREC sent directly to `Staking` (outside `deposit` / Claim) cannot be recovered.
- Timelock enforces a single 48 h floor; the longer per-operation delays of §8.3 are not encoded.
- Contracts are not upgradeable. §8.5 allows upgradeability in early phases; the current decision is immutable deployments.
