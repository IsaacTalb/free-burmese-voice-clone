import contextlib
import io
import json
import threading
from http.server import ThreadingHTTPServer
from urllib.request import Request, urlopen
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import clone
import engine
import server
from text_utils import build_control_text
from voice_presets import CONTROL_MAX, PRESETS, PRESET_IDS, resolve_control


class DeliveryTests(unittest.TestCase):
    def test_registry(self):
        self.assertEqual(len(PRESETS), len(set(PRESET_IDS)))
        self.assertGreaterEqual(len(PRESETS), 25)
        for key in ('angry', 'aggressive', 'podcast', 'storyteller', 'laughing', 'crying', 'whisper', 'furious'):
            self.assertIn(key, PRESET_IDS)
        for preset in PRESETS:
            hint = resolve_control(preset['id'])
            self.assertEqual(hint, preset['control'])
            self.assertLessEqual(len(hint), CONTROL_MAX)
            self.assertNotIn('(', hint)
            self.assertEqual(engine.synthesis_mode('reference transcript', hint), 'control' if hint else 'hifi')
            self.assertEqual(build_control_text(hint, 'မင်္ဂလာပါ'), f'({hint})မင်္ဂလာပါ' if hint else 'မင်္ဂလာပါ')

    def test_cli_presets_custom_and_natural(self):
        parser = clone.build_parser()
        for key in PRESET_IDS:
            opts = clone.read_options(parser.parse_args(['--preset', key]), parser)
            self.assertEqual(opts['preset'], key)
            self.assertEqual(opts['control'], resolve_control(key))
        opts = clone.read_options(parser.parse_args(['--emotion', 'calm, soft tone']), parser)
        self.assertEqual(opts['control'], 'calm, soft tone')
        self.assertIsNone(opts['preset'])
        self.assertEqual(clone.read_options(parser.parse_args([]), parser)['control'], '')
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            clone.read_options(parser.parse_args(['--preset', 'angry', '--emotion', 'custom']), parser)
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            parser.parse_args(['--preset', 'not-valid'])

    def test_cli_list_and_dry_run_without_model(self):
        with contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(clone.main(['--list-presets']), 0)
        self.assertIn('podcast', out.getvalue())
        with tempfile.TemporaryDirectory() as td:
            ref = Path(td) / 'fixture.wav'
            ref.touch()  # dry-run never reads or synthesizes audio
            ref.with_suffix('.txt').write_text('reference', encoding='utf-8')
            with contextlib.redirect_stdout(io.StringIO()) as out, patch('engine.load_model', side_effect=AssertionError('must not load')):
                self.assertEqual(clone.main(['မင်္ဂလာပါ', '--voice', str(ref), '--preset', 'aggressive', '--out-dir', td, '--dry-run']), 0)
            self.assertIn('Delivery: aggressive', out.getvalue())
            self.assertIn('control', out.getvalue())
            self.assertFalse((Path(td) / 'fixture').exists())

    def test_api_resolution_and_backwards_compatibility(self):
        for key in PRESET_IDS:
            opts = server.parse_generation_options({'preset': key, 'speed': 1.15, 'pause': .12})
            self.assertEqual(opts['control'], resolve_control(key))
            self.assertEqual(opts['preset'], key)
            self.assertEqual(opts['speed'], 1.15)
        self.assertEqual(server.parse_generation_options({'emotion': 'custom hint'})['control'], 'custom hint')
        self.assertEqual(server.parse_generation_options({'control': 'another hint'})['control'], 'another hint')
        self.assertEqual(server.parse_generation_options({})['control'], '')
        for bad in ({'preset': 'missing'}, {'preset': 'angry', 'control': 'custom'}, {'preset': 42}):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                server.parse_generation_options(bad)

    def test_live_http_preset_route_and_generation_boundary(self):
        received=[]
        def fake_generate(payload):
            received.append(server.parse_generation_options(payload))
            return {'job_id': 'fixture', 'state': 'queued', 'chunks': 1}
        http=ThreadingHTTPServer(('127.0.0.1', 0), server.Handler)
        thread=threading.Thread(target=http.serve_forever, daemon=True)
        thread.start()
        try:
            base=f'http://127.0.0.1:{http.server_port}'
            with urlopen(base+'/api/presets', timeout=5) as response:
                self.assertEqual(json.load(response)['presets'], list(PRESETS))
            body=json.dumps({'voice':'fixture','text':'မင်္ဂလာပါ','preset':'angry'},ensure_ascii=False).encode('utf-8')
            with patch('server.start_generation',side_effect=fake_generate):
                with urlopen(Request(base+'/api/generate', data=body, headers={'Content-Type':'application/json'}), timeout=5) as response:
                    self.assertEqual(response.status,202)
                    self.assertEqual(json.load(response)['job_id'],'fixture')
            self.assertEqual(received[0]['preset'],'angry')
            self.assertEqual(received[0]['control'],resolve_control('angry'))
        finally:
            http.shutdown()
            http.server_close()
            thread.join(timeout=5)

    def test_presets_route(self):
        with patch.object(server.Handler, '__init__', return_value=None):
            handler = server.Handler()
        handler.path = '/api/presets'
        with patch.object(handler, '_json') as reply:
            handler.do_GET()
        reply.assert_called_once_with({'presets': list(PRESETS)})


if __name__ == '__main__':
    unittest.main()
