"""
Tests for HSSP script playback (Handy API v2)
"""

import os
import sys
import unittest
from unittest.mock import MagicMock, patch

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

from thehandy import HandyController


def _response(body):
    resp = MagicMock()
    resp.status_code = 200
    resp.json.return_value = body
    resp.text = 'x'
    return resp


class TestScriptPlayback(unittest.TestCase):

    def setUp(self):
        patcher = patch('thehandy.client.requests.Session.request')
        self.mock_request = patcher.start()
        self.addCleanup(patcher.stop)
        self.mock_request.return_value = _response({'result': 0})

        clock = patch.object(HandyController, '_now_ms')
        self.now = clock.start()
        self.addCleanup(clock.stop)
        self.now.return_value = 1_000_000

        self.controller = HandyController(connection_key='test_key')

    def calls(self):
        """(method, path, json) for each request made."""
        out = []
        for c in self.mock_request.call_args_list:
            path = c.kwargs['url'][len(self.controller.base_url):]
            out.append((c.kwargs['method'], path, c.kwargs['json']))
        return out

    # --- endpoints that are not in v2 must be gone ---

    def test_no_scripts_library_endpoints(self):
        self.assertFalse(hasattr(self.controller, 'get_scripts'))
        self.controller._server_time_offset = 0
        self.controller.setup_script('https://example.com/a.funscript')
        self.controller.play_script()
        self.controller.pause_script()
        self.controller.resume_script()
        self.controller.stop_script()
        for _, path, _ in self.calls():
            self.assertFalse(path.startswith('/scripts'), path)

    # --- server time ---

    def test_get_server_time(self):
        self.mock_request.return_value = _response({'serverTime': 1234})
        self.assertEqual(self.controller.get_server_time(), 1234)
        self.assertEqual(self.calls(), [('GET', '/servertime', None)])

    def test_sync_server_time_accounts_for_round_trip(self):
        # each request takes 100 ms; server is 5000 ms ahead of local clock
        self.now.side_effect = [1000, 1100, 2000, 2100]
        self.mock_request.side_effect = [
            _response({'serverTime': 6050}),
            _response({'serverTime': 7050}),
        ]
        self.assertEqual(self.controller.sync_server_time(samples=2), 5000)

    def test_sync_server_time_rejects_zero_samples(self):
        with self.assertRaises(ValueError):
            self.controller.sync_server_time(samples=0)

    # --- setup ---

    def test_setup_script_sets_mode_then_url(self):
        self.controller.setup_script('https://example.com/a.funscript')
        self.assertEqual(self.calls(), [
            ('PUT', '/mode', {'mode': 1}),
            ('PUT', '/hssp/setup', {'url': 'https://example.com/a.funscript'}),
        ])

    def test_setup_script_passes_sha256(self):
        self.controller.setup_script('https://example.com/a.funscript', sha256='abc')
        self.assertEqual(self.calls()[-1][2],
                         {'url': 'https://example.com/a.funscript', 'sha256': 'abc'})

    def test_setup_script_rejects_non_url(self):
        for bad in ('', 'sample_script_1', 'ftp://x/a.funscript'):
            with self.assertRaises(ValueError):
                self.controller.setup_script(bad)
        self.assertEqual(self.calls(), [])

    # --- play / stop ---

    def test_play_script_sends_estimated_server_time(self):
        self.controller._server_time_offset = 500
        self.controller.play_script(2000)
        self.assertEqual(self.calls(), [
            ('PUT', '/hssp/play', {'estimatedServerTime': 1_000_500, 'startTime': 2000}),
        ])

    def test_play_script_syncs_clock_first_if_needed(self):
        self.mock_request.side_effect = [_response({'serverTime': 1_000_000})] * 5 + [
            _response({'result': 0})]
        self.controller.play_script()
        paths = [p for _, p, _ in self.calls()]
        self.assertEqual(paths, ['/servertime'] * 5 + ['/hssp/play'])

    def test_play_script_rejects_negative_start(self):
        with self.assertRaises(ValueError):
            self.controller.play_script(-1)

    def test_stop_script(self):
        self.controller.stop_script()
        self.assertEqual(self.calls(), [('PUT', '/hssp/stop', None)])
        self.assertEqual(self.controller.get_script_position(), 0)

    def test_get_script_state(self):
        self.mock_request.return_value = _response({'state': 4})
        self.assertEqual(self.controller.get_script_state(), {'state': 4})
        self.assertEqual(self.calls(), [('GET', '/hssp/state', None)])

    # --- pause / resume emulation ---

    def test_pause_then_resume_continues_from_position(self):
        self.controller._server_time_offset = 0
        self.controller.play_script(1000)
        self.now.return_value += 3000
        self.controller.pause_script()
        self.assertEqual(self.controller.get_script_position(), 4000)

        self.now.return_value += 10_000  # time while paused does not count
        self.controller.resume_script()
        self.assertEqual(self.calls()[-2], ('PUT', '/hssp/stop', None))
        self.assertEqual(self.calls()[-1][1:],
                         ('/hssp/play', {'estimatedServerTime': self.now.return_value,
                                         'startTime': 4000}))

    def test_setup_resets_position(self):
        self.controller._server_time_offset = 0
        self.controller.play_script(5000)
        self.controller.setup_script('https://example.com/b.funscript')
        self.assertEqual(self.controller.get_script_position(), 0)


if __name__ == '__main__':
    unittest.main()
