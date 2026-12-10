// SPDX-License-Identifier: MIT
pragma solidity ^0.8.24;

import {Script, console} from "forge-std/Script.sol";
import {ACROracleV2} from "../src/ACROracleV2.sol";
import {EvidenceLedger} from "../src/EvidenceLedger.sol";

/// @notice Deploy the Proof-of-Print pair on Arc testnet: a DEDICATED
///         ACROracleV2 and the EvidenceLedger that records what each of its
///         prints was made from.
///
///   Dedicated, not the existing testnet v2: that oracle accepts only the
///   Circle-held press signer, and the hosted press can post to it between our
///   prints, which would leave prints on it with no recorded inputs. Here the
///   deployer is owner and sole signer of the oracle and owner and recorder of
///   the ledger, so every print on this oracle comes from the producer that
///   stores its inputs.
///
///   No signer env on purpose: the constructor makes the deployer the signer
///   (ACROracleV2.sol constructor), and a second signer would be a second way
///   to post a print with no evidence.
///
///   DEPLOYER_PRIVATE_KEY=0x… \
///   forge script script/DeployProof.s.sol --rpc-url $ACR_ARC_RPC_URL --broadcast
contract DeployProof is Script {
    function run() external returns (ACROracleV2 oracle, EvidenceLedger ledger) {
        // Same bound as the press oracle (docs/SECURITY-AUDIT.md C2). Probe P4
        // measured the largest hourly move over 48 fixings at 12.2% (ACR-GPU).
        uint256 maxMoveBps = vm.envOr("ACR_ORACLE_MAX_MOVE_BPS", uint256(2_000));

        vm.startBroadcast();
        oracle = new ACROracleV2(maxMoveBps);
        ledger = new EvidenceLedger();
        vm.stopBroadcast();

        console.log("ACROracleV2 (proof) :", address(oracle));
        console.log("EvidenceLedger      :", address(ledger));
        console.log("signer + recorder   :", msg.sender);
        console.log("");
        console.log("Set ACR_PROOF_ORACLE_ADDRESS and ACR_EVIDENCE_LEDGER_ADDRESS to the two above.");
        console.log("NEVER set ACR_ORACLE_V2_ADDRESS to the proof oracle: the press would post to it.");
    }
}
