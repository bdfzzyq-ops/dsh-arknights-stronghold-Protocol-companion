import base64, json, unittest
from unittest.mock import patch
import bridge_client as b

def remote(job):
    return json.dumps(dict(content=base64.b64encode(json.dumps(job).encode()).decode(),sha='abc'))

class Bridge(unittest.TestCase):
    def test_ignore(self):
        for job in [{'id':1,'task':'shell'}, {'id':1,'task':'check_mumu','args':'x'}, {'result':{}}]:
            with patch.object(b,'github',return_value=remote(job)) as gh, patch.object(b,'capture') as cap:
                b.poll('adb','1234')
                cap.assert_not_called()
                self.assertEqual(gh.call_count,1)

    def test_report(self):
        png = bytes(12)+b'IHDR'+b.struct.pack('>II',1920,1080)+b'PRIVATE-IEND\xaeB`\x82'
        with patch.object(b,'github',return_value=remote({'id':1,'task':'check_mumu'})) as gh, patch.object(b,'capture',return_value=png):
            self.assertEqual(b.poll('adb','1234'),'submitted')
            result = json.loads(base64.b64decode(gh.call_args.args[-1][8:]))
            self.assertEqual(result['result'],dict(status='ok',width=1920,height=1080))
            self.assertIn('sha=abc',gh.call_args.args)
