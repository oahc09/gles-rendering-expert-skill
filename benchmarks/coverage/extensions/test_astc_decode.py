import importlib.util,json,unittest
from pathlib import Path
P=Path(__file__).with_name('astc_decode.py');s=importlib.util.spec_from_file_location('astc_decode_test',P);m=importlib.util.module_from_spec(s);s.loader.exec_module(m)
# Archived input bytes are present at d73240bd34b48a3641fd8ed4799b287681295e70.
# CI executes astc_decode.py separately against the current source.
ARCHIVED_INPUTS = {
 'source_sha256': 'c291e0f459a3fb8ca63c7db09b69f24936f54d4b602ff5425773df7f827e1159',
 'mechanism_sha256': 'a49b215b3ecde1b20d38a9fbf5b5b658a7f414ea85678c85998308dc6bee3c88',
}
class Decode(unittest.TestCase):
 def test_dual_archived_readback(self):
  for driver in ('mesa','angle'):
   r=json.loads((P.parent/'evidence'/('astc-decode-'+driver+'.json')).read_text())
   self.assertEqual(r['status'],'HOST_PASS');self.assertTrue(m.verdict(r['result']));self.assertTrue(r['wrong_color_rejected'])
   self.assertEqual({key:r[key] for key in ARCHIVED_INPUTS}, ARCHIVED_INPUTS)
 def test_each_failure_is_rejected(self):
  r={'pixels':[255,0,0,255]*16,'gl_error':0,'compile':True,'link':True,'quality':'PASS'}
  self.assertTrue(m.verdict(r))
  for key,value in [('pixels',[]),('pixels',[0,255,0,255]*16),('pixels',[255,0,0,254]*16),('gl_error',1280),('compile',False),('link',False),('quality','FAIL')]:
   self.assertFalse(m.verdict(dict(r,**{key:value})))
