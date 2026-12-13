import ape
import pytest

from tests.conftest import deploy_claim
from tests.utils.merkle import leaf_hash, merkle_proof, merkle_root

YEAR = 365 * 24 * 3600
DAY = 24 * 3600
MONTH = YEAR // 12
ZREC = 10**3  # 1 ZREC in units
ZDAO = 10**8  # 1 ZDAO in units
FACTOR = 10**5  # ZREC unit -> ZDAO unit at 100%
FREE, MERITS = 0, 1
ENERGY = 2  # ZREC.Origin.ENERGY


# ─── helpers ──────────────────────────────────────────────────────────────


def deposit(zrec, staking, minter, user, amount):
    zrec.mint(user.address, amount, ENERGY, sender=minter)
    zrec.approve(staking.address, amount, sender=user)
    staking.deposit(amount, sender=user)
    return staking.positionsOf(user.address)[-1]


def deposit_merits(zrec, staking, minter, user, amount):
    zrec.mint(staking.address, amount, 1, sender=minter)  # Origin.MERITS
    staking.depositMerits(user.address, amount, sender=minter)
    return staking.positionsOf(user.address)[-1]


def start_of(staking, pid):
    return staking.positions(pid).start


def mine_at(chain, ts):
    chain.mine(timestamp=ts)


# ─── reward math (§6.2, I-11) ─────────────────────────────────────────────


