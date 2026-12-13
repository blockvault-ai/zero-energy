import ape
import pytest

MAX_SUPPLY = 1_000_000_000 * 10**8
RESERVE = 500_000_000 * 10**8


@pytest.fixture
def fresh(admin, minter, bob, project):
    """Isolated ZDAO: `minter` = non-staking minter, `bob` = staking minter."""
    t = admin.deploy(project.ZDAO, admin.address)
    t.grantRole(t.MINTER_ROLE(), minter.address, sender=admin)
    t.setStakingMinter(bob.address, sender=admin)
    return t


def test_decimals(zdao):
    assert zdao.decimals() == 8


def test_name_symbol(zdao):
    assert zdao.name() == "ZERO DAO"
    assert zdao.symbol() == "ZDAO"


def test_max_supply_constant(zdao):
    assert zdao.MAX_SUPPLY() == MAX_SUPPLY


def test_mint_by_minter(zdao, minter, alice):
    zdao.mint(alice.address, 100 * 10**8, sender=minter)
    assert zdao.balanceOf(alice.address) == 100 * 10**8


def test_mint_reverts_for_non_minter(zdao, alice):
    with ape.reverts():
        zdao.mint(alice.address, 1, sender=alice)


def test_admin_has_no_minting_rights(project, admin):
    t = admin.deploy(project.ZDAO, admin.address)
    assert not t.hasRole(t.MINTER_ROLE(), admin.address)
    with ape.reverts():
        t.mint(admin.address, 1, sender=admin)


def test_non_staking_mint_capped_at_500m(fresh, minter, alice):
    """I-3: non-staking minters can never touch the 500M staking reserve."""
    fresh.mint(alice.address, RESERVE, sender=minter)
    assert fresh.nonStakingCapacity() == 0
    with ape.reverts("ZDAO: staking reserve protected"):
        fresh.mint(alice.address, 1, sender=minter)


def test_mint_up_to_max_supply(fresh, minter, bob, alice):
    fresh.mint(alice.address, RESERVE, sender=minter)
    fresh.mintStakingReward(alice.address, RESERVE, sender=bob)
    assert fresh.totalSupply() == MAX_SUPPLY
    with ape.reverts("ZDAO: staking reserve exceeded"):
        fresh.mintStakingReward(alice.address, 1, sender=bob)


def test_only_staking_minter_mints_rewards(fresh, minter):
    with ape.reverts("ZDAO: not staking minter"):
        fresh.mintStakingReward(minter.address, 1, sender=minter)


def test_staking_minter_set_once(fresh, admin, alice):
    with ape.reverts("ZDAO: staking minter already set"):
        fresh.setStakingMinter(alice.address, sender=admin)


def test_burn_does_not_restore_staking_reserve(fresh, bob, alice):
    """I-2: burning rewards frees MAX_SUPPLY room but never the staking reserve."""
    fresh.mintStakingReward(alice.address, 100 * 10**8, sender=bob)
    fresh.burn(100 * 10**8, sender=alice)
    assert fresh.stakingMinted() == 100 * 10**8
    assert fresh.totalSupply() == 0


def test_staking_mint_frees_no_room_for_others(fresh, minter, bob, alice):
    """Minting rewards consumes reserve, not the non-staking 500M."""
    fresh.mintStakingReward(alice.address, 100 * 10**8, sender=bob)
    assert fresh.nonStakingCapacity() == RESERVE


def test_burn_restores_capacity(zdao, minter, alice):
    zdao.mint(alice.address, 100 * 10**8, sender=minter)
    zdao.burn(40 * 10**8, sender=alice)
    assert zdao.totalSupply() == 60 * 10**8
    # Capacity restored: can mint the burned amount again.
    zdao.mint(alice.address, 40 * 10**8, sender=minter)
    assert zdao.totalSupply() == 100 * 10**8


def test_burn_by_any_holder(zdao, minter, alice):
    zdao.mint(alice.address, 10 * 10**8, sender=minter)
    zdao.burn(10 * 10**8, sender=alice)
    assert zdao.balanceOf(alice.address) == 0