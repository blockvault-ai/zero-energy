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
/// @dev Leaf amounts are in whole-token units (1 TOKEN ZERO = 1 ZDAO = 1 ZREC);
///      the contract scales by decimals when minting (ZDAO x1e8, ZREC x1e3).
contract Claim is AccessControl {
    bytes32 public constant ROOT_SETTER_ROLE = keccak256("ROOT_SETTER_ROLE");

    enum Kind {
        PRESALE,
        MERITS
    }

    ZDAO public immutable zdao;
    ZREC public immutable zrec;
    IStaking public staking;

    /// @dev TGE reference date (t0). Claim window is [t0, t0 + WINDOW].
    uint256 public immutable t0;
    uint256 public constant WINDOW = 180 days;

    bytes32 public merkleRoot;
    mapping(bytes32 => bool) public claimed; // leafHash => consumed

    event Claimed(
        address indexed account,
        uint256 amount,
        Kind indexed kind,
        bool indexed asZrec
    );

    constructor(address admin, ZDAO zdao_, ZREC zrec_, uint256 t0_) {
        _grantRole(DEFAULT_ADMIN_ROLE, admin);
        _grantRole(ROOT_SETTER_ROLE, admin);
        zdao = zdao_;
        zrec = zrec_;
        t0 = t0_;
    }

    function setMerkleRoot(bytes32 root) external onlyRole(ROOT_SETTER_ROLE) {
        merkleRoot = root;
    }

    function setStaking(
        IStaking staking_
    ) external onlyRole(DEFAULT_ADMIN_ROLE) {
        staking = staking_;
    }

    function windowOpen() public view returns (bool) {
        return block.timestamp >= t0 && block.timestamp <= t0 + WINDOW;
    }

    function leafHash(
        uint256 index,
        address account,
        uint256 amount,
        Kind kind
    ) public pure returns (bytes32) {
        return keccak256(abi.encode(index, account, amount, kind));
    }

    /// @notice Presale: choose ZDAO (asZrec=false) or ZREC (asZrec=true).
    ///         Merits: always ZREC (asZrec must be true), auto-deposited in staking.
    function claim(
        uint256 index,
        address account,
        uint256 amount,
        Kind kind,
        bool asZrec,
        bytes32[] calldata proof
    ) external {
        require(windowOpen(), "Claim: window closed");
        require(account == msg.sender, "Claim: not owner of allocation");

        bytes32 leaf = leafHash(index, account, amount, kind);
        require(!claimed[leaf], "Claim: already claimed");
        require(
            MerkleProof.verify(proof, merkleRoot, leaf),
            "Claim: invalid proof"
        );

        claimed[leaf] = true;

        if (kind == Kind.PRESALE) {
            if (asZrec) {
                zrec.mint(account, amount * 1e3, ZREC.Origin.PRESALE);
            } else {
                zdao.mint(account, amount * 1e8);
            }
        } else {
            require(asZrec, "Claim: merits must be ZREC");
            require(address(staking) != address(0), "Claim: staking not set");
            zrec.mint(address(staking), amount * 1e3, ZREC.Origin.MERITS);
            staking.depositMerits(account, amount * 1e3);
        }

        emit Claimed(account, amount, kind, asZrec);
    }
}
