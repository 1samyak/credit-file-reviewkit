from copy import deepcopy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from credit_file_reviewkit import review, packet, ValidationError

EXAMPLE = Path(__file__).parents[1] / "examples" / "fictional-files.json"

class ReviewTests(unittest.TestCase):
    def setUp(self):
        self.doc = json.loads(EXAMPLE.read_text())
    def codes(self):
        return {x["code"] for x in review(self.doc)["findings"]}
    def selection(self):
        return {"input_fingerprint": review(self.doc)["input_fingerprint"],
                "selected":[{"finding_id":"f000001","evidence_ids":["evidence_demo"]}]}
    def test_balance_conflict(self):
        f = review(self.doc)["findings"]
        self.assertEqual([(x["code"],x["field"]) for x in f], [("contradictory_values","balance_minor")])
    def test_same_values(self):
        self.doc["files"][1]["records"][0]["balance_minor"] = 20000
        self.assertEqual(self.codes(),set())
    def test_unconfirmed_identity(self):
        self.doc["files"][0]["identity_confirmed"] = False
        self.assertEqual(self.codes(),{"identity_unconfirmed"})
    def test_different_subject_not_compared(self):
        self.doc["files"][1]["subject_id"]="subject_other"
        self.assertEqual(self.codes(),set())
        self.assertEqual(review(self.doc)["unpaired_confirmed_file_count"],2)
    def test_different_scope_not_compared(self):
        self.doc["files"][1]["identity_scope"]="other_scope"
        self.assertEqual(self.codes(),set())
    def test_different_dates_not_compared(self):
        self.doc["files"][1]["as_of"]="2025-02-01"
        self.assertEqual(self.codes(),set())
    def test_duplicate_no_comparison(self):
        records=self.doc["files"][0]["records"]
        records.append(deepcopy(records[0]))
        self.assertEqual(self.codes(),{"ambiguous_duplicate_account"})
    def test_missing_not_error(self):
        self.doc["files"][1]["records"].clear()
        self.assertEqual(self.codes(),{"account_not_present_in_all_files"})
    def test_units_mismatch(self):
        self.doc["files"][1]["records"][0]["minor_digits"]=3
        self.assertEqual(self.codes(),{"incompatible_money_units"})
    def test_currency_mismatch(self):
        self.doc["files"][1]["records"][0]["currency"]="USD"
        self.assertEqual(self.codes(),{"incompatible_money_units"})
    def test_missing_value(self):
        del self.doc["files"][1]["records"][0]["balance_minor"]
        self.assertEqual(self.codes(),{"missing_field"})
    def test_unknown_status(self):
        self.doc["files"][1]["records"][0]["status"]="unknown"
        self.assertEqual(self.codes(),{"missing_field","contradictory_values"})
    def test_date_order(self):
        self.doc["files"][1]["records"][0]["closed_on"]="2024-11-30"
        self.assertIn("date_order_conflict", self.codes())
    def test_future_date(self):
        self.doc["files"][1]["records"][0]["opened_on"]="2025-03-01"
        self.assertIn("date_after_snapshot", self.codes())
    def test_closed_no_date(self):
        self.doc["files"][1]["records"][0]["status"]="closed"
        self.assertIn("closed_without_date",self.codes())
    def test_boolean_rejected_as_money(self):
        self.doc["files"][1]["records"][0]["balance_minor"]=True
        with self.assertRaises(ValidationError): review(self.doc)
    def test_pii_extra_field_rejected(self):
        self.doc["files"][1]["records"][0]["unexpected_field"]="x"
        with self.assertRaises(ValidationError): review(self.doc)
    def test_noncanonical_date_rejected(self):
        self.doc["files"][1]["as_of"]="20250131"
        with self.assertRaises(ValidationError): review(self.doc)
    def test_duplicate_file_rejected(self):
        self.doc["files"][1]["file_id"]=self.doc["files"][0]["file_id"]
        with self.assertRaises(ValidationError): review(self.doc)
    def test_packet_round_trip_and_redaction(self):
        sel=self.selection()
        first=packet(self.doc,sel)
        self.assertEqual(first,packet(json.loads(json.dumps(self.doc)),json.loads(json.dumps(sel))))
        encoded=json.dumps(first)
        for hidden in ["20000","19000","account_demo","subject_demo","file_alpha","input_fingerprint"]:
            self.assertNotIn(hidden,encoded)
        self.assertEqual(first["items"][0]["evidence_metadata"][0]["evidence_id"],"evidence_demo")
    def test_stale_selection_rejected(self):
        sel=self.selection()
        self.doc["files"][1]["records"][0]["balance_minor"]=123
        with self.assertRaises(ValidationError): packet(self.doc,sel)
    def test_unknown_evidence_rejected(self):
        sel=self.selection()
        sel["selected"][0]["evidence_ids"]=["unknown"]
        with self.assertRaises(ValidationError): packet(self.doc,sel)
    def test_duplicate_json_keys_fail_cli(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"bad.json"; p.write_text('{"version":1,"version":1,"files":[]}')
            r=subprocess.run([sys.executable,"-m","credit_file_reviewkit","review",str(p)],capture_output=True)
            self.assertEqual(r.returncode,2)
            self.assertNotIn(str(p).encode(),r.stderr)
    def test_cli_success(self):
        r=subprocess.run([sys.executable,"-m","credit_file_reviewkit","review",str(EXAMPLE)],capture_output=True,check=True)
        self.assertEqual(json.loads(r.stdout),review(self.doc))

if __name__ == "__main__":
    unittest.main()
