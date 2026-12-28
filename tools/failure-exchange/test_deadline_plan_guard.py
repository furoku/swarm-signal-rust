import unittest
from deadline_plan_guard import validate_schedule
class Guard(unittest.TestCase):
 def setUp(self):
  self.k={'a':{'arrival':0},'b':{'arrival':0},'c':{'arrival':5}}
 def validate(self,p,h=None,cap=1):return validate_schedule(self.k,p,capacity=cap,horizon=h)
 def test_valid(self):self.assertEqual(self.validate([('a',0),('b',1),('c',5)]),[('a',0),('b',1),('c',5)])
 def test_valid_horizon(self):self.assertEqual(self.validate([('b',0),('a',1)],2),[('b',0),('a',1)])
 def test_no_idle(self):
  with self.assertRaises(ValueError):self.validate([('a',1),('b',2),('c',5)])
 def test_missing(self):
  with self.assertRaises(ValueError):self.validate([('a',0)],2)
 def test_bad_id(self):
  with self.assertRaises(ValueError):self.validate([('x',0),('b',1),('c',5)])
 def test_duplicate(self):
  with self.assertRaises(ValueError):self.validate([('a',0),('a',1),('c',5)])
 def test_horizon(self):
  with self.assertRaises(ValueError):self.validate([('a',0),('b',1),('c',5)],4)
 def test_early(self):
  with self.assertRaises(ValueError):self.validate([('c',0),('a',1),('b',2)])
 def test_order(self):
  with self.assertRaises(ValueError):self.validate([('b',0),('a',0),('c',5)],cap=2)
 def test_capacity(self):
  with self.assertRaises(ValueError):self.validate([('a',0),('b',0),('c',5)])
if __name__=='__main__':unittest.main()
