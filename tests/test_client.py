"""
Unit tests for The Handy Controller
"""

import unittest
from unittest.mock import Mock, patch, MagicMock
import sys
import os

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

from thehandy import HandyController
from thehandy.exceptions import (
    HandyConnectionError,
    HandyAPIError,
    HandyTimeoutError,
    HandyDeviceError,
)


def _resp(body, status=200):
    import json
    r = MagicMock()
    r.status_code = status
    r.json.return_value = body
    r.text = json.dumps(body)
    return r


class TestHandyController(unittest.TestCase):
    """Test cases for HandyController"""

    def setUp(self):
        """Set up test fixtures"""
        os.environ['HANDY_CONNECTION_KEY'] = 'test_key_12345'
        os.environ['HANDY_APP_ID'] = 'test_app_id'

    def tearDown(self):
        """Clean up after tests"""
        for var in ('HANDY_CONNECTION_KEY', 'HANDY_APP_ID'):
            os.environ.pop(var, None)

    def test_init_with_connection_key(self):
        """Test controller initialization with connection key"""
        controller = HandyController(connection_key='test_key')
        self.assertEqual(controller.connection_key, 'test_key')
        self.assertFalse(controller.is_connected())

    def test_init_without_connection_key(self):
        """Test controller initialization without connection key"""
        del os.environ['HANDY_CONNECTION_KEY']
        with self.assertRaises(HandyConnectionError):
            HandyController()

    def test_get_headers(self):
        """Test header generation"""
        controller = HandyController(connection_key='test_key')
        headers = controller._get_headers()
        self.assertEqual(headers['X-Connection-Key'], 'test_key')
        self.assertEqual(headers['X-Api-Key'], 'test_app_id')
        self.assertEqual(headers['Content-Type'], 'application/json')

    def test_init_without_app_id(self):
        """API v3 requires an Application ID"""
        del os.environ['HANDY_APP_ID']
        with self.assertRaises(HandyConnectionError):
            HandyController(connection_key='test_key')

    def test_legacy_api_url_is_replaced_with_v3(self):
        os.environ['HANDY_API_URL'] = 'https://www.handyfeeling.com/api/v1'
        try:
            controller = HandyController(connection_key='test_key')
        finally:
            del os.environ['HANDY_API_URL']
        self.assertEqual(controller.base_url, 'https://www.handyfeeling.com/api/handy-rest/v3')

    def test_default_base_url_is_v3(self):
        controller = HandyController(connection_key='test_key')
        self.assertEqual(controller.base_url, 'https://www.handyfeeling.com/api/handy-rest/v3')

    @patch('thehandy.client.requests.Session.request')
    def test_make_request_success(self, mock_request):
        """Test successful API request"""
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {'status': 'ok'}
        mock_response.text = '{"status": "ok"}'
        mock_request.return_value = mock_response

        controller = HandyController(connection_key='test_key')
        result = controller._make_request('GET', '/status')
        self.assertEqual(result, {'status': 'ok'})

    @patch('thehandy.client.requests.Session.request')
    def test_make_request_timeout(self, mock_request):
        """Test request timeout"""
        import requests
        mock_request.side_effect = requests.Timeout()

        controller = HandyController(connection_key='test_key')
        with self.assertRaises(HandyTimeoutError):
            controller._make_request('GET', '/status')

    @patch('thehandy.client.requests.Session.request')
    def test_make_request_unauthorized(self, mock_request):
        """Test unauthorized request"""
        mock_response = MagicMock()
        mock_response.status_code = 401
        mock_request.return_value = mock_response

        controller = HandyController(connection_key='test_key')
        with self.assertRaises(HandyConnectionError):
            controller._make_request('GET', '/status')

    @patch('thehandy.client.requests.Session.request')
    def test_set_speed_valid(self, mock_request):
        """Test setting valid speed"""
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {'speed': 50}
        mock_response.text = '{"speed": 50}'
        mock_request.return_value = mock_response

        controller = HandyController(connection_key='test_key')
        result = controller.set_speed(50)
        self.assertEqual(result['speed'], 50)

    def test_set_speed_invalid(self):
        """Test setting invalid speed"""
        controller = HandyController(connection_key='test_key')
        with self.assertRaises(ValueError):
            controller.set_speed(150)
        with self.assertRaises(ValueError):
            controller.set_speed(-10)

    @patch('thehandy.client.requests.Session.request')
    def test_set_position_valid(self, mock_request):
        """Test setting valid position"""
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {'position': 75}
        mock_response.text = '{"position": 75}'
        mock_request.return_value = mock_response

        controller = HandyController(connection_key='test_key')
        result = controller.set_position(75)
        self.assertEqual(result['position'], 75)

    def test_set_position_invalid(self):
        """Test setting invalid position"""
        controller = HandyController(connection_key='test_key')
        with self.assertRaises(ValueError):
            controller.set_position(150)
        with self.assertRaises(ValueError):
            controller.set_position(-10)

    @patch('thehandy.client.requests.Session.request')
    def test_connect(self, mock_request):
        """Test device connection with a firmware 4.x device"""
        mock_request.side_effect = [
            _resp({'result': {'connected': True}}),
            _resp({'result': {'fw_status': 0, 'fw_version': '4.3.0+dcee7e58',
                              'hw_model_name': 'H01', 'session_id': 'abc'}}),
        ]

        controller = HandyController(connection_key='test_key')
        result = controller.connect()
        self.assertTrue(result)
        self.assertTrue(controller.is_connected())
        self.assertEqual(controller._device_info['fw_version'], '4.3.0+dcee7e58')
        self.assertTrue(mock_request.call_args_list[0].kwargs['url'].endswith('/v3/connected'))

    @patch('thehandy.client.requests.Session.request')
    def test_connect_offline(self, mock_request):
        mock_request.return_value = _resp({'result': {'connected': False}})
        controller = HandyController(connection_key='test_key')
        with self.assertRaises(HandyConnectionError):
            controller.connect()
        self.assertFalse(controller.is_connected())

    @patch('thehandy.client.requests.Session.request')
    def test_v3_error_body_raises(self, mock_request):
        mock_request.return_value = _resp(
            {'error': {'connected': False, 'name': 'DeviceNotConnected', 'message': 'offline', 'code': 1001}},
            status=400,
        )
        controller = HandyController(connection_key='test_key')
        with self.assertRaises(HandyConnectionError):
            controller._make_request('GET', '/info')

    @patch('thehandy.client.requests.Session.request')
    def test_set_speed_uses_v3_hamp(self, mock_request):
        mock_request.return_value = _resp({'result': {'play_state': 1}})
        controller = HandyController(connection_key='test_key')
        controller.set_speed(50)
        calls = [(c.kwargs['url'].rsplit('/v3', 1)[1], c.kwargs['json']) for c in mock_request.call_args_list]
        self.assertEqual(calls, [
            ('/mode', {'mode': 0}),
            ('/hamp/velocity', {'velocity': 0.5}),
            ('/hamp/start', None),
        ])
        # Second call only updates velocity
        mock_request.reset_mock()
        controller.set_speed(80)
        self.assertEqual(len(mock_request.call_args_list), 1)
        self.assertEqual(mock_request.call_args.kwargs['json'], {'velocity': 0.8})

    @patch('thehandy.client.requests.Session.request')
    def test_set_stroke_is_relative(self, mock_request):
        mock_request.return_value = _resp({'result': {}})
        controller = HandyController(connection_key='test_key')
        controller.set_depth_and_pos(50, 60)
        self.assertTrue(mock_request.call_args.kwargs['url'].endswith('/slider/stroke'))
        self.assertEqual(mock_request.call_args.kwargs['json'], {'min': 0.2, 'max': 0.8})

    @patch('thehandy.client.requests.Session.request')
    def test_play_script_hssp(self, mock_request):
        mock_request.side_effect = [
            _resp({'result': {}}),                        # PUT /mode
            _resp({'result': {'play_state': 2}}),         # PUT /hssp/setup
            _resp({'server_time': 1234567}),              # GET /servertime
            _resp({'result': {'play_state': 1}}),         # PUT /hssp/play
        ]
        controller = HandyController(connection_key='test_key')
        controller.play_script('https://example.com/s.funscript')
        calls = mock_request.call_args_list
        self.assertEqual(calls[0].kwargs['json'], {'mode': 1})
        self.assertEqual(calls[1].kwargs['json'], {'url': 'https://example.com/s.funscript'})
        self.assertEqual(calls[3].kwargs['json'], {'start_time': 0, 'server_time': 1234567, 'loop': False})

    @patch('thehandy.client.requests.Session.close')
    def test_disconnect(self, mock_close):
        """Test device disconnection"""
        controller = HandyController(connection_key='test_key')
        controller._is_connected = True
        result = controller.disconnect()
        self.assertTrue(result)
        self.assertFalse(controller.is_connected())


if __name__ == '__main__':
    unittest.main()
