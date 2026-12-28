import unittest
from unittest.mock import patch
from hashlib import sha256
from time import perf_counter
from statistics import median
import transport_gate as t
from auth_gate import _canonical

ACTOR='a';CH='f'*64
def server(module=t):
    s=module.Server.__new__(module.Server);s.keys={ACTOR:b'X'*32};s.mh=sha256(b'manifest').hexdigest();return s
def pages(n=100):
    return [{'event':{'id':str(i),'text':'日本語"\\\n'*(1+i%10)},'mac':'a'*64,'sequence':i+1,'previous':'b'*64} for i in range(n)]
def reference(s,events,cursor,limit,maxbytes):
    page=[]
    for env in events[cursor:cursor+limit]:
        trial={'status':'OK','events':page+[env],'cursor':cursor+len(page)+1}
        if len(_canonical(s._signed(ACTOR,CH,trial)))+1>maxbytes:
            if not page:return {'status':'REJECTED'}
            break
        page.append(env)
    return {'status':'OK','events':page,'cursor':cursor+len(page)}

class Tests(unittest.TestCase):
    def test_full_page_only_one_probe(self):
        s=server();e=pages()
        with patch.object(s,'_signed',wraps=s._signed) as sign:
            self.assertEqual(s._select_page(ACTOR,CH,e,0,100),{'status':'OK','events':e,'cursor':100})
            self.assertLessEqual(sign.call_count,1)
    def test_bounds_exact(self):
        s=server();e=pages()
        for cursor,n in [(0,1),(0,2),(7,3),(8,1),(98,1),(99,1),(0,50),(0,100)]:
            response={'status':'OK','events':e[cursor:cursor+n],'cursor':cursor+n}
            bound=len(_canonical(s._signed(ACTOR,CH,response)))+1
            for maxbytes in [bound-1,bound,bound+1]:
                with patch.object(t,'_MAX',maxbytes):
                    self.assertEqual(s._select_page(ACTOR,CH,e,cursor,100),reference(s,e,cursor,100,maxbytes))
    def test_all_sizes(self):
        s=server();e=pages()
        for n in range(1,101):
            self.assertEqual(s._select_page(ACTOR,CH,e,0,n),reference(s,e,0,n,t._MAX))
    def test_canonical_probe_bound(self):
        s=server();e=pages()
        original=s._signed
        def signed(a,c,r):
            if len(r['events'])>3:raise ValueError('bounded encoding limit')
            return original(a,c,r)
        with patch.object(s,'_signed',side_effect=signed):
            r=s._select_page(ACTOR,CH,e,0,100)
        self.assertEqual(r,{'status':'OK','events':e[:3],'cursor':3})
    def test_empty(self):
        self.assertEqual(server()._select_page(ACTOR,CH,pages(),100,100),dict(status='OK',events=[],cursor=100))
if __name__=='__main__':unittest.main()
