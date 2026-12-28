import copy, unittest
from warning_audit import audit

def observed(receipt=None, adopted=False, verified=False, *, now="t0"):
    offer=["warning","a:5","a","warning","fact","evidence","0"*64]
    rows={"offers":[offer],"receipts":[],"adoptions":[],"verdicts":[],
          "warnings":[{"fact":"warning","eligible_receipts":[["b",receipt]]}],"cursor":[1,1]}
    if receipt:rows["receipts"]=[[receipt,"b","warning"]]
    if adopted:rows["adoptions"]=[["b:7","b",receipt,"1"*64,"test","adopted"]]
    if verified:rows["verdicts"]=[["v:1","v","b:7",True,"independent proof"]]
    return {"status":"observed","observed_at":now,"current":rows}

class WarningLifecycleTest(unittest.TestCase):
    def test_source_scoped_distinct_and_historical_once(self):
        a=observed("b:6",True,True)
        pending=observed()
        missing={"status":"unavailable","observed_at":"t1","current":None,
                 "last_known":{"observed_at":"t0","data":a["current"]}}
        frames=[{"sources":{"A":pending,"B":a}},{"sources":{"A":a,"B":missing}},
                {"sources":{"A":a,"B":a}},{"sources":{"A":a,"B":a}}]
        before=copy.deepcopy(frames)
        r=audit(frames)
        self.assertEqual(r["verified_ever_observed"],[["A","warning","b","b:7","v:1"],["B","warning","b","b:7","v:1"]])
        self.assertEqual([x["frame"] for x in r["sources"]["B"]],[0,1,2])
        self.assertIsNone(r["sources"]["B"][1]["warnings"])
        self.assertEqual(r["sources"]["B"][1]["last_known"],{"observed_at":"t0","cursor":[1,1]})
        self.assertEqual(frames,before)
        self.assertEqual(audit(frames,source="A"),{"sources":{"A":r["sources"]["A"]},"verified_ever_observed":[r["verified_ever_observed"][0]]})
        with self.assertRaises(ValueError):audit(frames,source="missing")
    def test_producer_ineligible_and_receipt_false(self):
        s=observed()
        s["current"]["warnings"][0]["eligible_receipts"].append(["a",None])
        with self.assertRaises(ValueError):audit([{"sources":{"A":s}}])
        s=observed("b:6")
        s["current"]["receipts"]=[]
        with self.assertRaises(ValueError):audit([{"sources":{"A":s}}])
    def test_unverified_and_rejected_not_credited(self):
        s=observed("b:6",True)
        self.assertEqual(audit([{"sources":{"A":s}}])["verified_ever_observed"],[])
        s=observed("b:6",True,True)
        s["current"]["adoptions"][0][-1]="rejected"
        self.assertEqual(audit([{"sources":{"A":s}}])["verified_ever_observed"],[])
