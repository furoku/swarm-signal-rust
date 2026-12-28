import copy
import io
import json
import unittest
from delta_codec import Encoder, Decoder
from delta_stream import transform

class DeltaStreamTest(unittest.TestCase):
    def test_exact_missing_restore(self):
        data = {"cursor":[1,2],"warnings":[{"fact":"日本語","eligible_receipts":[["w",None]]}]}
        f = {"scope":"local", "sources":{"世代-a":{"status":"observed","observed_at":"2026-12-26T12:00:00.120000+00:00","current":data}}}
        missing=copy.deepcopy(f)
        missing["sources"]["世代-a"]={"status":"unavailable","observed_at":"2026-12-26T12:00:01.120000+00:00","current":None,"reason":"source absent","last_known":{"observed_at":f["sources"]["世代-a"]["observed_at"],"data":data}}
        restored=copy.deepcopy(f)
        restored["sources"]["世代-a"]["observed_at"]="2026-12-26T12:00:03.000000+00:00"
        restored["sources"]["世代-a"]["current"]["cursor"]=[2,3]
        frames=[f,missing,restored]
        source=io.StringIO("".join(json.dumps(x)+"\n" for x in frames))
        compact=io.StringIO()
        self.assertEqual(transform(source,compact,Encoder()),3)
        full=io.StringIO()
        self.assertEqual(transform(io.StringIO(compact.getvalue()),full,Decoder()),3)
        self.assertEqual([json.loads(s) for s in full.getvalue().splitlines()],frames)
    def test_malformed_does_not_emit_invented_frame(self):
        destination=io.StringIO()
        with self.assertRaises(ValueError):
            transform(io.StringIO('{"not":"a stream"}\n'),destination,Decoder())
        self.assertEqual(destination.getvalue(),"")
