import pytest
from ape import accounts, chain, project


@pytest.fixture(scope="session")
def admin(accounts):
    return accounts[0]


@pytest.fixture(scope="session")
def minter(accounts):
    return accounts[1]


@pytest.fixture(scope="session")
def alice(accounts):
    return accounts[2]


@pytest.fixture(scope="session")
def bob(accounts):
    return accounts[3]


@pytest.fixture(scope="session")
def zdao(admin, minter, project):
    token = admin.deploy(project.ZDAO, admin.address)
    token.grantRole(token.MINTER_ROLE(), minter.address, sender=admin)
    return token


@pytest.fixture(scope="session")
def zrec(admin, minter, project):
    token = admin.deploy(project.ZREC, admin.address)
    token.grantRole(token.MINTER_ROLE(), minter.address, sender=admin)
    return token


@pytest.fixture(scope="session")
def staking(admin, project):
    return admin.deploy(project.MockStaking)


@pytest.fixture(scope="session")
def claim(admin, project, zdao, zrec, staking):
    t0 = chain.pending_timestamp
    c = admin.deploy(project.Claim, admin.address, zdao.address, zrec.address, t0)
    # Grant MINTER_ROLE on both tokens to the Claim contract.
    zdao.grantRole(zdao.MINTER_ROLE(), c.address, sender=admin)
    zrec.grantRole(zrec.MINTER_ROLE(), c.address, sender=admin)
    c.setStaking(staking.address, sender=admin)
    return c