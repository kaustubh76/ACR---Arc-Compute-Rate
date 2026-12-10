// SPDX-License-Identifier: MIT
pragma solidity 0.8.24;

import {Test, Vm} from "forge-std/Test.sol";
import {EvidenceLedger} from "../src/EvidenceLedger.sol";

/// Tests for the evidence ledger. The property that matters is the one a
/// verifier leans on: once a subject is recorded, nothing can point it at
/// different bytes. So most cases here are refusals — a second record of the
/// same subject, across calls or inside one batch, a stranger recording, a
/// record that names no bytes or no blob.
contract EvidenceLedgerTest is Test {
    EvidenceLedger internal ledger;

    address internal deployer = address(0xD3);
    address internal stranger = address(0xBAD);
    address internal oracle = address(0x0AC1E);
    address internal wallet = address(0x3A11E7);

    bytes32 internal constant H1 = keccak256("bundle-1");
    bytes32 internal constant H2 = keccak256("bundle-2");
    bytes32 internal constant BLOB = keccak256("blob-1");

    event Recorded(
        bytes32 indexed subject,
        uint8 indexed kind,
        address indexed recorder,
        bytes32 contentHash,
        bytes32 blobId,
        string morseRef
    );

    function setUp() public {
        vm.warp(1_790_000_000);
        vm.prank(deployer);
        ledger = new EvidenceLedger();
    }

    function _one(bytes32 s) internal pure returns (bytes32[] memory a) {
        a = new bytes32[](1);
        a[0] = s;
    }

    function _three(uint64 ts) internal view returns (bytes32[] memory a) {
        a = new bytes32[](3);
        a[0] = ledger.printSubject(oracle, bytes32("ACR-INF"), ts);
        a[1] = ledger.printSubject(oracle, bytes32("ACR-GPU"), ts);
        a[2] = ledger.printSubject(oracle, bytes32("ACR-DATA"), ts);
    }

    // --- roles ---

    function test_deployer_is_owner_and_recorder() public view {
        assertEq(ledger.owner(), deployer);
        assertTrue(ledger.isRecorder(deployer));
        assertFalse(ledger.isRecorder(stranger));
    }

    function test_a_stranger_cannot_record() public {
        bytes32[] memory s = _one(ledger.printSubject(oracle, bytes32("ACR-INF"), 3600));
        vm.prank(stranger);
        vm.expectRevert(bytes("not recorder"));
        ledger.record(1, s, H1, BLOB, "m");
    }

    function test_only_owner_sets_recorders() public {
        vm.prank(stranger);
        vm.expectRevert(bytes("not owner"));
        ledger.setRecorder(stranger, true);

        vm.prank(deployer);
        ledger.setRecorder(stranger, true);
        assertTrue(ledger.isRecorder(stranger));

        vm.prank(deployer);
        vm.expectRevert(bytes("zero recorder"));
        ledger.setRecorder(address(0), true);
    }

    function test_a_revoked_recorder_cannot_record() public {
        vm.startPrank(deployer);
        ledger.setRecorder(stranger, true);
        ledger.setRecorder(stranger, false);
        vm.stopPrank();
        bytes32[] memory s = _one(ledger.printSubject(oracle, bytes32("ACR-INF"), 3600));
        vm.prank(stranger);
        vm.expectRevert(bytes("not recorder"));
        ledger.record(1, s, H1, BLOB, "m");
    }

    function test_two_step_ownership() public {
        vm.prank(stranger);
        vm.expectRevert(bytes("not owner"));
        ledger.transferOwnership(stranger);

        vm.prank(deployer);
        vm.expectRevert(bytes("zero owner"));
        ledger.transferOwnership(address(0));

        vm.prank(deployer);
        ledger.transferOwnership(wallet);
        assertEq(ledger.owner(), deployer, "nothing moves until accepted");

        vm.prank(stranger);
        vm.expectRevert(bytes("not pending owner"));
        ledger.acceptOwnership();

        vm.prank(wallet);
        ledger.acceptOwnership();
        assertEq(ledger.owner(), wallet);
        assertEq(ledger.pendingOwner(), address(0));
    }

    // --- recording ---

    function test_record_a_fixing_stores_every_index_and_emits() public {
        bytes32[] memory s = _three(1_789_999_200);
        for (uint256 i = 0; i < s.length; i++) {
            vm.expectEmit(true, true, true, true, address(ledger));
            emit Recorded(s[i], 1, deployer, H1, BLOB, "acr-proof-of-print/prints/7");
        }
        vm.prank(deployer);
        ledger.record(1, s, H1, BLOB, "acr-proof-of-print/prints/7");

        assertEq(ledger.count(), 3);
        for (uint256 i = 0; i < s.length; i++) {
            EvidenceLedger.Entry memory e = ledger.entryOf(s[i]);
            assertEq(e.contentHash, H1);
            assertEq(e.blobId, BLOB);
            assertEq(e.recordedAt, uint64(block.timestamp));
            assertEq(e.kind, 1);
            assertEq(e.recorder, deployer);
            assertTrue(ledger.isRecorded(s[i]));
            assertEq(ledger.subjectAt(i), s[i]);
        }
    }

    function test_a_recorded_subject_can_never_be_repointed() public {
        bytes32[] memory s = _one(ledger.printSubject(oracle, bytes32("ACR-INF"), 3600));
        vm.startPrank(deployer);
        ledger.record(1, s, H1, BLOB, "m");
        vm.expectRevert(bytes("already recorded"));
        ledger.record(1, s, H2, BLOB, "m");
        // Not even with the very same bytes: write-once means once.
        vm.expectRevert(bytes("already recorded"));
        ledger.record(1, s, H1, BLOB, "m");
        vm.stopPrank();
        assertEq(ledger.entryOf(s[0]).contentHash, H1);
    }

    function test_a_duplicate_inside_one_batch_reverts_the_whole_batch() public {
        bytes32 a = ledger.printSubject(oracle, bytes32("ACR-INF"), 3600);
        bytes32 b = ledger.printSubject(oracle, bytes32("ACR-GPU"), 3600);
        bytes32[] memory s = new bytes32[](3);
        s[0] = a;
        s[1] = b;
        s[2] = a;
        vm.prank(deployer);
        vm.expectRevert(bytes("already recorded"));
        ledger.record(1, s, H1, BLOB, "m");
        assertFalse(ledger.isRecorded(a), "nothing half-applied");
        assertFalse(ledger.isRecorded(b), "nothing half-applied");
        assertEq(ledger.count(), 0);
    }

    function test_refuses_a_record_that_names_nothing() public {
        bytes32[] memory s = _one(ledger.printSubject(oracle, bytes32("ACR-INF"), 3600));
        vm.startPrank(deployer);
        vm.expectRevert(bytes("bad kind"));
        ledger.record(0, s, H1, BLOB, "m");
        vm.expectRevert(bytes("bad kind"));
        ledger.record(3, s, H1, BLOB, "m");
        vm.expectRevert(bytes("no content"));
        ledger.record(1, s, bytes32(0), BLOB, "m");
        vm.expectRevert(bytes("no blob"));
        ledger.record(1, s, H1, bytes32(0), "m");
        vm.expectRevert(bytes("zero subject"));
        ledger.record(1, _one(bytes32(0)), H1, BLOB, "m");
        vm.stopPrank();
    }

    function test_batch_bounds() public {
        vm.startPrank(deployer);
        vm.expectRevert(bytes("bad batch"));
        ledger.record(1, new bytes32[](0), H1, BLOB, "m");

        bytes32[] memory big = new bytes32[](17);
        for (uint256 i = 0; i < big.length; i++) {
            big[i] = ledger.printSubject(oracle, bytes32("ACR-INF"), uint64(3600 * (i + 1)));
        }
        vm.expectRevert(bytes("bad batch"));
        ledger.record(1, big, H1, BLOB, "m");

        bytes32[] memory full = new bytes32[](16);
        for (uint256 i = 0; i < full.length; i++) full[i] = big[i];
        ledger.record(1, full, H1, BLOB, "m");
        vm.stopPrank();
        assertEq(ledger.count(), 16);
    }

    function test_a_decision_records_under_its_own_kind() public {
        bytes32 dh = keccak256("decision");
        bytes32[] memory s = _one(ledger.decisionSubject(wallet, dh));
        vm.prank(deployer);
        ledger.record(2, s, H2, BLOB, "acr-proof-of-print/decisions/0");
        assertEq(ledger.entryOf(s[0]).kind, 2);
    }

    // --- subjects ---

    function test_subjects_are_domain_separated() public view {
        bytes32 x = bytes32("ACR-INF");
        // a print and a decision never collide, even over the same words
        assertTrue(ledger.printSubject(oracle, x, 0) != ledger.decisionSubject(oracle, x));
        // two oracles never collide on the same index and timestamp
        assertTrue(ledger.printSubject(oracle, x, 3600) != ledger.printSubject(wallet, x, 3600));
        // two timestamps never collide
        assertTrue(ledger.printSubject(oracle, x, 3600) != ledger.printSubject(oracle, x, 7200));
        // the formula is the published one, so an off-chain port can match it
        assertEq(ledger.printSubject(oracle, x, 3600), keccak256(abi.encode(uint8(1), oracle, x, uint64(3600))));
        assertEq(ledger.decisionSubject(wallet, x), keccak256(abi.encode(uint8(2), wallet, x)));
    }

    function test_an_absent_subject_reads_as_zero_not_a_revert() public view {
        EvidenceLedger.Entry memory e = ledger.entryOf(keccak256("never"));
        assertEq(e.contentHash, bytes32(0));
        assertEq(e.recordedAt, 0);
        assertFalse(ledger.isRecorded(keccak256("never")));
    }

    function testFuzz_record_then_read(bytes32 subject, bytes32 content, bytes32 blob, uint8 kindSeed) public {
        vm.assume(subject != bytes32(0) && content != bytes32(0) && blob != bytes32(0));
        uint8 kind = (kindSeed % 2) + 1;
        vm.prank(deployer);
        ledger.record(kind, _one(subject), content, blob, "m");
        EvidenceLedger.Entry memory e = ledger.entryOf(subject);
        assertEq(e.contentHash, content);
        assertEq(e.blobId, blob);
        assertEq(e.kind, kind);
        vm.prank(deployer);
        vm.expectRevert(bytes("already recorded"));
        ledger.record(kind, _one(subject), content, blob, "m");
    }
}
