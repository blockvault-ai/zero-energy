# AUDIT-01 — Internal security review: ZDAO, ZREC, Claim, Staking

- Date: 2026-11-10
- Scope: `contracts/ZDAO.sol`, `contracts/ZREC.sol`, `contracts/Claim.sol`, `contracts/Staking.sol`, `scripts/deploy.py`, `tests/utils/merkle.py`
- Reference: Protocol Technical Specification v1.0 (`docs/`)
- Nature: internal review. **Not a substitute for the independent audit required by §10.1.**

## Approaches

| # | Approach | Tooling | Result |
| --- | --- | --- | --- |
| 1 | Manual review against spec invariants (§11.1) and permissions (§8.2) | — | 10 findings |
| 2 | Static analysis | Slither 0.11.6 | 23 results, all false positives or intended (timestamp, "weak PRNG" on `% YEAR`, divide-before-multiply in vesting tranches, reentrancy-events on trusted tokens) |
| 3 | Differential fuzzing: `rewardFor` vs exact rational model of §6.2 | Hypothesis, 1,200 cases | Pass: exact floor, monotonic, < 2× principal, splitting not profitable |
| 4 | Stateful random walk, 6 seeds × 45 steps, 7 global invariants | `tests/audit/test_invariants.py` | Pass: custody, Merits book, issuance, ceilings, reward drift < 1 unit/segment, vesting, ZREC conservation |
| 5 | PoC exploits per finding | `tests/audit/test_findings.py` | 12 PoCs reproduce |

PoCs assert the **secure** behavior and are `xfail(strict=True)`: once a finding is fixed, the test XPASSes and fails the suite, so its marker must be removed and it remains as a regression test.

## Summary

| ID | Severity | Contract | Title | Status |
| --- | --- | --- | --- | --- |
| AUD-01 | High | Claim | Root rotation allows double claim (breaks I-5) | Fixed |
| AUD-02 | High | Claim | Single key can swap the Merkle root and the staking target during the window | Fixed |
| AUD-03 | High | ZDAO / ZREC / deploy | Staking reserve not enforced at token level; deployer keeps `MINTER_ROLE` (I-3, §8.2) | Fixed |
| AUD-04 | Medium | Staking | Pause can be chained indefinitely (§8.4) | Fixed |
| AUD-06 | Medium | Staking | Annual ceiling is first-come-first-served | Accepted risk |
| AUD-07 | Medium | Staking | Requested withdrawal keeps earning; staggered requests give a fee-free instant exit | Fixed (residual) |
| AUD-08 | Medium | Claim / Staking | Staking pause blocks Merits claims; Claim window is not extended | Fixed |
| AUD-05 | Low | Staking | Immediate-withdrawal fee rounds down to 0 | Fixed |
| AUD-09 | Low | Off-chain tooling | Merkle generator emits invalid proofs for an unpaired leaf | Fixed |
| AUD-10 | Low | Staking | `owed` liabilities can exceed the remaining reserve | Accepted risk |
| AUD-11 | Info | All | Transparency and hygiene items | Partial |

## Remediation (2026-11-10)

All fixed findings keep their PoC in `tests/audit/test_findings.py` as a passing regression test. Accepted risks keep a strict `xfail` asserting the secure behavior, so any change in behavior is flagged.

| ID | Change |
| --- | --- |
| AUD-01 | `Claim.claimed` is keyed by `(account, kind)`, independent of the tree; one allocation per pair. Leaf = `keccak256(keccak256(abi.encode(account, amount, kind)))` (OZ StandardMerkleTree format), `index` and `account` parameters removed (`claim(amount, kind, asZrec, proof)` uses `msg.sender`). |
| AUD-02 | `setMerkleRoot` is one-shot and revokes `ROOT_SETTER_ROLE`; later changes only via `updateMerkleRoot` (`DEFAULT_ADMIN_ROLE` = timelock), with events. `staking` is immutable, passed to the constructor; `t0 = staking.genesis()`. New `ZeroTimelock` (OZ `TimelockController`, 48h floor, self-administered). |
| AUD-03 | `ZDAO`: set-once `stakingMinter` + `mintStakingReward` (cumulative `stakingMinted` ≤ 500M); `mint` (non-staking) limited by `nonStakingCapacity()` so the unminted reserve is always available. `ZREC`: `GENESIS_MINTER_ROLE` (Presale/Merits) and `ENERGY_MINTER_ROLE` (Energy). Constructors grant no minting role. `scripts/deploy.py` hands all admin rights to the timelock and the deployer ends with no role (tested). |
| AUD-04 | `PAUSE_COOLDOWN` = 7 days between the end of a pause and the next Committee pause; `unpause` ends the pause now and starts the cooldown; DAO extension unchanged. |
| AUD-05 | Immediate fee rounded up (`Math.Rounding.Ceil`). |
| AUD-07 | `requestWithdrawal` settles and moves the amount to `position.requested`, which does not earn; one request per position; `cancelWithdrawal` returns it to the earning principal and is the way to recover an expired request. Residual: staggered positions can still keep a window open, but every reserved chunk earns nothing for the 14-day wait. |
| AUD-08 | `depositMerits` is not pausable. |
| AUD-09 | Proof generator skips unpaired levels; `build_allocations` rejects duplicated `(account, kind)`. |
| AUD-06, AUD-10 | Accepted by the protocol team: the annual ceiling is not expected to be reached. Revisit (pro rata) if aggregate staking approaches 250M ZREC in year 1. |
| AUD-11 | Root events, timelock and `t0`/genesis coupling done. Open: per-operation timelock delays (§8.3), ZDAO buy-and-burn for the fee share, stray ZREC sent to Staking is unrecoverable. |

