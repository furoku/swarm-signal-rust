import unittest,random
from unittest.mock import patch
import evaluation_policy as p

class Tests(unittest.TestCase):
    def test_isolates_bypass_graph_matchers(self):
        edges=[(7,'a','m1','d1'),(6,'b','m2','d2'),(4,'c','m3','d3')]
        with patch.object(p,'_tree_match',side_effect=AssertionError('isolated edge builds tree')):
            self.assertEqual(p._maximum_credits(edges),edges)
    def test_parallel_collapse_before_isolation(self):
        edges=[(5,'a','m1','d1'),(5,'b','m1','d1'),(4,'c','m2','d2')]
        with patch.object(p,'_tree_match',side_effect=AssertionError('parallel isolate builds tree')):
            self.assertEqual(p._maximum_credits(edges),[edges[0],edges[2]])
    def test_mixed_components(self):
        # d1/m1 has a 10 vs 9+9 trap; isolated positive edge safely direct.
        edges=[(10,'a','m1','d1'),(9,'b','m1','d2'),(9,'c','m2','d1'),(3,'z','m3','d3')]
        original=p._tree_match
        with patch.object(p,'_tree_match',wraps=original) as call:
            self.assertEqual(p._maximum_credits(edges),[edges[1],edges[2],edges[3]])
            self.assertEqual(call.call_count,1);self.assertEqual(len(call.call_args.args[0]),4)
    def test_order(self):
        edges=[(7,str(i),'m'+str(i),'d'+str(i)) for i in range(100)]
        expected=p._maximum_credits(edges)
        random.Random(5).shuffle(edges)
        self.assertEqual(p._maximum_credits(edges),expected)

if __name__=='__main__':unittest.main()
