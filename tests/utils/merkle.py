"""Merkle tree helpers matching the Claim contract's leaf encoding.

Leaf = keccak256(abi.encode(index, account, amount, kind))
where kind is uint8 (0 = PRESALE, 1 = MERITS).
"""
from eth_abi import encode
from eth_utils import keccak


def leaf_hash(index: int, account: str, amount: int, kind: int) -> bytes:
    return keccak(encode(["uint256", "address", "uint256", "uint8"], [index, account, amount, kind]))


def _pair(a: bytes, b: bytes) -> bytes:
    return keccak(a + b if a < b else b + a)


def build_tree(leaves: list[bytes]) -> list[list[bytes]]:
    """Return the full tree as a list of levels (level 0 = leaves)."""
    levels = [leaves]
    current = leaves
    while len(current) > 1:
        next_level = []
        for i in range(0, len(current), 2):
            if i + 1 < len(current):
                next_level.append(_pair(current[i], current[i + 1]))
            else:
                next_level.append(current[i])  # odd node promoted
        levels.append(next_level)
        current = next_level
    return levels


def merkle_root(leaves: list[bytes]) -> bytes:
    if not leaves:
        return b"\x00" * 32
    return build_tree(leaves)[-1][0]


def merkle_proof(leaves: list[bytes], index: int) -> list[bytes]:
    levels = build_tree(leaves)
    proof = []
    idx = index
    for level in levels[:-1]:
        if idx % 2 == 0:
            sibling = level[idx + 1] if idx + 1 < len(level) else level[idx]
        else:
            sibling = level[idx - 1]
        proof.append(sibling)
        idx //= 2
    return proof