Verification after remediation: 117 passed / 2 xfailed (accepted) locally, 119 passed / 2 xfailed on the Base mainnet fork; Slither reports only event-after-call on trusted tokens and `events-maths` on `mintStakingReward` (already emits `Transfer`).

## Findings

### AUD-01 — Root rotation allows double claim (High)

`claimed` is keyed by `keccak256(index, account, amount, kind)`. If the root is republished (correction, regeneration) and an already-claimed allocation lands at a different `index`, its leaf hash changes and it can be claimed again. Also applies to any duplicated allocation in the same tree.

PoC: `test_aud01_root_rotation_allows_double_claim` — Alice claims 1,000 at index 0, root is regenerated with her at index 1, she claims 1,000 again.

Fix: make the root write-once (set before `t0`, immutable afterwards) **and** track consumption by allocation identity that cannot change across trees (e.g. `(account, kind)` if one allocation per account and kind, or a stable allocation id with a bitmap).

### AUD-02 — Single key controls root and staking target (High)

`setMerkleRoot` (ROOT_SETTER_ROLE) and `setStaking` (DEFAULT_ADMIN_ROLE) can be called at any time by one EOA (the deployer). A new root can include arbitrary allocations (up to `MAX_SUPPLY`); a new staking address receives all Merits ZREC. §5.6 requires DAO approval + timelock for any root modification and states that no infrastructure retains the ability to authorize minting.

PoCs: `test_aud02_admin_can_swap_root_mid_window`, `test_aud02_admin_can_redirect_merits_staking`.

Fix: set root and staking once (constructor or set-once before `t0`); any later change only through the governance timelock (§8.3, 7 days for strategic-grade operations). Renounce `ROOT_SETTER_ROLE` after publication.

### AUD-03 — Staking reserve not enforced; deployer keeps minting rights (High)

- `ZDAO` only enforces `totalSupply <= 1B`. Any `MINTER_ROLE` holder (Claim, strategic, the deployer) can mint into the 500M that I-3 reserves for staking. Staking's `mintingCapacity()` then shrinks via `supplyLeft`, so the reserve becomes unreachable.
- Both token constructors grant `MINTER_ROLE` to `admin`; `scripts/deploy.py` never revokes it. §8.2: no minting permission may fall on an address controlled by individuals. ZREC: the admin can also mint with any `Origin`, falsifying the §3.4 accounting.

PoCs: `test_aud03_non_staking_minter_can_eat_staking_reserve`, `test_aud03_deployer_keeps_minter_role`.

Fix: in `ZDAO`, separate a `STAKING_MINTER_ROLE` (sole holder: Staking) from other minters and cap non-staking issuance at `MAX_SUPPLY - 500M` (track `nonStakingMinted`, monotonic). Do not grant `MINTER_ROLE` to `admin` in constructors; the deploy script grants roles to contracts only and transfers `DEFAULT_ADMIN_ROLE` to the timelock.

### AUD-04 — Pause can be chained indefinitely (Medium)

`pause()` only requires `block.timestamp >= pausedUntil`. The Committee can re-pause the instant a pause expires, giving an unbounded freeze without DAO approval (§8.4: max 72 h, extension subject to DAO).

PoC: `test_aud04_pause_can_be_chained_beyond_72h`.

Fix: enforce a cooldown between Committee pauses (or a pause budget per period); only the DAO can pause again within the cooldown.

### AUD-06 — Annual ceiling is first-come-first-served (Medium)

With the hard cap (chosen design), the first claimer in a year takes the whole remaining ceiling. A whale holding a large `owed` balance can claim in the first block of a new staking year and starve every other position for that year. §6.3 describes a pro rata reduction among active positions.

PoC: `test_aud06_annual_ceiling_is_first_come_first_served` — 300M ZREC whale claims first, a 1M ZREC staker gets 0.

