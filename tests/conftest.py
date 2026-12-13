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
def treasury(accounts):
    return accounts[4]


@pytest.fixture(scope="session")
def burn_vault(accounts):
    return accounts[5]


@pytest.fixture(scope="session")
def dev_fund(accounts):
    return accounts[6]


@pytest.fixture(scope="session")
def zdao(admin, minter, project):
    token = admin.deploy(project.ZDAO, admin.address)
    token.grantRole(token.MINTER_ROLE(), minter.address, sender=admin)
    return token


@pytest.fixture(scope="session")
def zrec(admin, minter, project):
    """`minter` emulates both Claim (Genesis origins) and Energy Issuance."""
    token = admin.deploy(project.ZREC, admin.address)
    token.grantRole(token.GENESIS_MINTER_ROLE(), minter.address, sender=admin)
    token.grantRole(token.ENERGY_MINTER_ROLE(), minter.address, sender=admin)
    return token


@pytest.fixture(scope="session")
def mock_staking(admin, project):
    return admin.deploy(project.MockStaking, chain.pending_timestamp)


def deploy_claim(project, admin, zdao, zrec, staking):
    """Claim wired to `staking`; admin is both governance and root setter."""
    c = admin.deploy(project.Claim, admin.address, admin.address, zdao.address, zrec.address, staking.address)
    zdao.grantRole(zdao.MINTER_ROLE(), c.address, sender=admin)
    zrec.grantRole(zrec.GENESIS_MINTER_ROLE(), c.address, sender=admin)
    return c


@pytest.fixture(scope="session")
def claim(admin, project, zdao, zrec, mock_staking):
    return deploy_claim(project, admin, zdao, zrec, mock_staking)


@pytest.fixture(scope="session")
def staking(admin, minter, project, zdao, zrec, treasury, burn_vault, dev_fund):
    """Official Staking System. `minter` holds CLAIM_ROLE to emulate the Claim contract."""
    genesis = chain.pending_timestamp
    s = admin.deploy(
        project.Staking,
        admin.address,
        zrec.address,
        zdao.address,
        genesis,
        treasury.address,
        burn_vault.address,
        dev_fund.address,
    )
    zdao.setStakingMinter(s.address, sender=admin)
    s.grantRole(s.CLAIM_ROLE(), minter.address, sender=admin)
    return s