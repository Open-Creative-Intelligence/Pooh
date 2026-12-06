import tempfile
import unittest
from spatial_harness.core import Workspace
from spatial_harness.agent import edit_context as edit
from spatial_harness.models.runtime_usage import normalize, aggregate
from spatial_harness.models.runtime_cost import estimate

class EditContextTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.ws = Workspace(self.tmp.name)
        self.objects = [{'id':'a','name':'Chair','location':[0,0,0]}, {'id':'b','name':'Wall','location':[2,0,0]}]
        self.record = {'layer':'model','mark':{'objects':[{'id':'node:1','name':'Chair'}]},
                       'references':[{'id':str(i),'path':f'evidence/references/{i}.png'} for i in range(26)]}
        edit.write(self.ws,'work/scene-index.json',{'objects':self.objects})
        edit.write(self.ws,'evidence/feedback.json',self.record)
        edit.prepare_context(self.ws,self.record,'v1')

    def test_bounded_context_and_latest_state(self):
        c=edit.read(self.ws,'work/edit-context.json')
        self.assertEqual(c['editable_objects'],['Chair']); self.assertEqual(len(c['references']),3)
        self.assertEqual(len(edit.read(self.ws,'evidence/reference-catalog.json')),26)
        self.objects[0]['location']=[1,0,0]
        edit.write(self.ws,'work/scene-index.json',{'objects':self.objects})
        self.assertEqual(edit.inspect_context(self.ws)['objects'][0]['location'],[1,0,0])
        self.assertEqual(edit.validate_scope(self.ws)['status'],'passed')
        edit.checkpoint_state(self.ws,'v1')
        edit.prepare_context(self.ws,self.record,'v2')
        self.assertEqual(edit.inspect_context(self.ws)['changes_since_task_start']['modified'],[])

    def test_dragged_reference_scopes_target_and_protects_support_for_add(self):
        self.record['mark']={'objects':[],'reference_regions':[{'reference_id':'20','bbox':[0,0,.5,.5],
             'source_video':{'time_seconds':2.5},'placement':{'intent':'refine','scene_time_seconds':1.5,'object':{'id':'a','name':'Chair'}}}]}
        c=edit.prepare_context(self.ws,self.record,'v1')
        self.assertEqual(c['editable_objects'],['Chair']);self.assertEqual(c['references'][0]['id'],'20')
        self.assertEqual(c['user_reference_regions'][0]['source_video']['time_seconds'],2.5)
        self.record['mark']['reference_regions'][0]['placement']['intent']='add'
        c=edit.prepare_context(self.ws,self.record,'v1')
        self.assertEqual(c['scope'],'selected');self.assertEqual(c['editable_objects'],[])
        self.objects[1]['location']=[1,2,3];edit.write(self.ws,'work/scene-index.json',{'objects':self.objects})
        self.assertIn('Wall',edit.validate_scope(self.ws)['protected_changes'])

    def test_outside_edit_cannot_be_retroactively_permitted(self):
        self.objects[1]['location']=[9,0,0]
        edit.write(self.ws,'work/scene-index.json',{'objects':self.objects})
        self.assertEqual(edit.validate_scope(self.ws)['protected_changes'],['Wall'])
        with self.assertRaises(ValueError): edit.expand_scope(self.ws,['Wall'],'dependency')

    def test_expansion_is_recorded_before_edit(self):
        edit.expand_scope(self.ws,['Wall'],'chair mounting depends on wall')
        self.objects[1]['location']=[3,0,0]
        edit.write(self.ws,'work/scene-index.json',{'objects':self.objects})
        self.assertEqual(edit.validate_scope(self.ws)['status'],'passed')
        self.assertEqual(len(edit.read(self.ws,'work/edit-context.json')['scope_expansions']),1)

    def test_manual_crop_prioritized_and_selection_bounded(self):
        self.record['mark']['reference_region']={'reference_id':'20','bbox':[0,.1,.5,.8]}
        edit.write(self.ws,'evidence/feedback.json',self.record)
        edit.prepare_context(self.ws,self.record,'v1')
        self.assertEqual(edit.read(self.ws,'work/edit-context.json')['references'][0]['id'],'20')
        r=edit.select_references(self.ws,['20'],'inspect chair')
        self.assertEqual(r['references'][0]['crop_status'],'user_marked')
        with self.assertRaises(ValueError): edit.select_references(self.ws,['0','1','2','3'],'too many')

    def test_unknown_index_is_not_a_pass(self):
        self.ws.path('work/scene-index.json').unlink()
        self.assertEqual(edit.validate_scope(self.ws)['status'],'unknown')

    def test_cache_usage_unknown_is_not_zero_or_free(self):
        row=normalize({'input':10,'output':2,'reasoning':3,'cache':{'read':20,'write':4}})
        self.assertEqual(row['input_tokens'],34);self.assertEqual(row['output_tokens'],5)
        total=aggregate([row,normalize({'input':1,'output':1})])
        self.assertIsNone(total['cached_input_tokens']);self.assertIsNone(total['input_tokens'])
        self.assertIsNone(estimate('gpt-6-astra',total)['estimated_cost_usd'])
        self.assertEqual(total['normal_input_tokens'],11)

    def test_user_regions_prioritized_and_multiple_crops_retained(self):
        self.record['mark']['reference_regions']=[{'reference_id':'24','bbox':[0,0,.5,.5],'note':'legs'},
                                                 {'reference_id':'24','bbox':[.5,.5,1,1],'note':'back'}]
        edit.write(self.ws,'evidence/feedback.json',self.record)
        context=edit.prepare_context(self.ws,self.record,'v1')
        self.assertEqual(context['references'][0]['id'],'24')
        selected=edit.select_references(self.ws,['24'],'inspect requested details')['references'][0]
        self.assertEqual(len(selected['user_regions']),2)
        self.assertEqual(selected['crop_status'],'user_marked')
