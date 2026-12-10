# Governance

## ZeroTimelock

[`ZeroTimelock.sol`](ZeroTimelock.sol) is an OpenZeppelin `TimelockController` (§8.3). It holds `DEFAULT_ADMIN_ROLE` on every core contract and `PARAMS_ROLE` on `Staking`, so **no administrative change can take effect without being publicly queued first**.

| Setting | Value |
| --- | --- |
| `minDelay` | 48 hours (set by [`scripts/deploy.py`](../../scripts/deploy.py)) |
| Proposers / executors | `GOVERNANCE` address (DAO multisig or, later, the voting contract) |
| Admin | none: self-administered, so only a timelocked operation can change roles or the delay |

### Operation lifecycle

```mermaid
sequenceDiagram
    participant G as GOVERNANCE
    participant T as ZeroTimelock
    participant X as Target contract

    G->>T: schedule(target, value, data, predecessor, salt, delay ≥ 48h)
    Note over T: operation is Pending<br/>publicly visible on-chain
    Note over G,T: waiting period: holders can react
    G->>T: execute(target, value, data, predecessor, salt)
    T->>X: call(data) as DEFAULT_ADMIN_ROLE / PARAMS_ROLE
    Note over G,T: cancel(id) possible while pending (CANCELLER_ROLE = proposers)
```

### What goes through the timelock

| Target | Calls |
| --- | --- |
| `ZDAO` | `grantRole(MINTER_ROLE, …)` for strategic issuance, `revokeRole` |
| `ZREC` | `grantRole(ENERGY_MINTER_ROLE, energyIssuance)` once Energy Issuance exists |
| `Claim` | `updateMerkleRoot(root)` (§5.6) |
| `Staking` | `setImmediateFee`, `setFeeSplit`, `setFeeRecipients`, `setWithdrawalTiming`, `extendPause`, role changes |
| `ZeroTimelock` | `updateDelay`, proposer/executor changes |

Example with Ape (raise the immediate fee to 3%):

```python
data = staking.setImmediateFee.encode_input(300)
op = (staking.address, 0, data, b"\x00" * 32, b"\x00" * 32)  # target, value, data, predecessor, salt
timelock.schedule(*op, 48 * 3600, sender=governance)
# ... 48 hours later
timelock.execute(*op, sender=governance)
```

## Spec delays vs implemented

| Operation (§8.3) | Spec minimum | Implemented |
| --- | --- | --- |
| Parameters within range | 48 h | 48 h (global floor) |
| DAO Treasury operations | 72 h | 48 h floor — not enforced per operation |
| Strategic Issuances | 7 days | 48 h floor — not enforced per operation |
| Oracle set changes | 7 days | 48 h floor — not enforced per operation |
| Core contract upgrades | 14 days | n/a (contracts are immutable) |

Until per-operation delays are encoded, governance must schedule those operations with the longer `delay` argument voluntarily.
