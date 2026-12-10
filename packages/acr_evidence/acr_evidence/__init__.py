"""Proof-of-Print: every ACR print and payment, re-derivable from bytes on Walrus.

A print on the proof oracle is stored with the exact inputs the estimator ran
on (an evidence bundle). The bundle goes to Walrus through Morse, and the
``EvidenceLedger`` on Arc records its sha256 and blob id per print. Anyone can
then fetch the bytes, check them against the ledger, and re-run the estimator
to the very integers the oracle holds.

Kept free of numpy imports at package level: ``pin`` must be able to re-exec
the interpreter with single-threaded BLAS before numpy is ever loaded.
"""

SCHEMA_PRINT = "acr.evidence.print/1"
SCHEMA_DECISION = "acr.evidence.decision/1"
