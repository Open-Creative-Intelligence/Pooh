import json,tempfile,unittest
from pathlib import Path
from spatial_harness.core import Workspace
from spatial_harness.agent.combined_feedback import seal_pair,combine,digest
from spatial_harness.agent.edit_context import scene_digest
class FeedbackTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.ws=Workspace(Path(self.tmp.name)/'ws')
  self.ws.path('work/feedback-pairs').mkdir();self.ws.path('evidence/reconstruction').mkdir();self.ws.path('evidence/reconstruction/manifest.json').write_text('{}')
  self.rows=[];access={}
  for i in [0,1]:
   a=f'evidence/a{i}.png';b=f'work/b{i}.png';self.ws.path(a).write_bytes(b'original');self.ws.path(b).write_bytes(b'candidate')
   row=seal_pair(self.ws,{'ok':True,'frame_index':i,'time_seconds':i,'reference':a,'render':b,'manifest_sha256':digest(self.ws.path('evidence/reconstruction/manifest.json'))});self.rows.append(row)
   access[a]=row['reference_sha256'];access[b]=row['render_sha256']
  self.ws.path('logs/feedback-image-access.json').write_text(json.dumps(access))
  self.o={'object_name':'person','track_id':'p','pair_ids':[r['pair_id'] for r in self.rows],'reference_bbox':[0,0,1,1],'observation':'Hand detached','interpretation':'Pose error','proposed_edit':'Inspect then adjust hand only','counterevidence':'','confidence':.9,'severity':3,'camera_assessment':'consistent'}
 def test_proposal_preserves_original_and_unknown(self):
  r=combine(self.ws,[self.o]);i=r['issues'][0]
  self.assertEqual(i['decision'],'bounded_edit_proposal');self.assertEqual(i['raw_visual_observation'],self.o);self.assertFalse(i['auto_execute']);self.assertTrue(i['missing_point_evidence_is_not_a_pass']);self.assertAlmostEqual(i['priority_score'],.9)
 def test_uncertainty_blocks_direct_proposal(self):
  for update in [{'confidence':.3},{'camera_assessment':'suspected_mismatch'},{'counterevidence':'Other frame disagrees'},{'pair_ids':[self.rows[0]['pair_id']]}]:
   self.assertEqual(combine(self.ws,[{**self.o,**update}])['issues'][0]['decision'],'inspect_before_edit')
 def test_changed_scene_or_unseen_image_refused(self):
  self.ws.path('logs/feedback-image-access.json').write_text('{}')
  with self.assertRaisesRegex(ValueError,'Inspect both'):combine(self.ws,[self.o])
  self.ws.path('work/scene.glb').write_bytes(b'changed')
  with self.assertRaisesRegex(ValueError,'Stale'):combine(self.ws,[self.o])
 def test_cloud_same_track_and_time_only(self):
  report={'scene_digest':scene_digest(self.ws),'objects':[{'track_id':'p','frames':[{'frame_index':0,'observed_surface_coverage':.5},{'frame_index':99,'observed_surface_coverage':0}]}]}
  self.ws.path('work/track-constraint-check.json').write_text(json.dumps(report))
  r=combine(self.ws,[{**self.o,'point_reliability':'reliable','point_reliability_reason':'Same-frame identity and local visible surface checked'}]);self.assertAlmostEqual(r['issues'][0]['priority_score'],.9)

 def test_missing_cloud_does_not_block_image_supported_completion(self):
  o={**self.o,'region_status':'reconstruction_failed','visual_support':'visible_surface','proposed_action':'complete'}
  i=combine(self.ws,[o])['issues'][0]
  self.assertEqual(i['decision'],'bounded_edit_proposal')
  self.assertFalse(i['point_priority_applied'])
  self.assertAlmostEqual(i['priority_score'],.9)

 def test_unseen_completion_is_provisional_not_forbidden(self):
  o={**self.o,'region_status':'occluded','visual_support':'not_visible','proposed_action':'complete','completion_basis':'Continue the visible wall behind the actor; keep inferred panel separate'}
  i=combine(self.ws,[o])['issues'][0]
  self.assertEqual(i['decision'],'provisional_completion_proposal')
  self.assertFalse(i['auto_execute'])
  self.assertTrue(i['region_evidence']['provisional_completion'])
  self.assertEqual(combine(self.ws,[{**o,'completion_basis':''}])['issues'][0]['decision'],'inspect_before_edit')

 def test_cloud_absence_cannot_justify_holes_or_removal(self):
  for action in ['remove','create_opening']:
   i=combine(self.ws,[{**self.o,'region_status':'unobserved','visual_support':'not_visible','proposed_action':action}])['issues'][0]
   self.assertIn('opening_or_removal_needs_positive_image_evidence',i['reasons'])
   self.assertEqual(i['decision'],'inspect_before_edit')
  i=combine(self.ws,[{**self.o,'visual_support':'visible_absence','proposed_action':'remove'}])['issues'][0]
  self.assertEqual(i['decision'],'bounded_edit_proposal')

 def test_observed_opening_is_not_filled_even_with_rationale(self):
  for update in [{'visual_support':'visible_opening'},{'region_status':'confirmed_opening'},{'visual_support':'visible_absence'}]:
   i=combine(self.ws,[{**self.o,'proposed_action':'complete','completion_basis':'Prefer closed room',**update}])['issues'][0]
   self.assertEqual(i['decision'],'inspect_before_edit')

 def test_uncertain_cloud_retains_measurements_without_point_priority(self):
  report={'scene_digest':scene_digest(self.ws),'objects':[{'track_id':'p','frames':[{'frame_index':0,'observed_surface_coverage':0}]}]}
  self.ws.path('work/track-constraint-check.json').write_text(json.dumps(report))
  for level in ['unknown','partial','unreliable']:
   i=combine(self.ws,[{**self.o,'point_reliability':level,'point_reliability_reason':'Sparse or ambiguous observations'}])['issues'][0]
   self.assertEqual(len(i['point_measurements']),1)
   self.assertFalse(i['point_priority_applied'])
   self.assertAlmostEqual(i['priority_score'],.9)
  i=combine(self.ws,[{**self.o,'point_reliability':'reliable'}])['issues'][0]
  self.assertFalse(i['point_priority_applied'])

 def test_invalid_coverage_cannot_pollute_priority(self):
  for coverage in [-1,2,float('nan'),True]:
   report={'scene_digest':scene_digest(self.ws),'objects':[{'track_id':'p','frames':[{'frame_index':0,'observed_surface_coverage':coverage}]}]}
   self.ws.path('work/track-constraint-check.json').write_text(json.dumps(report))
   i=combine(self.ws,[{**self.o,'point_reliability':'reliable','point_reliability_reason':'Claimed checked'}])['issues'][0]
   self.assertFalse(i['point_priority_applied'])
   self.assertAlmostEqual(i['priority_score'],.9)

 def test_reliable_points_cannot_override_visual_priority(self):
  report={'scene_digest':scene_digest(self.ws),'objects':[{'track_id':'p','frames':[{'frame_index':0,'observed_surface_coverage':0}]}]}
  self.ws.path('work/track-constraint-check.json').write_text(json.dumps(report))
  image={**self.o,'object_name':'image-priority','track_id':'none'}
  points={**self.o,'object_name':'point-error','confidence':.8,'point_reliability':'reliable','point_reliability_reason':'Same frame verified locally'}
  result=combine(self.ws,[points,image])
  self.assertEqual(result['issues'][0]['raw_visual_observation']['object_name'],'image-priority')
  self.assertEqual(result['issues'][1]['point_deviation'],1)
  self.assertNotIn('weights',result)
  result=combine(self.ws,[image,{**points,'confidence':.9}])
  self.assertEqual(result['issues'][0]['raw_visual_observation']['object_name'],'point-error')
