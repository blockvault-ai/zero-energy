// SPDX-License-Identifier: MIT
pragma solidity 0.8.38;

import {ERC20} from "@openzeppelin/contracts/token/ERC20/ERC20.sol";
import {
    ERC20Burnable
} from "@openzeppelin/contracts/token/ERC20/extensions/ERC20Burnable.sol";
import {AccessControl} from "@openzeppelin/contracts/access/AccessControl.sol";

/// @notice ZERO DAO (ZDAO) — governance & incentive token. 8 decimals.
/// @dev
///  - MAX_SUPPLY lives here (I-1). Burning restores capacity under MAX_SUPPLY (I-2).
///  - The 500M staking reserve is enforced HERE, in non-upgradable code (I-3):
///    only `stakingMinter` (the Official Staking System, set once) mints against
///    it, `stakingMinted` only grows, and every other minter must always leave
///    room for the unminted reserve:
///        totalSupply + (STAKING_RESERVE - stakingMinted) <= MAX_SUPPLY
///  - No minting role is granted at construction (§8.2: no individual minters).
contract ZDAO is ERC20, ERC20Burnable, AccessControl {
    /// @dev Non-staking issuance: Claim (Presale) and governance-approved strategic issuance.
    bytes32 public constant MINTER_ROLE = keccak256("MINTER_ROLE");

    /// @dev 1_000_000_000 ZDAO with 8 decimals.
    uint256 public constant MAX_SUPPLY = 1_000_000_000 * 1e8;
    /// @dev 500_000_000 ZDAO reserved exclusively for staking rewards.
    uint256 public constant STAKING_RESERVE = 500_000_000 * 1e8;

    /// @dev The only address allowed to mint against the staking reserve. Set once.
    address public stakingMinter;
    /// @dev Cumulative ZDAO minted against the reserve. Only grows (burn does not rewind it).
    uint256 public stakingMinted;

    event StakingMinterSet(address indexed stakingMinter);

    constructor(address admin) ERC20("ZERO DAO", "ZDAO") {
        _grantRole(DEFAULT_ADMIN_ROLE, admin);
    }

    /// @notice Bind the staking reserve to the Official Staking System. Irreversible.
    function setStakingMinter(
        address stakingMinter_
    ) external onlyRole(DEFAULT_ADMIN_ROLE) {
        require(
            stakingMinter == address(0),
            "ZDAO: staking minter already set"
        );
        require(stakingMinter_ != address(0), "ZDAO: zero staking minter");
        stakingMinter = stakingMinter_;
        emit StakingMinterSet(stakingMinter_);
    }

    function decimals() public pure override returns (uint8) {
        return 8;
    }

    /// @dev Invariant I-1: totalSupply <= MAX_SUPPLY, verified on every mint.
    function _update(
        address from,
        address to,
        uint256 value
    ) internal override {
        if (from == address(0)) {
            require(
                totalSupply() + value <= MAX_SUPPLY,
                "ZDAO: max supply exceeded"
            );
        }
        super._update(from, to, value);
    }

    /// @notice Non-staking mint. Can never consume the unminted staking reserve (I-3).
    function mint(address to, uint256 amount) external onlyRole(MINTER_ROLE) {
        require(
            amount <= nonStakingCapacity(),
            "ZDAO: staking reserve protected"
        );
        _mint(to, amount);
    }

    /// @notice Staking reward mint. Only the Official Staking System, capped at 500M cumulative.
    function mintStakingReward(address to, uint256 amount) external {
        require(msg.sender == stakingMinter, "ZDAO: not staking minter");
        stakingMinted += amount;
        require(
            stakingMinted <= STAKING_RESERVE,
            "ZDAO: staking reserve exceeded"
        );
        _mint(to, amount);
    }

    /// @notice ZDAO that non-staking minters can still mint: MAX_SUPPLY minus
    ///         current supply minus the part of the staking reserve not yet minted.
    function nonStakingCapacity() public view returns (uint256) {
        uint256 committed = totalSupply() + (STAKING_RESERVE - stakingMinted);
        return committed >= MAX_SUPPLY ? 0 : MAX_SUPPLY - committed;
    }
}