Fix options: (a) per-claim cap proportional to the position's share of aggregate accrual; (b) per-year scale factor computed on-chain (daily budget / aggregate demand); (c) ex-post annual settlement. Note: Genesis alone may approach the ceiling (up to ~300M ZREC staked).

### AUD-07 — Requested withdrawal keeps earning; fee-free instant exit (Medium)

Requested principal keeps accruing rewards during the wait, at no cost. A user holding ≥ 6 positions with staggered requests (window 3 d, wait 14 d) always has one executable window open, i.e. near-instant exit with 0% fee while earning throughout. The 2% immediate fee and the waiting period lose their purpose.

PoCs: `test_aud07_requested_amount_keeps_earning` (xfail), `test_aud07_staggered_requests_give_continuous_fee_free_exit` (documented).

Fix: requested amount stops accruing at request time (move it to a non-earning bucket); optionally limit one active request per owner or charge a small fee on expired requests.

### AUD-08 — Staking pause blocks Merits claims (Medium)

`depositMerits` is `whenNotPaused`, so Claim's Merits branch reverts while Staking is paused. The Claim window (180 d) is not extended. Combined with AUD-04, the Committee can keep Merits holders from claiming until the window closes.

PoC: `test_aud08_pause_blocks_merits_claims`.

Fix: exempt `depositMerits` from the pause (it only records a position), or extend the Claim window by paused time.

### AUD-05 — Immediate fee rounds down to 0 (Low)

`fee = amount * immediateFeeBps / 10_000` is 0 for `amount < 50` units (0.05 ZREC) at 2%. Splitting a withdrawal into many small ones skips the fee; on Base gas is cheap enough to make this viable for large positions.

PoC: `test_aud05_immediate_fee_rounds_to_zero`.

Fix: round the fee up (`Math.mulDiv(amount, bps, BPS, Math.Rounding.Ceil)`) and/or enforce a minimum immediate-withdrawal amount.

### AUD-09 — Merkle generator invalid for odd trees (Low)

`tests/utils/merkle.py` promotes an unpaired node unchanged when building the tree but includes the node itself as its "sibling" in the proof, so the last leaf of any level with an odd count cannot claim. If this generator is reused for production, those participants are locked out.

PoC: `test_aud09_last_leaf_of_odd_tree_cannot_claim` (`Claim: invalid proof`).

Fix: skip the level in the proof when there is no sibling, or use OpenZeppelin's `StandardMerkleTree` (JS) as the canonical generator and match its leaf encoding.

### AUD-10 — Unbacked `owed` liabilities (Low)

With the hard cap, rewards above the ceiling stay in `owed` indefinitely. Aggregate `owed` can exceed the remaining reserve (PoC: 900M owed vs 500M reserve), so `pendingRewards` displays amounts that can never all be paid. It also deviates from §6.3, where excess accrual is reduced, not deferred.

PoC: `test_aud10_owed_rewards_exceed_reserve`.

Fix: either apply the reduction (AUD-06 options) or expose `pendingRewards` as "accrued, subject to ceilings" and document it.

### AUD-11 — Informational

- No events on `setMerkleRoot` / `setStaking` (§8.7 publication of state).
- ZREC sent directly to Staking is stuck; `depositMerits` funding check uses `balanceOf`, so donations relax it.
- Immediate-fee "burn" share is paid in ZREC to `burnVault`; nothing buys and burns ZDAO yet (§2.6, §6.6).
- `Claim.t0` and `Staking.genesis` are independent constructor arguments; a mismatch shifts Merits/ceiling schedules. Derive one from the other.
- All admin roles are EOAs; no timelock exists yet (§8.3).
- `pause` also blocks `claimRewards`; §8.4 is about suspending operations, acceptable, but document it.

## What held up

- Reward math is exactly `floor` of the §6.2 formula (differential fuzzing), monotonic, bounded, and splitting positions is never profitable.
- Settlement telescopes: frequent claims or partial withdrawals cannot inflate rewards (drift < 1 unit per segment).
- Custody, Merits book, issuance counters, annual ceiling and reserve invariants held over all random walks.
- Merits vesting matches §5.5 exactly; the lock cannot be bypassed via either withdrawal route.
- Claim follows checks-effects-interactions; 128-byte leaves rule out second-preimage attacks on 64-byte internal nodes.
- Duplicate ids in `claimRewards` cannot double-mint.

## Reproduce

```bash
.venv/bin/ape test tests/audit -rxX          # differential, invariants, PoCs
/tmp/slither-venv/bin/slither contracts/ --solc ~/.solcx/solc-v0.8.38 \
  --solc-remaps "@openzeppelin=$HOME/.ape/packages/projects/OpenZeppelin_openzeppelin-contracts/5_2_0" \
  --filter-paths "openzeppelin|mocks" --exclude-informational --exclude-optimization
```
