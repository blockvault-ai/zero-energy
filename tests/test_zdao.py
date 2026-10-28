import ape
import pytest

MAX_SUPPLY = 1_000_000_000 * 10**8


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


def test_mint_reverts_over_max_supply(zdao, minter, alice):
    with ape.reverts("ZDAO: max supply exceeded"):
        zdao.mint(alice.address, MAX_SUPPLY + 1, sender=minter)


def test_mint_up_to_max_supply(zdao, minter, alice):
    zdao.mint(alice.address, MAX_SUPPLY, sender=minter)
    assert zdao.totalSupply() == MAX_SUPPLY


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