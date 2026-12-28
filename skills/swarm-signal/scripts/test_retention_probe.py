"""Synthetic local adversarial retention probe; no deletion or production edits."""
import copy
import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from evidence_bus import EvidenceBus
import failure_card_lifetime as lifetime
from test_failure_card_lifetime import fixture

class RetentionProbe(unittest.TestCase):
    def test_bus_is_reference_index_not_blob_verifier(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            db = root / "audit.sqlite"
            artifact = root / "dummy.bin"
            original = b"synthetic only: original"
            artifact.write_bytes(original)
            digest = hashlib.sha256(original).hexdigest()
            reference = f"local:dummy.bin sha256:{digest}"
            with EvidenceBus(db, budget=10) as bus:
                self.assertTrue(bus.hypothesis("b", 1, "independent"))
                self.assertTrue(bus.publish("a", 1, "retention", "synthetic", reference))
                before = bus.observe()
                self.assertEqual(len(bus.search("b", "retention")), 1)
            artifact.rename(root / "retained-original.bin")
            # Existing reference now points at different bytes. Preserve original.
            artifact.write_bytes(b"synthetic only: modified")
            self.assertNotEqual(hashlib.sha256(artifact.read_bytes()).hexdigest(), digest)
            with EvidenceBus(db) as bus:
                self.assertEqual(bus.observe(), before)
                self.assertEqual(bus.search("b", "retention")[0]["event"]["evidence"], reference)
            artifact.rename(root / "retained-modified.bin")
            self.assertFalse(artifact.exists())
            with EvidenceBus(db) as bus:
                self.assertEqual(bus.observe(), before)
                self.assertEqual(bus.search("b", "retention")[0]["event"]["evidence"], reference)
                # Immutable existing event: accepting same identity with edited reference fails.
                with self.assertRaises(ValueError):
                    bus.publish("a", 1, "retention", "synthetic", "replacement")
                self.assertEqual(bus.observe(), before)
            print("BUS: original/modified/missing reference all indexed; audit rows exact and immutable; bytes not verified")

    def test_existing_lifetime_retains_metadata_and_fails_closed(self):
        original = fixture()
        records = []
        for label in ["fresh", "expiry-boundary", "missing", "unavailable", "unknown-clock"]:
            value = copy.deepcopy(original)
            if label == "expiry-boundary":
                value["clock"]["now_ms"] = 200
            elif label == "missing":
                value["blobs"] = {}
            elif label == "unavailable":
                value["records"][0].update(evidence_access="UNAVAILABLE", reason="withdrawn")
            elif label == "unknown-clock":
                value["clock"] = dict(clock_id=None, now_ms=None, evidence_sha256=None, reason="unknown")
            before = copy.deepcopy(value)
            result = lifetime.audit(value)
            self.assertEqual(value, before)
            self.assertEqual(len(result["history"]), 1)
            self.assertEqual(result["history"][0]["record"], original["records"][0] if label != "unavailable" else value["records"][0])
            self.assertFalse(result["deletion_allowed"])
            self.assertFalse(result["automatic_stop_allowed"])
            self.assertEqual(result["advice"], "AVOID_EXACT_REPEAT_ADVISORY" if label == "fresh" else "RETEST")
            records.append({"case": label, "advice": result["advice"], "time": result["history"][0]["time_status"], "access": result["history"][0]["access_status"], "history_rows": len(result["history"])})
        modified = copy.deepcopy(original)
        digest = next(iter(modified["blobs"]))
        modified["blobs"][digest] = "00"
        with self.assertRaisesRegex(ValueError,"hash mismatch"):
            lifetime.audit(modified)
        # Failed read/audit has not rewritten original metadata or input.
        self.assertEqual(lifetime.audit(original)["advice"], "AVOID_EXACT_REPEAT_ADVISORY")
        print("LIFETIME:", json.dumps(records, sort_keys=True), "modified blob rejected")

if __name__ == "__main__":
    unittest.main(verbosity=2)
