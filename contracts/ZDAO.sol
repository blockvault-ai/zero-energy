// SPDX-License-Identifier: MIT
pragma solidity 0.8.38;

import {ERC20} from "@openzeppelin/contracts/token/ERC20/ERC20.sol";
import {
    ERC20Burnable
} from "@openzeppelin/contracts/token/ERC20/extensions/ERC20Burnable.sol";
import {AccessControl} from "@openzeppelin/contracts/access/AccessControl.sol";

/// @notice ZERO DAO (ZDAO) — governance & incentive token. 8 decimals.
/// @dev MAX_SUPPLY lives here (invariant I-1). Minting restricted to MINTER_ROLE.
///      Burning reduces totalSupply and restores minting capacity under MAX_SUPPLY.
contract ZDAO is ERC20, ERC20Burnable, AccessControl {
    bytes32 public constant MINTER_ROLE = keccak256("MINTER_ROLE");

    /// @dev 1_000_000_000 ZDAO with 8 decimals.
    uint256 public constant MAX_SUPPLY = 1_000_000_000 * 1e8;

    constructor(address admin) ERC20("ZERO DAO", "ZDAO") {
        _grantRole(DEFAULT_ADMIN_ROLE, admin);
        _grantRole(MINTER_ROLE, admin);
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

    function mint(address to, uint256 amount) external onlyRole(MINTER_ROLE) {
        _mint(to, amount);
    }
}
