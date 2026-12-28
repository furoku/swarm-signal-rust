"""Portable v16 regression: pinned v15 canonical reports, synthetic logical inputs."""
import copy,hashlib,json,random,unittest
from usage_receipts import aggregate,load_json,wire
from test_usage_receipts import expected,receipt,demo

# Raw fixture and exact v15 report hashes, independently read before candidate selection.
FIXED={
 (4,'dense'):('82b54911e71453c0de5ed99cc1f03a2d47ff5114ee00944ceaf6717b29fe4769','fc61877ab7470d7d169a5a881e899254f1dfaa30ddb36a03eca293c7a0f4cd6a'),
 (4,'diverse'):('d8e553957d5823f6596ce795820349b779b612aed9f8aa15c95d92640e1f4183','c283a9622c4bab0e608d8455095821c82d8b6ef921b50f284c013b3785845e61'),
 (20,'dense'):('7d676a8a7b0927ea3338f52894690dd6297344b0465d9aa19ce4e65edeb1053d','84df67af629bc08301fc33635ac59588fe6a700c02c8ee2b4dd4d6f96578d9ba'),
 (20,'diverse'):('08acc65ae11514b84f27991125b252e7c355974b62fec796bd786e2e1d7f93e8','7396a7a74ce3528911d9fc71c6e0f0566e19d0ea0f691b7e2591bcb71ee89cfb'),
 (100,'dense'):('000f140d0562cf0cfe658e0dc655c5e75d6b72f65790b3af29e3876e1459b4ad','f62a6aa1cc338c24b1bde8ed698d87dcf3f58a6bd5ecbb7fb5e6769b8267dac3'),
 (100,'diverse'):('61e7334482629cf86778e76739ad47b04a66c9f610be723995a7ea918436868c','9a318a7255e88607ed064e8bf4cd2272cc3c227c7d5ad1ea432780ac3e5d71e3'),
 (1000,'dense'):('dd098c782cc6aca2e0f2dc3410d6ef2e3efeb4e8eaa7ced8e0862461e02c1996','66a6cf996113acaf669f668c72cf19ee21d29cd8511d1d778352c33658bcdc05'),
 (1000,'diverse'):('901e845b1eab9307cf7bdf20f8ebddfaea630df6c89b0f2a3db3b871e149753d','5425fa0618d998d2f64263a5d816928b54e2cb9f5b9edd53a2038aa8e89022bb')}
def fixture(size,layout):
 p=demo();p['expected']=[];p['observations']=[]
 for i in range(size):
  n=i+1
  a=expected(n,['exploration','verification','coordination'][i%3]);a['lane']=f'L{i+1}'
  if layout=='diverse':a.update(scope=f's{i%11}',model=f'm{i%3}',provider=f'p{i%2}')
  a['request_id']=f'q{n}';p['expected'].append(a)
  if i%11==0:continue
  if i%13==0:
   p['observations'].append({'attempt_id':f'a{n}','plan_sha256':p['plan_sha256'],'run_sha256':p['run_sha256'],'state':'pending'});continue
  r=receipt(n,inp=None if i%7==0 else 100,cached=45,out=20,total=None if i%7==0 else 120,cost=None if i%5==0 else 5,currency='USD' if i%2 else 'JPY')
  r['request_id']=f'q{n}';p['observations'].append(r)
 return p
def hash_bytes(raw): return hashlib.sha256(raw).hexdigest()
class TestV16UsageFast(unittest.TestCase):
 def test_fixed_v15_bytes(self):
  for (size,layout),(input_sha,output_sha) in FIXED.items():
   with self.subTest(size=size,layout=layout):
    p=fixture(size,layout);raw=json.dumps(p,sort_keys=True,separators=(',',':')).encode()
    self.assertEqual(hash_bytes(raw),input_sha)
    before=copy.deepcopy(p);self.assertEqual(hash_bytes(wire(aggregate(load_json(raw)))),output_sha)
    self.assertEqual(aggregate(p),aggregate(before));self.assertEqual(p,before)
 def test_permutation_duplicate_idempotence(self):
  p=fixture(100,'diverse');a=aggregate(p);q=copy.deepcopy(p)
  rng=random.Random(23);rng.shuffle(q['expected']);rng.shuffle(q['observations'])
  q['observations'].append(copy.deepcopy(q['observations'][0]));self.assertEqual(aggregate(q),a)
 def test_overflow_across_phases_and_groups(self):
  p=fixture(4,'diverse')
  for r in p['observations'][:2]:
   r['tokens']['input_total']['value']=2**63-1;r['tokens']['output_total']['value']=0;r['tokens']['total_tokens']['value']=2**63-1
  with self.assertRaisesRegex(ValueError,'sum overflow'):
   aggregate(p)
if __name__=='__main__':unittest.main()
