# Test utilities

## merkle.py

Builds the Merkle tree that [`Claim`](../../contracts/Claim.sol) verifies. It is the reference generator for the Genesis allocation set (§5.6).

### Leaf and tree format

```mermaid
flowchart BT
    L0["leaf(alice, 100, PRESALE)"] --> N01["H(sort(leaf0, leaf1))"]
    L1["leaf(bob, 200, PRESALE)"] --> N01
    L2["leaf(alice, 300, MERITS)"] --> N23["H(sort(leaf2, leaf3))"]
    L3["leaf(carol, 400, PRESALE)"] --> N23
    L4["leaf(bob, 50, MERITS)"] --> P4["promoted unchanged"]
    N01 --> N03["H(sort(n01, n23))"]
    N23 --> N03
    N03 --> ROOT["root = H(sort(n03, leaf4))"]
    P4 --> ROOT
```

| Element | Definition |
| --- | --- |
| Leaf | `keccak256(keccak256(abi.encode(address account, uint256 amount, uint8 kind)))` |
| `kind` | `0` = Presale (TOKEN ZERO), `1` = Merits |
| `amount` | Whole tokens (1 TOKEN ZERO = 1 ZDAO = 1 ZREC) |
| Inner node | `keccak256(min(a, b) ‖ max(a, b))` — sorted pair, as OpenZeppelin `MerkleProof` expects |
| Odd level | The unpaired node is promoted unchanged and adds **no** element to the proof |

The double hash matches OpenZeppelin's `StandardMerkleTree` and makes a 64-byte inner node impossible to pass off as a leaf.

### API

| Function | Returns |
| --- | --- |
| `leaf_hash(account, amount, kind)` | Leaf bytes |
| `build_tree(leaves)` | All levels, leaves first |
| `merkle_root(leaves)` | Root (`0x00…` for an empty list) |
| `merkle_proof(leaves, index)` | Sibling path for leaf `index` |
| `build_allocations([(account, amount, kind), …])` | `(root, {(account, kind): proof})`. **Raises on duplicated `(account, kind)`**, because `Claim` consumes one allocation per pair |

```python
from tests.utils.merkle import build_allocations

root, proofs = build_allocations([
    (alice.address, 1_000, 0),   # Presale
    (alice.address, 5_000, 1),   # Merits
    (bob.address, 250, 0),
])
claim.setMerkleRoot(root, sender=root_setter)
claim.claim(1_000, 0, False, proofs[(alice.address, 0)], sender=alice)   # Presale as ZDAO
claim.claim(5_000, 1, True, proofs[(alice.address, 1)], sender=alice)    # Merits as staked ZREC
```

Addresses in the returned dict are checksummed.
