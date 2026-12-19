"""Regression tests for offline inventory only. No probes or real addresses needed."""
import json
import os
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock
from urllib.request import urlopen
from utils.device_identity import identify, enrich, store_label, load_profiles, scan_profiles
from device_dashboard import latest, page, serve

MAC = '00:11:22:33:44:55'


class IdentityTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        env = mock.patch.dict(os.environ, {'XDG_CONFIG_HOME': str(self.root)})
        env.start()
        self.addCleanup(env.stop)
        scan_profiles.cache_clear()
        self.addCleanup(scan_profiles.cache_clear)

    def test_vendor_is_separate(self):
        d = identify({'mac': MAC, 'vendor': 'Adapter Co'})
        self.assertEqual(d['adapter_vendor'], 'Adapter Co')
        self.assertEqual(d['model'], 'Unknown')
        self.assertEqual(d['manufacturer'], 'Unknown')

    def test_private_mac(self):
        d = identify({'mac':'02:11:22:33:44:55','vendor':'Adapter Co'})
        self.assertEqual(d['mac_type'], 'local/private')
        self.assertEqual(d['adapter_vendor'], 'Unknown')

    def test_hint(self):
        for name, maker in [('Galaxy-A54.local','Samsung'),('iPhone-15-Pro','Apple'),('Pixel-8a','Google'),('Infinix-Note-11','Infinix'),('Redmi-Note-12','Xiaomi'),('Tecno-Spark-20','TECNO'),('SM-A546E','Samsung')]:
            with self.subTest(name=name):
                d = identify({'hostname':name})
                self.assertEqual(d['model_source'], 'hostname hint')
                self.assertEqual(d['manufacturer'], maker)

    def test_generic_hostname(self):
        for name in ('android-abcdef', 'phone', 'Galaxy', 'iPhone', 'my-old-iphone-15', None):
            self.assertEqual(identify({'hostname':name})['model'], 'Unknown')

    def test_model_and_source(self):
        h = {'model':'Router 22', 'manufacturer':'Example', 'mac':MAC, 'vendor':'Network Inc'}
        d = enrich(h)
        self.assertEqual(d['model_source'],'report')
        self.assertEqual(h['identity']['model'],'Router 22')
        self.assertEqual(h['vendor'],'Network Inc')

    def test_owner_label(self):
        path = store_label(MAC, 'Office phone', 'Example', 'M7')
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        for ip in ('192.168.1.12', '192.168.1.18'):
            d = identify({'ip':ip,'mac':MAC.replace(':','-'),'hostname':'Pixel-8a'})
            self.assertEqual((d['name'],d['model'],d['manufacturer']),('Office phone','M7','Example'))
        self.assertEqual(identify({'ip':'192.168.1.12'})['model'],'Unknown')
        store_label(MAC, remove=True)
        self.assertEqual(load_profiles(),{})

    def test_conflict(self):
        store_label(MAC, manufacturer='Samsung')
        self.assertEqual(identify({'mac':MAC, 'hostname':'Pixel-8a'})['model'],'Unknown')

    def test_bad_mac(self):
        for v in ('', 'FF:FF:FF:FF:FF:FF','00:00:00:00:00:00','invalid'):
            with self.assertRaises(ValueError):
                store_label(v, model='Example')

    def test_old_and_partial_reports(self):
        old = self.root/'scan_report_1.json'
        old.write_text(json.dumps({'hosts':[{'hostname':'Pixel-8a','mac':MAC}]}))
        os.utime(old,(10000,10000))
        (self.root/'scan_report_2.json').write_text('{')
        self.assertEqual(latest(self.root)[1],1)
        self.assertIn('Pixel 8a',page(self.root))
        self.assertIn('No matching devices',page(self.root,'absent'))

    def test_escaping(self):
        (self.root/'scan_report_1.json').write_text(json.dumps({'hosts':[{'hostname':'<script>alert(1)</script>'}]}))
        html = page(self.root, '"<script>')
        self.assertNotIn('<script>',html)
        self.assertIn('&lt;script&gt;',html)

    def test_http_refresh(self):
        with serve(self.root,0) as server:
            t = threading.Thread(target=server.serve_forever,daemon=True)
            t.start()
            try:
                url = 'http://127.0.0.1:%s/' % server.server_port
                with urlopen(url,timeout=3) as response:
                    self.assertIn(b'Waiting for a completed scan',response.read())
                (self.root/'scan_report_1.json').write_text(json.dumps({'hosts':[{'hostname':'Galaxy-A54'}]}))
                with urlopen(url,timeout=3) as response:
                    self.assertIn(b'Galaxy A54',response.read())
            finally:
                server.shutdown()
                t.join()


class MapperIntegration(unittest.TestCase):
    def test_cli_and_saved_inventory(self):
        import contextlib
        import io
        import runpy
        import sys
        import types
        from pathlib import Path

        root = Path(__file__).resolve().parents[1]
        with mock.patch.dict(sys.modules, {
            'nmap': types.ModuleType('nmap'),
            'visualizer.graph': types.SimpleNamespace(visualize_network=mock.Mock()),
        }):
            mapper = runpy.run_path(str(root / 'main.py'))
        for hosts in ([], [{'ip':'192.0.2.1', 'state':'up', 'hostname':'Galaxy-A54', 'mac':MAC, 'vendor':'Test adapter'}]):
            with tempfile.TemporaryDirectory() as temp, mock.patch.dict(os.environ, {'XDG_CONFIG_HOME':temp}):
                scan_profiles.cache_clear()
                args = types.SimpleNamespace(network='192.0.2.0/24', ports=False, detect_os=False, visualize=False)
                output = io.StringIO()
                def save_local(report):
                    return mapper['save_report'](report, temp)
                with mock.patch.dict(mapper['main'].__globals__, parse_arguments=lambda:args,
                                     discover_hosts=lambda _:hosts, save_report=save_local), contextlib.redirect_stdout(output):
                    self.assertEqual(mapper['main'](), 0)
                data, skipped = latest(Path(temp))
                self.assertEqual(skipped, 0)
                self.assertEqual(len(data['hosts']),len(hosts))
                if hosts:
                    self.assertIn('Galaxy A54', output.getvalue())
                    self.assertEqual(data['hosts'][0]['identity']['model'], 'Galaxy A54')
                    self.assertIn('Galaxy A54', page(Path(temp)))
                else:
                    self.assertIn('contains no devices', page(Path(temp)))


if __name__ == '__main__':
    unittest.main()
