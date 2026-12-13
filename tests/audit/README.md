# Audit test suites

Executable part of the internal review [`audit/AUDIT-01.md`](../../audit/AUDIT-01.md). Three complementary approaches:

```mermaid
flowchart LR
    S["Spec §6.2 / §5.5"] --> M["model.py<br/>exact rational model"]
    M --> D["test_differential.py<br/>property-based fuzzing"]
    M --> I["test_invariants.py<br/>stateful random walk"]
    R["Manual review"] --> F["test_findings.py<br/>exploit regressions"]
    D --> C{{contracts}}
    I --> C
    F --> C
```

| File | Approach | Size |
| --- | --- | --- |
| [`model.py`](model.py) | Reference model: `reward_exact` sums §6.2 year by year with `Fraction`; `vested_exact` implements §5.5 | — |
| [`test_differential.py`](test_differential.py) | Hypothesis, 300 examples per property | 4 properties |
| [`test_invariants.py`](test_invariants.py) | Seeded random walk over the real contracts | 6 seeds × 45 steps |
| [`test_findings.py`](test_findings.py) | One PoC per finding, kept as regression | 13 tests |

## Differential properties

| Property | Asserts |
| --- | --- |
| `test_reward_matches_spec_floor` | `rewardFor(a, t) == floor(exact)` for amounts up to 1e12 ZREC and 70 years |
| `test_reward_monotonic_in_time` | Reward never decreases with time |
| `test_reward_never_reaches_twice_principal` | Bounded by 2 × principal |
| `test_reward_split_is_not_profitable` | Two positions never earn more than one with the same total |

## Stateful invariants

Random actions: deposit, Merits deposit, time jump (≤ 120 days), claim, immediate withdrawal, request, execute, cancel. After **every** step:

| Id | Invariant |
| --- | --- |
| I-A | ZREC held by Staking = `totalStaked` = Σ (`amount` + `requested`) |
| I-B | `totalMeritsStaked` = Σ custody of Merits positions |
| I-C | `stakingMinted` = Σ `claimed` = ZDAO `totalSupply` |
| I-D | `yearMinted[y] ≤ yearCeiling(y)`, `stakingMinted ≤ 500M` |
| I-E | `claimed + pending` within 1 unit per accrual segment of the exact model |
| I-F | Merits `withdrawn + requested ≤ vested`, `vestedAmount` exact |
| I-G | Σ ZREC balances (users, fee sinks, Staking) = Σ ZREC minted |

The model mirrors each principal change as a closed accrual segment, which is how reward drift is bounded per segment.

## Findings regressions

| Status | Meaning in the suite |
| --- | --- |
| Fixed | Normal test asserting the secure behavior; must pass |
| Accepted risk (AUD-06, AUD-10) | `xfail(strict=True)` asserting the secure behavior; an unexpected pass fails the suite |

Adding a finding: write the PoC asserting the **secure** behavior with `@pytest.mark.xfail(strict=True)`, confirm it fails for the intended reason (`ape test --runxfail`), fix the code, then remove the marker.
