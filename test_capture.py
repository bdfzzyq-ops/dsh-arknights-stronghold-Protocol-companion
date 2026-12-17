import unittest, runpy, io, zipfile
from unittest.mock import patch
from types import SimpleNamespace
api=runpy.run_path('companion.pyw')
class Tests(unittest.TestCase):
    def test_port(self):
        with self.assertRaises(ValueError): api['capture']('adb','0')
    @patch('subprocess.run')
    def test_capture(self,run):
        png=b'\x89PNG\r\n\x1a\nabc'
        run.side_effect=[SimpleNamespace(stdout=x) for x in [b'',b'device',b'mCurrentFocus=Window{0 com.hypergryph.arknights/.Main}',png]]
        self.assertEqual(api['capture']('adb','16384'),png)
        self.assertEqual(run.call_args.args[0],['adb','-s','127.0.0.1:16384','exec-out','screencap','-p'])
        buf=io.BytesIO()
        api['export'](buf,[('好友邀请',png)])
        self.assertEqual(zipfile.ZipFile(buf).read('01-好友邀请.png'),png)
    @patch('subprocess.run')
    def test_wrong_app(self,run):
        run.side_effect=[SimpleNamespace(stdout=x) for x in [b'',b'device',b'mCurrentFocus=Window{0 com.other/.Main}']]
        with self.assertRaises(ValueError): api['capture']('adb','16384')
        self.assertEqual(run.call_count,3)
