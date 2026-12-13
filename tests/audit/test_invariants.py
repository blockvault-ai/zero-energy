"""Approach 2 — stateful random walk (seeded, reproducible) checking global invariants.

Every step performs a random action (deposit, Merits deposit, time jump, claim,
immediate withdrawal, request / execute / cancel) and then checks:

  I-A  ZREC custody:   zrec.balanceOf(staking) == totalStaked == Σ (amount + requested)
  I-B  Merits book:    totalMeritsStaked == Σ custody of MERITS positions
  I-C  ZDAO issuance:  stakingMinted == Σ claimed == zdao.totalSupply()
  I-D  Ceilings:       yearMinted[y] <= yearCeiling(y), stakingMinted <= 500M   (I-3, I-4)
  I-E  Reward exact:   |claimed + pending - exact spec reward| < #segments      (I-11)
  I-F  Vesting:        Merits withdrawn + requested <= vested(initial, age)     (§5.5)
  I-G  ZREC conserved: Σ ZREC balances (users, fee sinks, staking) == Σ ZREC minted
"""
import random

import pytest

from tests.audit.model import MONTH, YEAR, reward_exact, vested_exact

DAY = 24 * 3600
ENERGY, MERITS_ORIGIN = 2, 1
FREE, MERITS = 0, 1


class Model:
    def __init__(self):
        self.pos = {}  # id -> dict(kind, start, initial, amount, withdrawn, segs, from_age)
        self.minted_zrec = 0

    def expected(self, pid, now):
        p = self.pos[pid]
        total = sum(reward_exact(a, t1) - reward_exact(a, t0) for a, t0, t1 in p["segs"])
        age = now - p["start"]
        total += reward_exact(p["amount"], age) - reward_exact(p["amount"], p["from_age"])
        return total, len(p["segs"]) + 1


def head(chain):
    return chain.blocks.head.timestamp


@pytest.mark.parametrize("seed", [1, 2, 3, 4, 5, 6])
def test_random_walk(seed, chain, staking, zrec, zdao, minter, alice, bob, treasury, burn_vault, dev_fund):
    rng = random.Random(seed)
    users = [alice, bob]
    m = Model()

    def add_position(user, kind, amount):
        pid = staking.positionsOf(user.address)[-1]
        p = staking.positions(pid)
        m.pos[pid] = dict(owner=user, kind=kind, start=p.start, initial=amount, amount=amount,
                          requested=0, withdrawn=0, segs=[], from_age=0)

    def change_principal(pid, delta, ts):
        """Close the current accrual segment and change the earning principal."""
        p = m.pos[pid]
        age = ts - p["start"]
        p["segs"].append((p["amount"], p["from_age"], age))
        p["from_age"] = age
        p["amount"] += delta

    for _ in range(45):
        action = rng.choice(
            ["deposit", "merits", "time", "time", "claim", "immediate", "request", "execute", "cancel"]
        )
        user = rng.choice(users)
        mine = [pid for pid, p in m.pos.items() if p["owner"] == user]

        if action == "deposit":
            amount = rng.randint(1, 5 * 10**8)
            zrec.mint(user.address, amount, ENERGY, sender=minter)
            zrec.approve(staking.address, amount, sender=user)
            staking.deposit(amount, sender=user)
            m.minted_zrec += amount
            add_position(user, FREE, amount)

        elif action == "merits":
            amount = rng.randint(1, 5 * 10**8)
            zrec.mint(staking.address, amount, MERITS_ORIGIN, sender=minter)
            staking.depositMerits(user.address, amount, sender=minter)
            m.minted_zrec += amount
            add_position(user, MERITS, amount)

        elif action == "time":
            chain.mine(timestamp=head(chain) + rng.randint(1, 120 * DAY))

        elif action == "claim" and mine:
            ids = rng.sample(mine, rng.randint(1, len(mine)))
            staking.claimRewards(ids, sender=user)

        elif action == "immediate" and mine:
            pid = rng.choice(mine)
            w = staking.withdrawable(pid)
            if w > 0:
                amount = rng.randint(1, w)
                staking.withdrawImmediate(pid, amount, sender=user)
                change_principal(pid, -amount, head(chain))
                m.pos[pid]["withdrawn"] += amount

        elif action == "request" and mine:
            pid = rng.choice(mine)
            w = staking.withdrawable(pid)
            if w > 0 and m.pos[pid]["requested"] == 0:
                amount = rng.randint(1, w)
                staking.requestWithdrawal(pid, amount, sender=user)
                change_principal(pid, -amount, head(chain))
                m.pos[pid]["requested"] = amount

        elif action == "execute" and mine:
            pid = rng.choice(mine)
            r = staking.withdrawalRequests(pid)
            if r.amount > 0 and head(chain) + 1 <= r.expiresAt:
                chain.pending_timestamp = max(r.executableAt, head(chain) + 1)
                staking.executeWithdrawal(pid, sender=user)
                m.pos[pid]["withdrawn"] += r.amount
                m.pos[pid]["requested"] = 0

        elif action == "cancel" and mine:
            pid = rng.choice(mine)
            requested = m.pos[pid]["requested"]
            if requested > 0:
                staking.cancelWithdrawal(pid, sender=user)
                change_principal(pid, requested, head(chain))
                m.pos[pid]["requested"] = 0

        _check(chain, staking, zrec, zdao, m, users, [treasury, burn_vault, dev_fund])


def _check(chain, staking, zrec, zdao, m, users, sinks):
    now = head(chain)
    staked = sum(p["amount"] + p["requested"] for p in m.pos.values())
    merits = sum(p["amount"] + p["requested"] for p in m.pos.values() if p["kind"] == MERITS)

    # I-A, I-B
    assert zrec.balanceOf(staking.address) == staking.totalStaked() == staked
    assert staking.totalMeritsStaked() == merits

    # I-C, I-D
    claimed = 0
    for pid, p in m.pos.items():
        on = staking.positions(pid)
        assert on.amount == p["amount"]
        assert on.requested == p["requested"]
        claimed += on.claimed

        # I-E: contract-accounted reward vs exact spec reward
        exp, segs = m.expected(pid, now)
        got = on.claimed + staking.pendingRewards(pid)
        assert abs(got - exp) < segs, f"reward drift on position {pid}: got {got}, exact {float(exp)}"

        # I-F
        if p["kind"] == MERITS:
            assert p["withdrawn"] + p["requested"] <= vested_exact(p["initial"], now - p["start"])
            assert staking.vestedAmount(pid) == vested_exact(p["initial"], now - p["start"])

    assert staking.stakingMinted() == claimed == zdao.totalSupply()
    y = staking.currentYear()
    assert staking.yearMinted(y) <= staking.yearCeiling(y)
    assert staking.stakingMinted() <= staking.STAKING_RESERVE()

    # I-G
    holders = users + sinks
    total = sum(zrec.balanceOf(h.address) for h in holders) + zrec.balanceOf(staking.address)
    assert total == m.minted_zrec
