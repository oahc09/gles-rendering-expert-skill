import json,sys,unittest
from pathlib import Path
HERE=Path(__file__).resolve().parent;ROOT=HERE.parents[2];sys.path.insert(0,str(ROOT/'tools/coverage'))
from framebuffer_fetch import decide
# Archived input bytes are present at d73240bd34b48a3641fd8ed4799b287681295e70.
# CI runs current ANGLE probes separately. The historical Mesa failures stay intact.
ARCHIVED_SUITE_SHA256 = '5a2ba3d68d847de4c3c92f8b9e983a1df6a0004990f96b2901da8d40a96855fa'
ARCHIVED_PROBE_SHA256 = '97c73489576bfa84e2aabc2230d8eeaaa1044dca7743343d612e415575dc38c4'
ARCHIVED_POLICY_SHA256 = '5d634b3a682d5bfbc040f3db80ef476cfc584eca81b3d4b3d2b88d1c6e755f7b'
class Fetch(unittest.TestCase):
 def test_policy_requires_evidence(self):
  ex=['GL_EXT_shader_framebuffer_fetch','GL_EXT_shader_framebuffer_fetch_non_coherent']
  self.assertEqual(decide(ex),'PING_PONG');self.assertEqual(decide(ex,probe_pass=True),'FETCH_COHERENT')
  self.assertEqual(decide([],probe_pass=True),'PING_PONG')
  for entry,ordered in [(False,False),(True,False),(False,True)]:self.assertEqual(decide(ex,True,entry,ordered,True),'REJECT_MISSING_ORDERING')
  self.assertEqual(decide(ex,True,True,True,False),'PING_PONG');self.assertEqual(decide(ex,True,True,True,True),'FETCH_NONCOHERENT')
 def test_actual_archives_and_failure_retained(self):
  for name in ['mesa','angle']:
   r=json.loads((HERE/'evidence'/(name+'.json')).read_text())
   self.assertEqual(r['suite_sha256'],ARCHIVED_SUITE_SHA256)
   self.assertEqual(r['probe_sha256'],ARCHIVED_PROBE_SHA256)
   self.assertEqual(r['fallback_status'],'PASS')
   rows={x['mode']:x for x in r['rows']};self.assertEqual(set(rows),{'coherent','noncoherent','fallback'})
   self.assertEqual(r['status'],'FAIL' if name=='mesa' else 'HOST_PASS')
   for mode,row in rows.items():
    if name=='mesa' and mode!='fallback':self.assertEqual(row['process_exit_code'],-11);self.assertEqual(row['status'],'FAIL');continue
    self.assertEqual(row['process_exit_code'],0);e=row['evidence'];self.assertEqual(e['source_sha256'],r['probe_sha256']);self.assertEqual(e['policy_sha256'],ARCHIVED_POLICY_SHA256)
    actual=next(x for x in e['rows'] if x['mode']==mode);self.assertEqual(actual['status'],'PASS');self.assertEqual(len(actual['pixels']),64);self.assertLessEqual(max(abs(a-b) for a,b in zip(actual['pixels'],[128,191,64,255]*16)),1)
    self.assertTrue(next(x for x in e['rows'] if x['mode']=='missing_noncoherent_qualifier')['compile_rejected']);self.assertEqual(e['missing_barrier_policy'],'REJECT_MISSING_ORDERING')
