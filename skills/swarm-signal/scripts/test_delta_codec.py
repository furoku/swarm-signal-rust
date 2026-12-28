import unittest
import json
from copy import deepcopy
from delta_codec import Encoder, Decoder


def frame(t='2026-12-26T12:00:00+00:00', v=0):
    return {'scope':'scope','sources':{'甲':{'status':'observed','observed_at':t,
        'current':{'x':v,'big': ['long string '*30]*5}},
        'B':{'status':'observed','observed_at':t,'current':{'flag':None}}}}


def wire(r):
    return json.loads(json.dumps(r,allow_nan=False,ensure_ascii=False))


def canon(x):
    return json.dumps(x,sort_keys=True,separators=(',',':'),ensure_ascii=False)


class TestDelta(unittest.TestCase):
    def test_lexical_and_type_exactness(self):
        enc,dec = Encoder(),Decoder()
        times=['2026-12-26T12:00:00+00:00','2026-12-26T12:00:00.000000+00:00',
               '2026-12-25T23:59:59.900000+00:00','2026-12-26T00:00:00.010000+00:00',
               '2026-12-26T00:00:00.020000+00:00','2026-12-26T00:00:00.030000+00:00',
               '2026-12-26T00:00:00Z','2026-12-26T02:00:00+02:00']
        for t,v in zip(times,[False,0,1,1.0,0.0,-0.0,None,{'x':[False,0]}]):
            f=frame(t,v)
            self.assertEqual(canon(dec.push(wire(enc.push(f)))),canon(f))

    def test_alias_order_and_detachment(self):
        enc,dec=Encoder(),Decoder()
        f=frame(); expected=deepcopy(f)
        r=enc.push(f); decoded=dec.push(r)
        f['sources']['甲']['current']['x']='wrong'
        r['d'][0]['current']['x']='wrong'
        decoded['sources']['甲']['current']['x']='wrong'
        n=deepcopy(expected)
        n['sources']=dict(reversed(list(n['sources'].items())))
        self.assertEqual(dec.push(enc.push(n)),expected)

    def test_invalid_stream_transaction(self):
        enc,dec=Encoder(),Decoder()
        with self.assertRaises(ValueError):dec.push({'t':[0,0]})
        f=frame(); self.assertEqual(dec.push(enc.push(f)),f)
        g=frame('2026-12-26T12:00:00.123456+00:00',1); r=enc.push(g)
        for malformed in [{'t':[False,0]}, {'t':[0]}, {'t':[0,0],'k':[]},
            {'t':r['t'],'s':'wrong','d':{'2':[0,{}]}},
            {'t':r['t'],'d':{'0':[3,{'status':'observed'}]}},
            {'t':r['t'],'d':{'0':[1,{},['missing']]}},
            {'t':r['t'],'d':{'0':[2,-1,[]]}},
            {'t':[10**100,0]}]:
            with self.assertRaises(ValueError):dec.push(malformed)
        self.assertEqual(dec.push(r),g)

    def test_exact_last_known_transition_and_restore(self):
        enc,dec=Encoder(),Decoder()
        f=frame(); r=enc.push(f); self.assertEqual(dec.push(r),f)
        g=deepcopy(f); old=f['sources']['甲']
        g['sources']['甲']={'status':'unavailable','observed_at':'2026-12-26T12:00:01+00:00',
                'current':None,'reason':'source unavailable',
                'last_known':{'observed_at':old['observed_at'],'data':old['current']}}
        r=enc.push(g); self.assertEqual(r['d']['0'][0],3)
        self.assertEqual(dec.push(r),g)
        h=deepcopy(g); h['sources']['甲']['last_known']['observed_at']='2026-12-25T12:00:00+00:00'
        self.assertEqual(dec.push(enc.push(h)),h)
        restored=frame('2026-12-26T12:00:02+00:00')
        r=enc.push(restored); self.assertEqual(r['d']['0'][0],4)
        self.assertEqual(dec.push(r),restored)

    def test_last_known_time_mismatch_no_reuse(self):
        enc,dec=Encoder(),Decoder()
        f=frame(); dec.push(enc.push(f))
        old=f['sources']['甲']
        g=deepcopy(f)
        g['sources']['甲']={'status':'unavailable','current':None,
                'observed_at':'2026-12-26T12:00:01+00:00',
                'last_known':{'observed_at':'2026-12-25T12:00:00+00:00','data':old['current']}}
        r=enc.push(g);self.assertNotEqual(r['d']['0'][0],3)
        self.assertEqual(dec.push(r),g)


if __name__=='__main__':
    unittest.main()
