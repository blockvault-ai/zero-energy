"""Approach 3 — exploit PoCs for AUDIT-01, kept as regression tests.

Fixed findings assert the secure behavior and must pass.
Accepted risks (AUD-06, AUD-10) assert the secure behavior under
xfail(strict=True): if the behavior ever changes, the suite flags it.
"""
import ape
import pytest

from scripts.deploy import deploy
from tests.utils.merkle import build_allocations, leaf_hash, merkle_proof, merkle_root

YEAR = 365 * 24 * 3600
DAY = 24 * 3600
ZREC, ZDAO = 10**3, 10**8
PRESALE, MERITS = 0, 1
ENERGY = 2


def accepted(code):
    return pytest.mark.xfail(strict=True, reason=f"{code} (accepted risk, see audit/AUDIT-01.md)")


def _deposit(zrec, staking, minter, user, amount):
    zrec.mint(user.address, amount, ENERGY, sender=minter)
    zrec.approve(staking.address, amount, sender=user)
    staking.deposit(amount, sender=user)
    return staking.positionsOf(user.address)[-1]


# ─── Claim ────────────────────────────────────────────────────────────────


def test_aud01_root_rotation_cannot_double_claim(claim, zdao, admin, alice, bob):
    """Re-publishing the root with a re-ordered tree cannot re-enable an allocation (I-5)."""
    leaves = [leaf_hash(alice.address, 1_000, PRESALE)]
    claim.setMerkleRoot(merkle_root(leaves), sender=admin)
    claim.claim(1_000, PRESALE, False, merkle_proof(leaves, 0), sender=alice)

    root2, proofs2 = build_allocations([(bob.address, 5, PRESALE), (alice.address, 1_000, PRESALE)])
    claim.updateMerkleRoot(root2, sender=admin)  # governance path

    with ape.reverts("Claim: already claimed"):
        claim.claim(1_000, PRESALE, False, proofs2[(alice.address, PRESALE)], sender=alice)


def test_aud02_root_setter_cannot_swap_published_root(claim, admin, accounts):
    """Once published, the root setter loses its role; only governance can update (§5.6)."""
    attacker = accounts[7]
    claim.setMerkleRoot(merkle_root([leaf_hash(admin.address, 1, PRESALE)]), sender=admin)
    with ape.reverts():
        claim.setMerkleRoot(merkle_root([leaf_hash(attacker.address, 10**8, PRESALE)]), sender=admin)


def test_aud02_staking_target_is_immutable(claim, mock_staking):
    """Merits ZREC can only go to the staking contract fixed at deployment."""
    assert claim.staking() == mock_staking.address
    assert not hasattr(claim, "setStaking")


def test_aud09_last_leaf_of_odd_tree_can_claim(claim, zdao, admin, alice, bob, accounts):
    carol = accounts[7]
    leaves = [
        leaf_hash(alice.address, 100, PRESALE),
        leaf_hash(bob.address, 200, PRESALE),
        leaf_hash(carol.address, 300, PRESALE),
    ]
    claim.setMerkleRoot(merkle_root(leaves), sender=admin)
    claim.claim(300, PRESALE, False, merkle_proof(leaves, 2), sender=carol)
    assert zdao.balanceOf(carol.address) == 300 * ZDAO


# ─── Tokens / permissions ─────────────────────────────────────────────────


def test_aud03_non_staking_minter_cannot_eat_staking_reserve(zdao, minter, admin):
    with ape.reverts("ZDAO: staking reserve protected"):
        zdao.mint(admin.address, 500_000_001 * ZDAO, sender=minter)


def test_aud03_deploy_leaves_no_individual_rights(accounts):
    """§8.2 / §8.3: after deploy the deployer holds nothing; admin is the timelock."""
    deployer, governance, committee, root_setter = accounts[0], accounts[8], accounts[9], accounts[7]
    sinks = [accounts[4].address, accounts[5].address, accounts[6].address]
    c = deploy(deployer, governance.address, committee.address, root_setter.address, *sinks)
    zdao, zrec, staking, claim, tl = c["zdao"], c["zrec"], c["staking"], c["claim"], c["timelock"]

    for contract, roles in [
        (zdao, ["DEFAULT_ADMIN_ROLE", "MINTER_ROLE"]),
        (zrec, ["DEFAULT_ADMIN_ROLE", "GENESIS_MINTER_ROLE", "ENERGY_MINTER_ROLE"]),
        (staking, ["DEFAULT_ADMIN_ROLE", "PARAMS_ROLE", "PAUSER_ROLE", "CLAIM_ROLE"]),
        (claim, ["DEFAULT_ADMIN_ROLE", "ROOT_SETTER_ROLE"]),
    ]:
        for role in roles:
            assert not contract.hasRole(getattr(contract, role)(), deployer.address), f"{contract} {role}"
        assert contract.hasRole(contract.DEFAULT_ADMIN_ROLE(), tl.address)

    assert zdao.stakingMinter() == staking.address
    assert zdao.hasRole(zdao.MINTER_ROLE(), claim.address)
    assert zrec.hasRole(zrec.GENESIS_MINTER_ROLE(), claim.address)
    assert staking.hasRole(staking.CLAIM_ROLE(), claim.address)
    assert staking.hasRole(staking.PARAMS_ROLE(), tl.address)
    assert staking.hasRole(staking.PAUSER_ROLE(), committee.address)
    assert claim.hasRole(claim.ROOT_SETTER_ROLE(), root_setter.address)
    assert claim.t0() == staking.genesis()
    assert tl.getMinDelay() == 48 * 3600


