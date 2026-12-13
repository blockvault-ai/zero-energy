"""Merkle tree helpers matching the Claim contract's leaf encoding.

Leaf = keccak256(keccak256(abi.encode(account, amount, kind)))   (OZ StandardMerkleTree)
where kind is uint8 (0 = PRESALE, 1 = MERITS). Pairs are hashed sorted, as
OpenZeppelin's MerkleProof expects. An unpaired node is promoted unchanged and
contributes no proof element at that level.

Claim consumes one allocation per (account, kind): use `build_allocations`, which
rejects duplicates, to generate production roots.
"""
from eth_abi import encode
from eth_utils import keccak, to_checksum_address


def leaf_hash(account: str, amount: int, kind: int) -> bytes:
    return keccak(keccak(encode(["address", "uint256", "uint8"], [account, amount, kind])))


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
        sibling = idx ^ 1
        if sibling < len(level):  # an unpaired node is promoted: no element
            proof.append(level[sibling])
        idx //= 2
    return proof


def build_allocations(allocations: list[tuple[str, int, int]]):
    """(account, amount, kind) list -> (root, {(account, kind): proof}).

    Raises on duplicated (account, kind): Claim would only honour one of them.
    """
    keys = [(to_checksum_address(a), k) for a, _, k in allocations]
    if len(set(keys)) != len(keys):
        raise ValueError("duplicated (account, kind) allocation")
    leaves = [leaf_hash(a, amount, k) for a, amount, k in allocations]
    return merkle_root(leaves), {key: merkle_proof(leaves, i) for i, key in enumerate(keys)}