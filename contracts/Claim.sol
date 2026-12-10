// SPDX-License-Identifier: MIT
pragma solidity 0.8.38;

import {AccessControl} from "@openzeppelin/contracts/access/AccessControl.sol";
import {
    MerkleProof
} from "@openzeppelin/contracts/utils/cryptography/MerkleProof.sol";
import {ZDAO} from "./ZDAO.sol";
import {ZREC} from "./ZREC.sol";
import {IStaking} from "./interfaces/IStaking.sol";

/// @notice Claim — resolves TOKEN ZERO minting rights (Presale) and Merits
/// allocations against a published Merkle root. Single consumption (invariant I-5).
/// @dev
///  - One allocation per (account, kind). Consumption is keyed by that pair, so it
///    survives any root update: an allocation can never be claimed twice (I-5).
///  - Leaf = keccak256(bytes.concat(keccak256(abi.encode(account, amount, kind))))
///    (OpenZeppelin StandardMerkleTree format).
///  - Root: published once by ROOT_SETTER_ROLE; afterwards it can only be changed
///    by DEFAULT_ADMIN_ROLE, which must be the governance timelock (§5.6, §8.3).
///  - Staking target and t0 are immutable; t0 is the staking genesis (TGE).
///  - Leaf amounts are in whole-token units (1 TOKEN ZERO = 1 ZDAO = 1 ZREC);
///    the contract scales by decimals when minting (ZDAO x1e8, ZREC x1e3).
contract Claim is AccessControl {
    bytes32 public constant ROOT_SETTER_ROLE = keccak256("ROOT_SETTER_ROLE");

    enum Kind {
        PRESALE,
        MERITS
    }

    ZDAO public immutable zdao;
    ZREC public immutable zrec;
    IStaking public immutable staking;

    /// @dev TGE reference date (t0). Claim window is [t0, t0 + WINDOW].
    uint256 public immutable t0;
    uint256 public constant WINDOW = 180 days;

    bytes32 public merkleRoot;
    /// @dev account => kind => consumed. Independent of the tree layout.
    mapping(address => mapping(Kind => bool)) public claimed;

    event MerkleRootSet(bytes32 indexed root);
    event MerkleRootUpdated(bytes32 indexed oldRoot, bytes32 indexed newRoot);
    event Claimed(
        address indexed account,
        uint256 amount,
        Kind indexed kind,
        bool indexed asZrec
    );

    /// @param admin Governance timelock (only party able to update a published root).
    /// @param rootSetter Operator that publishes the initial root (one shot).
    constructor(
        address admin,
        address rootSetter,
        ZDAO zdao_,
        ZREC zrec_,
        IStaking staking_
    ) {
        require(address(staking_) != address(0), "Claim: zero staking");
        _grantRole(DEFAULT_ADMIN_ROLE, admin);
        _grantRole(ROOT_SETTER_ROLE, rootSetter);
        zdao = zdao_;
        zrec = zrec_;
        staking = staking_;
        t0 = staking_.genesis();
    }

    /// @notice Publish the consolidated allocation root. Callable once.
    function setMerkleRoot(bytes32 root) external onlyRole(ROOT_SETTER_ROLE) {
        require(merkleRoot == bytes32(0), "Claim: root already set");
        require(root != bytes32(0), "Claim: zero root");
        merkleRoot = root;
        _revokeRole(ROOT_SETTER_ROLE, msg.sender);
        emit MerkleRootSet(root);
    }

    /// @notice Replace a published root. Governance timelock only (§5.6).
    function updateMerkleRoot(
        bytes32 root
    ) external onlyRole(DEFAULT_ADMIN_ROLE) {
        require(merkleRoot != bytes32(0), "Claim: root not set");
        require(root != bytes32(0), "Claim: zero root");
        emit MerkleRootUpdated(merkleRoot, root);
        merkleRoot = root;
    }

    function windowOpen() public view returns (bool) {
        return block.timestamp >= t0 && block.timestamp <= t0 + WINDOW;
    }

    function leafHash(
        address account,
        uint256 amount,
        Kind kind
    ) public pure returns (bytes32) {
        return
            keccak256(
                bytes.concat(keccak256(abi.encode(account, amount, kind)))
            );
    }

    /// @notice Claim the caller's allocation.
    ///         Presale: choose ZDAO (asZrec=false) or ZREC (asZrec=true).
    ///         Merits: always ZREC (asZrec must be true), auto-deposited in staking.
    function claim(
        uint256 amount,
        Kind kind,
        bool asZrec,
        bytes32[] calldata proof
    ) external {
        require(windowOpen(), "Claim: window closed");
        require(merkleRoot != bytes32(0), "Claim: root not set");
        require(!claimed[msg.sender][kind], "Claim: already claimed");
        require(
            MerkleProof.verify(
                proof,
                merkleRoot,
                leafHash(msg.sender, amount, kind)
            ),
            "Claim: invalid proof"
        );

        claimed[msg.sender][kind] = true;

        if (kind == Kind.PRESALE) {
            if (asZrec) {
                zrec.mint(msg.sender, amount * 1e3, ZREC.Origin.PRESALE);
            } else {
                zdao.mint(msg.sender, amount * 1e8);
            }
        } else {
            require(asZrec, "Claim: merits must be ZREC");
            zrec.mint(address(staking), amount * 1e3, ZREC.Origin.MERITS);
            staking.depositMerits(msg.sender, amount * 1e3);
        }

        emit Claimed(msg.sender, amount, kind, asZrec);
    }
}
