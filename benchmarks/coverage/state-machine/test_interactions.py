import json,unittest
from pathlib import Path
# Archived input bytes are present at d73240bd34b48a3641fd8ed4799b287681295e70.
# CI executes run.py separately against the current source.
ARCHIVED_INPUTS = {
 'examples/closure/gles-runtime/state_interactions.cpp': '6376bc7414af4c9b50a026b6ec5c4342b7a7ddb7e57e95ce6f2496be3ef96fc9',
 'examples/validation/egl_smoke.cpp': '03ffdc74c8eac6179e2867b624c70cf54437e4f4e0464cb4efd1834d00169fb1',
 'references/examples/pbo_streaming_upload.cpp': 'a3b8b9d95554d38b7df34b3117f7c696c44193a88a2437c6b91fc03a8204daed',
}
class Interactions(unittest.TestCase):
 def setUp(self):self.e=json.loads((Path(__file__).parent/'evidence.json').read_text())
 def test_forty_plus_distinct_cases(self):self.assertEqual(len({r['case'] for r in self.e['rows']}),48)
 def test_positive_and_negative(self):self.assertEqual(sum(r['expected']==0 for r in self.e['rows']),24);self.assertEqual(sum(r['expected']!=0 for r in self.e['rows']),24)
 def test_expected_errors_observed(self):self.assertTrue(all(r['expected']==r['observed'] for r in self.e['rows']))
 def test_bound_sources(self):
  self.assertEqual(self.e['source_sha256'], ARCHIVED_INPUTS)
 def test_not_physical(self):self.assertEqual(self.e['execution_class'],'SOFTWARE_GLES');self.assertIsNone(self.e['device'])
if __name__=='__main__':unittest.main()
