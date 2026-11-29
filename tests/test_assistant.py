import io
import json
from pathlib import Path
import unittest
from unittest.mock import patch
from app.assistant import Assistant,validate_plan
import test_commercial as commercial


class AssistantTests(unittest.TestCase):
    def setUp(self):commercial.CommercialTests.setUp(self)
    def test_llm_tool_plan_computes_real_results(self):
        env=Path(self.temp.name)/'.env';env.write_text('OPENROUTER_API_KEY=fake-test-key\nLLM_MODEL=test-model\n')
        assistant=Assistant(self.a,None,env)
        plan={'analyses':[{'action':'service','filters':{},'dimension':'region','limit':5}],'clarification':''}
        def opener(req,timeout):
            payload=json.loads(req.data)
            self.assertEqual(payload['tools'][0]['function']['name'],'plan_operations')
            self.assertNotIn('contact_phone',req.data.decode())
            return io.BytesIO(json.dumps({'choices':[{'message':{'tool_calls':[{'function':{'name':'plan_operations','arguments':json.dumps(plan)}}]}}]}).encode())
        result=assistant.ask('How are we doing with customer fulfillment?',self.f,opener=opener)
        self.assertTrue(result['llm_called']);self.assertTrue(result['supported'])
        self.assertAlmostEqual(result['analyses'][0]['rows'][0]['case_fill'],2.25/4.25)

    def test_unsafe_or_unbounded_plans_are_rejected(self):
        for bad in [{'action':'sql','filters':{}},{'action':'service','filters':{},'limit':100000},
            {'action':'service','filters':{},'sql':'DROP TABLE orders'},
            {'action':'service','filters':{'region':999}},
            {'action':'late_routes','filters':{},'late_minutes':float('nan')}]:
            with self.assertRaises(ValueError):validate_plan({'analyses':[bad],'clarification':''},self.a,self.f)

    def test_no_key_is_not_a_fake_llm_call(self):
        assistant=Assistant(self.a,None,Path(self.temp.name)/'missing.env')
        with patch.dict('os.environ',{},clear=True):
            with self.assertRaisesRegex(ValueError,'OPENROUTER_API_KEY'):
                assistant.ask('Show fill rate',self.f)

    def test_dynamic_lateness_threshold(self):
        from app.assistant import execute
        d=execute({'action':'late_routes','filters':self.f,'late_minutes':30,'late_share':.1},self.a,None)
        self.assertEqual(d['rows'][0]['late_deliveries'],1)
        self.assertEqual(d['rows'][0]['late_rate'],1/3)