# ─── Staking ──────────────────────────────────────────────────────────────


def test_aud04_pause_cannot_be_chained(chain, staking, admin):
    staking.pause(72 * 3600, sender=admin)
    chain.pending_timestamp = staking.pausedUntil()
    with ape.reverts("Staking: paused or in cooldown"):
        staking.pause(72 * 3600, sender=admin)


def test_aud05_split_withdrawals_still_pay_fee(staking, zrec, minter, alice):
    pid = _deposit(zrec, staking, minter, alice, 1_000 * ZREC)
    for _ in range(5):
        staking.withdrawImmediate(pid, 49, sender=alice)
    assert zrec.balanceOf(alice.address) < 5 * 49


@accepted("AUD-06")
def test_aud06_annual_ceiling_is_first_come_first_served(chain, staking, zrec, zdao, minter, alice, bob):
    """Hard cap is FCFS: a whale claiming first takes the whole year ceiling; others get 0 (§6.3 says pro rata)."""
    whale = _deposit(zrec, staking, minter, alice, 300_000_000 * ZREC)
    small = _deposit(zrec, staking, minter, bob, 1_000_000 * ZREC)

    chain.pending_timestamp = staking.genesis() + YEAR - 100
    staking.claimRewards([whale], sender=alice)
    staking.claimRewards([small], sender=bob)

    # Pro-rata share of 250M for 1M / 301M staked ≈ 830k ZDAO.
    assert zdao.balanceOf(bob.address) > 0


def test_aud07_requested_amount_stops_earning(chain, staking, zrec, minter, alice):
    pid = _deposit(zrec, staking, minter, alice, 1_000 * ZREC)
    staking.requestWithdrawal(pid, 1_000 * ZREC, sender=alice)
    t_req = chain.blocks.head.timestamp
    chain.mine(timestamp=staking.withdrawalRequests(pid).executableAt)
    s = staking.positions(pid).start
    assert staking.pendingRewards(pid) == staking.rewardFor(1_000 * ZREC, t_req - s)


def test_aud07_staggered_requests_still_possible_but_unpaid(chain, staking, zrec, minter, alice):
    """Residual: staggering still keeps a window open, but every reserved chunk stops earning."""
    pids = [_deposit(zrec, staking, minter, alice, 100 * ZREC) for _ in range(6)]
    t0 = chain.blocks.head.timestamp
    for i, pid in enumerate(pids):
        chain.pending_timestamp = t0 + 1 + i * 3 * DAY
        staking.requestWithdrawal(pid, 100 * ZREC, sender=alice)

    # At an arbitrary moment after the first wait, some request is executable.
    probe = t0 + 14 * DAY + 10 * DAY
    chain.mine(timestamp=probe)
    executable = [
        pid for pid in pids
        if staking.withdrawalRequests(pid).executableAt <= probe <= staking.withdrawalRequests(pid).expiresAt
    ]
    assert executable, "expected at least one open window"
    for pid in pids:
        assert staking.positions(pid).amount == 0  # reserved chunks earn nothing


def test_aud08_pause_does_not_block_merits_claims(project, admin, zdao, zrec, staking, alice):
    from tests.conftest import deploy_claim

    c = deploy_claim(project, admin, zdao, zrec, staking)
    staking.grantRole(staking.CLAIM_ROLE(), c.address, sender=admin)
    leaves = [leaf_hash(alice.address, 100, MERITS)]
    c.setMerkleRoot(merkle_root(leaves), sender=admin)

    staking.pause(72 * 3600, sender=admin)
    c.claim(100, MERITS, True, merkle_proof(leaves, 0), sender=alice)
    assert staking.positions(staking.positionsOf(alice.address)[-1]).amount == 100 * ZREC


@accepted("AUD-10")
def test_aud10_owed_rewards_exceed_reserve(chain, staking, zrec, minter, alice):
    """Hard cap keeps unmintable rewards as `owed`; displayed liabilities can exceed the remaining reserve."""
    pid = _deposit(zrec, staking, minter, alice, 600_000_000 * ZREC)
    chain.mine(timestamp=staking.genesis() + 2 * YEAR)
    assert staking.pendingRewards(pid) <= staking.pendingStakingReserve()
