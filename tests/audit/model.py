"""Exact (rational) reference model of the staking math, straight from the spec."""
from fractions import Fraction

YEAR = 365 * 24 * 3600
MONTH = YEAR // 12
FACTOR = 10**5  # ZREC unit -> ZDAO unit at 100%


def reward_exact(amount: int, elapsed: int) -> Fraction:
    """§6.2: reward = amount · Σ_n r_n · t_n / Y, r_n = 1 / 2^(n-1). Year-by-year sum."""
    total = Fraction(0)
    remaining = elapsed
    n = 1
    while remaining > 0 and n <= 64:
        t = min(remaining, YEAR)
        total += Fraction(amount * FACTOR * t, YEAR * 2 ** (n - 1))
        remaining -= t
        n += 1
    return total


def vested_exact(initial: int, elapsed: int) -> int:
    """§5.5: 6-month cliff, then 2% of the initial allocation per completed month."""
    if elapsed < 6 * MONTH:
        return 0
    tranches = min((elapsed - 6 * MONTH) // MONTH, 50)
    return initial * tranches // 50
