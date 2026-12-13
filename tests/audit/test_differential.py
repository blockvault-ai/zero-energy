"""Approach 1 — differential fuzzing: contract math vs exact rational model."""
import math

from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from tests.audit.model import YEAR, reward_exact

SETTINGS = settings(
    max_examples=300,
    deadline=None,
    suppress_health_check=[HealthCheck.function_scoped_fixture],
)

amounts = st.integers(min_value=0, max_value=10**15)  # up to 1e12 ZREC
elapsed = st.integers(min_value=0, max_value=70 * YEAR)


@SETTINGS
@given(amount=amounts, t=elapsed)
def test_reward_matches_spec_floor(staking, amount, t):
    """rewardFor must equal floor(exact spec reward) (64-year clamp aside)."""
    expected = math.floor(reward_exact(amount, t))
    assert staking.rewardFor(amount, t) == expected


@SETTINGS
@given(amount=amounts, a=elapsed, b=elapsed)
def test_reward_monotonic_in_time(staking, amount, a, b):
    lo, hi = sorted((a, b))
    assert staking.rewardFor(amount, lo) <= staking.rewardFor(amount, hi)


@SETTINGS
@given(amount=amounts, t=elapsed)
def test_reward_never_reaches_twice_principal(staking, amount, t):
    assert staking.rewardFor(amount, t) < 2 * amount * 10**5 or amount == 0


@SETTINGS
@given(a=st.integers(0, 10**12), b=st.integers(0, 10**12), t=elapsed)
def test_reward_split_is_not_profitable(staking, a, b, t):
    """Splitting a deposit into two positions never yields more than one position."""
    assert staking.rewardFor(a, t) + staking.rewardFor(b, t) <= staking.rewardFor(a + b, t)