def test_reward_math_closed_form(staking):
    a = 1_000 * ZREC
    assert staking.rewardFor(a, 0) == 0
    assert staking.rewardFor(a, YEAR // 2) == a * FACTOR // 2  # 50%
    assert staking.rewardFor(a, YEAR) == a * FACTOR  # 100%
    assert staking.rewardFor(a, 2 * YEAR) == a * FACTOR * 3 // 2  # 150%
    assert staking.rewardFor(a, 3 * YEAR) == a * FACTOR * 7 // 4  # 175%
    assert staking.rewardFor(a, YEAR + YEAR // 2) == a * FACTOR * 5 // 4  # 100% + 25%


def test_reward_bounded_by_twice_principal(staking):
    a = 1_000 * ZREC
    far = staking.rewardFor(a, 1_000 * YEAR)
    assert far == staking.rewardFor(a, 64 * YEAR)
    assert far < 2 * a * FACTOR


def test_one_zrec_one_year_is_one_zdao(staking):
    assert staking.rewardFor(1 * ZREC, YEAR) == 1 * ZDAO


# ─── deposits ─────────────────────────────────────────────────────────────


def test_deposit_creates_free_position(staking, zrec, minter, alice):
    amount = 1_000 * ZREC
    pid = deposit(zrec, staking, minter, alice, amount)

    p = staking.positions(pid)
    assert p.owner == alice.address
    assert p.kind == FREE
    assert p.amount == amount
    assert staking.totalStaked() == amount
    assert zrec.balanceOf(staking.address) == amount
    assert zrec.balanceOf(alice.address) == 0


def test_deposit_zero_reverts(staking, alice):
    with ape.reverts("Staking: zero amount"):
        staking.deposit(0, sender=alice)


def test_each_deposit_is_independent_position(staking, zrec, minter, alice):
    p1 = deposit(zrec, staking, minter, alice, 100 * ZREC)
    p2 = deposit(zrec, staking, minter, alice, 200 * ZREC)
    assert p1 != p2
    assert list(staking.positionsOf(alice.address)) == [p1, p2]


# ─── accrual and claiming ─────────────────────────────────────────────────


def test_pending_after_one_year(chain, staking, zrec, minter, alice):
    amount = 1_000 * ZREC
    pid = deposit(zrec, staking, minter, alice, amount)
    mine_at(chain, start_of(staking, pid) + YEAR)
    assert staking.pendingRewards(pid) == 1_000 * ZDAO


def test_claim_mints_zdao_and_tracks_staking_minted(chain, staking, zrec, zdao, minter, alice):
    amount = 1_000 * ZREC
    pid = deposit(zrec, staking, minter, alice, amount)

    chain.pending_timestamp = start_of(staking, pid) + YEAR
    staking.claimRewards([pid], sender=alice)

    assert zdao.balanceOf(alice.address) == 1_000 * ZDAO
    assert staking.stakingMinted() == 1_000 * ZDAO
    assert staking.positions(pid).claimed == 1_000 * ZDAO
    assert staking.pendingRewards(pid) == 0


def test_claim_not_owner_reverts(staking, zrec, minter, alice, bob):
    pid = deposit(zrec, staking, minter, alice, 100 * ZREC)
    with ape.reverts("Staking: not owner"):
        staking.claimRewards([pid], sender=bob)


def test_rewards_are_free_and_transferable(chain, staking, zrec, zdao, minter, alice, bob):
    pid = deposit(zrec, staking, minter, alice, 100 * ZREC)
    chain.pending_timestamp = start_of(staking, pid) + YEAR
    staking.claimRewards([pid], sender=alice)
    zdao.transfer(bob.address, 100 * ZDAO, sender=alice)
    assert zdao.balanceOf(bob.address) == 100 * ZDAO


def test_accrual_settles_on_partial_withdrawal(chain, staking, zrec, minter, alice):
    """1000 ZREC for half a year, then 500 ZREC for the second half -> 750 ZDAO."""
    pid = deposit(zrec, staking, minter, alice, 1_000 * ZREC)
    s = start_of(staking, pid)

    chain.pending_timestamp = s + YEAR // 2
    staking.withdrawImmediate(pid, 500 * ZREC, sender=alice)

    mine_at(chain, s + YEAR)
    assert staking.pendingRewards(pid) == 750 * ZDAO


# ─── immediate withdrawal (§6.6) ──────────────────────────────────────────


def test_immediate_withdrawal_fee_split(staking, zrec, minter, alice, treasury, burn_vault, dev_fund):
    amount = 1_000 * ZREC
    pid = deposit(zrec, staking, minter, alice, amount)

    staking.withdrawImmediate(pid, amount, sender=alice)

    fee = amount * 2 // 100  # 2%
    assert zrec.balanceOf(alice.address) == amount - fee
    assert zrec.balanceOf(treasury.address) == fee * 40 // 100
    assert zrec.balanceOf(burn_vault.address) == fee * 40 // 100
    assert zrec.balanceOf(dev_fund.address) == fee * 20 // 100
    assert staking.totalStaked() == 0
    assert zrec.balanceOf(staking.address) == 0


def test_immediate_withdrawal_over_amount_reverts(staking, zrec, minter, alice):
    pid = deposit(zrec, staking, minter, alice, 100 * ZREC)
    with ape.reverts("Staking: amount not withdrawable"):
        staking.withdrawImmediate(pid, 100 * ZREC + 1, sender=alice)


def test_owed_rewards_survive_full_withdrawal(chain, staking, zrec, zdao, minter, alice):
    pid = deposit(zrec, staking, minter, alice, 100 * ZREC)
    chain.pending_timestamp = start_of(staking, pid) + YEAR
    staking.withdrawImmediate(pid, 100 * ZREC, sender=alice)
    staking.claimRewards([pid], sender=alice)
    assert zdao.balanceOf(alice.address) == 100 * ZDAO


# ─── requested withdrawal (§6.6) ──────────────────────────────────────────


def test_requested_withdrawal_no_fee(chain, staking, zrec, minter, alice):
    amount = 1_000 * ZREC
    pid = deposit(zrec, staking, minter, alice, amount)
    staking.requestWithdrawal(pid, amount, sender=alice)
    r = staking.withdrawalRequests(pid)

    chain.pending_timestamp = r.executableAt
    staking.executeWithdrawal(pid, sender=alice)

    assert zrec.balanceOf(alice.address) == amount
    assert staking.withdrawalRequests(pid).amount == 0


def test_requested_withdrawal_default_timing(staking):
    assert staking.withdrawalWait() == 14 * DAY
    assert staking.withdrawalWindow() == 3 * DAY


def test_requested_withdrawal_before_wait_reverts(staking, zrec, minter, alice):
    pid = deposit(zrec, staking, minter, alice, 100 * ZREC)
    staking.requestWithdrawal(pid, 100 * ZREC, sender=alice)
    with ape.reverts("Staking: wait not elapsed"):
        staking.executeWithdrawal(pid, sender=alice)


def test_requested_withdrawal_expired_reverts(chain, staking, zrec, minter, alice):
    pid = deposit(zrec, staking, minter, alice, 100 * ZREC)
    staking.requestWithdrawal(pid, 100 * ZREC, sender=alice)
    chain.pending_timestamp = staking.withdrawalRequests(pid).expiresAt + 1
    with ape.reverts("Staking: request expired"):
        staking.executeWithdrawal(pid, sender=alice)


def test_cancel_withdrawal(chain, staking, zrec, minter, alice):
    pid = deposit(zrec, staking, minter, alice, 100 * ZREC)
    staking.requestWithdrawal(pid, 100 * ZREC, sender=alice)
    staking.cancelWithdrawal(pid, sender=alice)
    with ape.reverts("Staking: no request"):
        staking.executeWithdrawal(pid, sender=alice)


def test_request_more_than_withdrawable_reverts(staking, zrec, minter, alice):
    pid = deposit(zrec, staking, minter, alice, 100 * ZREC)
    with ape.reverts("Staking: amount not withdrawable"):
        staking.requestWithdrawal(pid, 100 * ZREC + 1, sender=alice)


def test_requested_amount_stops_earning(chain, staking, zrec, minter, alice):
    """AUD-07: 1000 ZREC, request 600 at t=0 -> only 400 keep earning."""
    pid = deposit(zrec, staking, minter, alice, 1_000 * ZREC)
    staking.requestWithdrawal(pid, 600 * ZREC, sender=alice)
    p = staking.positions(pid)
    assert p.amount == 400 * ZREC
    assert p.requested == 600 * ZREC
    assert staking.totalStaked() == 1_000 * ZREC  # still in custody

    r = chain.blocks.head.timestamp - p.start
    mine_at(chain, p.start + YEAR)
    expected = (
        staking.rewardFor(1_000 * ZREC, r)
        + staking.rewardFor(400 * ZREC, YEAR)
        - staking.rewardFor(400 * ZREC, r)
    )
    assert staking.pendingRewards(pid) == expected


def test_cancel_returns_amount_to_earning(chain, staking, zrec, minter, alice):
    pid = deposit(zrec, staking, minter, alice, 1_000 * ZREC)
    s = start_of(staking, pid)
    staking.requestWithdrawal(pid, 1_000 * ZREC, sender=alice)
    r = chain.blocks.head.timestamp - s

    chain.pending_timestamp = s + YEAR // 2
    staking.cancelWithdrawal(pid, sender=alice)
    assert staking.positions(pid).amount == 1_000 * ZREC

    mine_at(chain, s + YEAR)
    # Nothing earned while reserved (r .. YEAR/2); second half at the year-1 rate.
    a = 1_000 * ZREC
    expected = staking.rewardFor(a, r) + staking.rewardFor(a, YEAR) - staking.rewardFor(a, YEAR // 2)
    assert staking.pendingRewards(pid) == expected
    assert expected < 501 * ZDAO


def test_expired_request_recovered_by_cancel(chain, staking, zrec, minter, alice):
    pid = deposit(zrec, staking, minter, alice, 100 * ZREC)
    staking.requestWithdrawal(pid, 100 * ZREC, sender=alice)
    chain.pending_timestamp = staking.withdrawalRequests(pid).expiresAt + 1
    staking.cancelWithdrawal(pid, sender=alice)
    assert staking.withdrawable(pid) == 100 * ZREC


def test_one_request_per_position(staking, zrec, minter, alice):
    pid = deposit(zrec, staking, minter, alice, 100 * ZREC)
    staking.requestWithdrawal(pid, 10 * ZREC, sender=alice)
    with ape.reverts("Staking: request pending"):
        staking.requestWithdrawal(pid, 10 * ZREC, sender=alice)


def test_immediate_cannot_touch_requested(staking, zrec, minter, alice):
    pid = deposit(zrec, staking, minter, alice, 100 * ZREC)
    staking.requestWithdrawal(pid, 60 * ZREC, sender=alice)
    assert staking.withdrawable(pid) == 40 * ZREC
    with ape.reverts("Staking: amount not withdrawable"):
        staking.withdrawImmediate(pid, 41 * ZREC, sender=alice)


def test_merits_requested_counts_against_vested(chain, staking, zrec, minter, alice):
    pid = deposit_merits(zrec, staking, minter, alice, 100_000 * ZREC)
    chain.pending_timestamp = start_of(staking, pid) + 8 * MONTH  # 4,000 vested
    staking.requestWithdrawal(pid, 3_000 * ZREC, sender=alice)
    assert staking.withdrawable(pid) == 1_000 * ZREC
    with ape.reverts("Staking: amount not withdrawable"):
        staking.withdrawImmediate(pid, 1_000 * ZREC + 1, sender=alice)


def test_immediate_fee_rounds_up(staking, zrec, minter, alice, treasury):
    """AUD-05: 49 units at 2% = 0.98 -> fee 1 unit."""
    pid = deposit(zrec, staking, minter, alice, 100 * ZREC)
    staking.withdrawImmediate(pid, 49, sender=alice)
    assert zrec.balanceOf(alice.address) == 48
    assert zrec.balanceOf(treasury.address) == 1


# ─── Merits positions (§5.5, §6.4, §6.5) ──────────────────────────────────


def test_deposit_merits_requires_claim_role(staking, alice):
    with ape.reverts():
        staking.depositMerits(alice.address, 100, sender=alice)


def test_deposit_merits_requires_funding(staking, minter, alice):
    with ape.reverts("Staking: unfunded merits"):
        staking.depositMerits(alice.address, 100 * ZREC, sender=minter)


def test_merits_position_created(staking, zrec, minter, alice):
    amount = 100_000 * ZREC
    pid = deposit_merits(zrec, staking, minter, alice, amount)
    p = staking.positions(pid)
    assert p.kind == MERITS
    assert p.owner == alice.address
    assert staking.totalMeritsStaked() == amount


def test_merits_locked_during_cliff(chain, staking, zrec, minter, alice):
    pid = deposit_merits(zrec, staking, minter, alice, 100_000 * ZREC)
    mine_at(chain, start_of(staking, pid) + 6 * MONTH - 1)
    assert staking.withdrawable(pid) == 0
    with ape.reverts("Staking: amount not withdrawable"):
        staking.withdrawImmediate(pid, 1, sender=alice)
    with ape.reverts("Staking: amount not withdrawable"):
        staking.requestWithdrawal(pid, 1, sender=alice)


@pytest.mark.parametrize(
    "months,available_zrec",
    [(6, 0), (7, 2_000), (8, 4_000), (31, 50_000), (56, 100_000), (80, 100_000)],
)
def test_merits_vesting_schedule(chain, staking, zrec, minter, alice, months, available_zrec):
    """Spec example §5.5: initial allocation of 100,000 ZREC."""
    pid = deposit_merits(zrec, staking, minter, alice, 100_000 * ZREC)
    mine_at(chain, start_of(staking, pid) + months * MONTH)
    assert staking.withdrawable(pid) == available_zrec * ZREC


def test_merits_withdraw_only_available(chain, staking, zrec, minter, alice):
    pid = deposit_merits(zrec, staking, minter, alice, 100_000 * ZREC)
    s = start_of(staking, pid)

    chain.pending_timestamp = s + 7 * MONTH
    staking.withdrawImmediate(pid, 2_000 * ZREC, sender=alice)
    with ape.reverts("Staking: amount not withdrawable"):
        staking.withdrawImmediate(pid, 1, sender=alice)

    mine_at(chain, s + 8 * MONTH)
    assert staking.withdrawable(pid) == 2_000 * ZREC  # 4,000 vested - 2,000 withdrawn


def test_merits_accrue_rewards_during_lock(chain, staking, zrec, minter, alice):
    amount = 100_000 * ZREC
    pid = deposit_merits(zrec, staking, minter, alice, amount)
    mine_at(chain, start_of(staking, pid) + YEAR // 2)
    assert staking.withdrawable(pid) == 0
    assert staking.pendingRewards(pid) == 50_000 * ZDAO


def test_merits_rewards_claimable_during_lock(chain, staking, zrec, zdao, minter, alice):
    pid = deposit_merits(zrec, staking, minter, alice, 1_000 * ZREC)
    chain.pending_timestamp = start_of(staking, pid) + YEAR // 2
    staking.claimRewards([pid], sender=alice)
    assert zdao.balanceOf(alice.address) == 500 * ZDAO


# ─── issuance limits (§6.3, I-3, I-4) ─────────────────────────────────────


def test_year_ceilings(staking):
    assert staking.yearCeiling(0) == 250_000_000 * ZDAO
    assert staking.yearCeiling(1) == 125_000_000 * ZDAO
    assert staking.yearCeiling(2) == 62_500_000 * ZDAO
    assert staking.yearCeiling(3) == 31_250_000 * ZDAO
    assert staking.yearCeiling(300) == 0


def test_annual_ceiling_hard_cap(chain, staking, zrec, zdao, minter, alice):
    """300M ZREC staked a full year accrue ~300M ZDAO; year 1 mints at most 250M."""
    ceiling = 250_000_000 * ZDAO
    pid = deposit(zrec, staking, minter, alice, 300_000_000 * ZREC)
    g = staking.genesis()

    chain.pending_timestamp = g + YEAR - 100
    staking.claimRewards([pid], sender=alice)

    assert zdao.balanceOf(alice.address) == ceiling
    assert staking.yearMinted(0) == ceiling
    assert staking.mintingCapacity() == 0
    assert staking.pendingRewards(pid) > 0  # excess stays owed

    # Next staking year: the owed excess is minted against year 2's ceiling.
    chain.pending_timestamp = g + YEAR + 100
    staking.claimRewards([pid], sender=alice)

    assert staking.pendingRewards(pid) == 0
    assert 0 < staking.yearMinted(1) <= 125_000_000 * ZDAO
    assert staking.stakingMinted() <= staking.STAKING_RESERVE()
    assert zdao.balanceOf(alice.address) == staking.positions(pid).claimed


def test_claim_with_zero_capacity_mints_nothing(chain, staking, zrec, zdao, minter, alice):
    pid = deposit(zrec, staking, minter, alice, 300_000_000 * ZREC)
    chain.pending_timestamp = staking.genesis() + YEAR - 100
    staking.claimRewards([pid], sender=alice)
    before = zdao.balanceOf(alice.address)
    staking.claimRewards([pid], sender=alice)
    assert zdao.balanceOf(alice.address) == before


# ─── governance parameters (§11.2) ────────────────────────────────────────


def test_immediate_fee_range(staking, admin):
    with ape.reverts("Staking: fee out of range"):
        staking.setImmediateFee(49, sender=admin)
    with ape.reverts("Staking: fee out of range"):
        staking.setImmediateFee(501, sender=admin)
    staking.setImmediateFee(500, sender=admin)
    assert staking.immediateFeeBps() == 500


def test_params_require_role(staking, alice):
    with ape.reverts():
        staking.setImmediateFee(100, sender=alice)


def test_fee_split_must_sum_100(staking, admin):
    with ape.reverts("Staking: split must sum 100%"):
        staking.setFeeSplit(4000, 4000, 1000, 0, sender=admin)
    staking.setFeeSplit(5000, 3000, 2000, 0, sender=admin)
    assert staking.treasuryBps() == 5000


def test_fee_split_lp_requires_recipient(staking, admin):
    with ape.reverts("Staking: lp recipient not set"):
        staking.setFeeSplit(4000, 3000, 2000, 1000, sender=admin)


def test_withdrawal_timing_bounds(staking, admin):
    with ape.reverts("Staking: wait out of range"):
        staking.setWithdrawalTiming(31 * DAY, 3 * DAY, sender=admin)
    with ape.reverts("Staking: window out of range"):
        staking.setWithdrawalTiming(14 * DAY, 8 * DAY, sender=admin)
    staking.setWithdrawalTiming(7 * DAY, 2 * DAY, sender=admin)
    assert staking.withdrawalWait() == 7 * DAY


# ─── emergency pause (§8.4) ───────────────────────────────────────────────


def test_pause_blocks_and_auto_lifts(chain, staking, zrec, minter, admin, alice):
    zrec.mint(alice.address, 100 * ZREC, ENERGY, sender=minter)
    zrec.approve(staking.address, 100 * ZREC, sender=alice)

    staking.pause(72 * 3600, sender=admin)
    with ape.reverts("Staking: paused"):
        staking.deposit(100 * ZREC, sender=alice)

    chain.pending_timestamp = staking.pausedUntil()
    staking.deposit(100 * ZREC, sender=alice)
    assert staking.totalStaked() == 100 * ZREC


def test_pause_max_72h(staking, admin):
    with ape.reverts("Staking: pause too long"):
        staking.pause(72 * 3600 + 1, sender=admin)


def test_pause_cooldown(chain, staking, admin):
    """AUD-04: the Committee cannot chain pauses."""
    staking.pause(72 * 3600, sender=admin)
    end = staking.pausedUntil()

    chain.pending_timestamp = end
    with ape.reverts("Staking: paused or in cooldown"):
        staking.pause(72 * 3600, sender=admin)

    chain.pending_timestamp = end + 7 * DAY
    staking.pause(3600, sender=admin)


def test_unpause_starts_cooldown(chain, staking, admin):
    staking.pause(72 * 3600, sender=admin)
    staking.unpause(sender=admin)
    with ape.reverts("Staking: paused or in cooldown"):
        staking.pause(3600, sender=admin)


def test_unpause_requires_active_pause(staking, admin):
    with ape.reverts("Staking: not paused"):
        staking.unpause(sender=admin)


def test_merits_registration_not_paused(staking, zrec, minter, admin, alice):
    """AUD-08: a pause cannot block Merits claims."""
    staking.pause(72 * 3600, sender=admin)
    pid = deposit_merits(zrec, staking, minter, alice, 100 * ZREC)
    assert staking.positions(pid).kind == MERITS


def test_pause_extension_only_admin(staking, admin, alice):
    staking.pause(3600, sender=admin)
    with ape.reverts():
        staking.extendPause(3600, sender=alice)
    until = staking.pausedUntil()
    staking.extendPause(3600, sender=admin)
    assert staking.pausedUntil() == until + 3600


# ─── integration with Claim (Merits branch) ───────────────────────────────


def test_claim_merits_creates_staking_position(project, admin, zdao, zrec, staking, alice):
    c = deploy_claim(project, admin, zdao, zrec, staking)
    staking.grantRole(staking.CLAIM_ROLE(), c.address, sender=admin)
    assert c.t0() == staking.genesis()

    amount = 100_000  # whole ZREC (leaf units)
    leaves = [leaf_hash(alice.address, amount, MERITS)]
    c.setMerkleRoot(merkle_root(leaves), sender=admin)
    c.claim(amount, MERITS, True, merkle_proof(leaves, 0), sender=alice)

    pid = staking.positionsOf(alice.address)[-1]
    p = staking.positions(pid)
    assert p.kind == MERITS
    assert p.amount == amount * ZREC
    assert zrec.balanceOf(staking.address) == staking.totalStaked()
    assert staking.withdrawable(pid) == 0
