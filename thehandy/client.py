"""
Main API client for The Handy Controller
"""

import requests
import logging
from typing import Dict, Any, Optional
from .config import get_config
from .exceptions import (
    HandyConnectionError,
    HandyAPIError,
    HandyTimeoutError,
    HandyDeviceError,
)

# Setup logging
logger = logging.getLogger(__name__)


DEFAULT_API_V3_URL = "https://www.handyfeeling.com/api/handy-rest/v3"

# Device modes in Handy API v3 (PUT /mode)
MODE_HAMP = 0
MODE_HSSP = 1
MODE_HDSP = 2


class HandyController:
    """Main controller class for interacting with The Handy device (Handy API v3, firmware 4.x)"""

    def __init__(self, connection_key: Optional[str] = None, app_id: Optional[str] = None):
        """
        Initialize The Handy Controller

        Args:
            connection_key: Connection key for the device. Falls back to HANDY_CONNECTION_KEY.
            app_id: Handy API v3 Application ID. Falls back to HANDY_APP_ID.
        """
        self.config = get_config()
        self.connection_key = connection_key or self.config.CONNECTION_KEY
        self.app_id = app_id or self.config.APP_ID

        if not self.connection_key:
            raise HandyConnectionError("Connection key is required. Set HANDY_CONNECTION_KEY environment variable.")
        if not self.app_id:
            raise HandyConnectionError(
                "Handy API v3 需要 Application ID。请在 https://user.handyfeeling.com 注册并创建应用，"
                "然后在 .env 中设置 HANDY_APP_ID。"
            )

        self.base_url = self.config.API_BASE_URL.rstrip("/")
        if "/v3" not in self.base_url:
            # Old .env files point at API v1/v2, which firmware 4.x devices do not support.
            logger.warning(
                f"HANDY_API_URL={self.base_url} is not an API v3 URL; using {DEFAULT_API_V3_URL} instead"
            )
            self.base_url = DEFAULT_API_V3_URL
        self.timeout = self.config.REQUEST_TIMEOUT
        self.session = requests.Session()
        self._is_connected = False
        self._device_info = None
        self._mode: Optional[int] = None
        self._hamp_running = False

    def _get_headers(self) -> Dict[str, str]:
        """Get request headers with authentication"""
        return {
            "Content-Type": "application/json",
            "Accept": "application/json",
            "X-Connection-Key": self.connection_key,
            "X-Api-Key": self.app_id,
        }

    def _make_request(
        self,
        method: str,
        endpoint: str,
        data: Optional[Dict[str, Any]] = None,
        params: Optional[Dict[str, Any]] = None,
    ) -> Any:
        """
        Make HTTP request to The Handy API v3.

        v3 wraps responses as {"result": ...} or {"error": {...}}. This returns the
        unwrapped result and raises on errors.

        Raises:
            HandyTimeoutError: If request times out
            HandyConnectionError: If auth fails or the device is offline
            HandyAPIError: If API request fails
            HandyDeviceError: If device returns an error
        """
        url = f"{self.base_url}{endpoint}"

        try:
            response = self.session.request(
                method=method,
                url=url,
                json=data,
                params=params,
                headers=self._get_headers(),
                timeout=self.timeout,
            )
        except requests.Timeout:
            raise HandyTimeoutError(f"Request timed out after {self.timeout} seconds")
        except requests.RequestException as e:
            raise HandyAPIError(f"Request failed: {str(e)}")

        body: Any = {}
        if response.text:
            try:
                body = response.json()
            except ValueError:
                body = {}

        error = body.get("error") if isinstance(body, dict) else None
        if error:
            message = f"{error.get('name', 'Error')}: {error.get('message', '')} (code {error.get('code')})"
            if error.get("connected") is False:
                raise HandyConnectionError(f"设备未在线: {message}")
            raise HandyDeviceError(message)

        if response.status_code in (200, 201, 204):
            if isinstance(body, dict) and "result" in body:
                return body["result"]
            return body
        if response.status_code in (401, 403):
            raise HandyConnectionError(
                f"Authentication failed ({response.status_code}). Check HANDY_APP_ID and the connection key."
            )
        if response.status_code == 404:
            raise HandyAPIError(f"Endpoint not found: {endpoint}")
        raise HandyDeviceError(f"Device error: {response.status_code} - {response.text}")

    def _ensure_mode(self, mode: int) -> None:
        """Switch device mode only when it differs from the last mode we set."""
        if self._mode != mode:
            self._make_request("PUT", "/mode", data={"mode": mode})
            self._mode = mode
            self._hamp_running = False

    def connect(self) -> bool:
        """
        Connect to the device

        Returns:
            True if connection successful
        """
        try:
            connected = self._make_request("GET", "/connected")
            if not (isinstance(connected, dict) and connected.get("connected", False)):
                self._is_connected = False
                raise HandyConnectionError("设备未在线，请检查 The Handy 是否已连上 WiFi，以及 Connection Key 是否正确")
            self._device_info = self.get_device_info()
            self._is_connected = True
            logger.info(f"Connected to device: {self._device_info}")
            return True
        except HandyConnectionError:
            self._is_connected = False
            raise
        except Exception as e:
            logger.error(f"Failed to connect: {str(e)}")
            self._is_connected = False
            raise

    def disconnect(self) -> bool:
        """
        Disconnect from the device

        Returns:
            True if disconnection successful
        """
        try:
            self.session.close()
            self._is_connected = False
            self._mode = None
            self._hamp_running = False
            logger.info("Disconnected from device")
            return True
        except Exception as e:
            logger.error(f"Failed to disconnect: {str(e)}")
            raise

    def is_connected(self) -> bool:
        """
        Check if connected to device

        Returns:
            True if connected, False otherwise
        """
        return self._is_connected

    def get_device_info(self) -> Dict[str, Any]:
        """Get device information (fw_version, hw_model_name, ...) via GET /info"""
        return self._make_request("GET", "/info")

    def get_status(self) -> Dict[str, Any]:
        """Get current device mode via GET /mode"""
        return self._make_request("GET", "/mode")

    def get_server_time(self) -> int:
        """Get Handy server time in ms (used for HSSP script sync)"""
        result = self._make_request("GET", "/servertime")
        return int(result["server_time"])

    def set_speed(self, speed: int) -> Dict[str, Any]:
        """
        Set device speed via HAMP mode (0-100)
        """
        if not 0 <= speed <= 100:
            raise ValueError("Speed must be between 0 and 100")
        self._ensure_mode(MODE_HAMP)
        # v3 velocity is 0.0-1.0
        result = self._make_request("PUT", "/hamp/velocity", data={"velocity": speed / 100})
        if not self._hamp_running:
            result = self._make_request("PUT", "/hamp/start")
            self._hamp_running = True
        return result

    def set_position(self, position: int) -> Dict[str, Any]:
        """
        Move slider to an absolute position (0-100) via HDSP
        """
        if not 0 <= position <= 100:
            raise ValueError("Position must be between 0 and 100")
        self._ensure_mode(MODE_HDSP)
        return self._make_request(
            "PUT", "/hdsp/xpt", data={"xp": position, "t": 300, "stop_on_target": True}
        )

    def stop(self) -> Dict[str, Any]:
        """Stop the device in whichever mode it is running"""
        if self._mode == MODE_HSSP:
            return self._make_request("PUT", "/hssp/stop")
        result = self._make_request("PUT", "/hamp/stop")
        self._hamp_running = False
        return result

    def set_stroke(self, min_pos: int, max_pos: int) -> Dict[str, Any]:
        """Set stroke range: min_pos=bottom, max_pos=top (0-100 each)"""
        if not (0 <= min_pos <= 100 and 0 <= max_pos <= 100 and min_pos <= max_pos):
            raise ValueError("Stroke range must satisfy 0 <= min_pos <= max_pos <= 100")
        # v3 slider stroke is relative, 0.0-1.0
        return self._make_request(
            "PUT", "/slider/stroke", data={"min": min_pos / 100, "max": max_pos / 100}
        )

    def set_depth_and_pos(self, center: int, depth: int) -> Dict[str, Any]:
        """Set center position and stroke depth. depth=0 is shallow, 100 is full stroke."""
        half = int(depth / 2)
        min_pos = max(0, center - half)
        max_pos = min(100, center + half)
        return self.set_stroke(min_pos, max_pos)

    def setup_script(self, script_url: str) -> Dict[str, Any]:
        """
        Load a funscript/CSV script from a public URL onto the device (HSSP setup)
        """
        self._ensure_mode(MODE_HSSP)
        return self._make_request("PUT", "/hssp/setup", data={"url": script_url})

    def play_script(self, script_url: Optional[str] = None, start_time: int = 0, loop: bool = False) -> Dict[str, Any]:
        """
        Play a script on the device (HSSP)

        Args:
            script_url: Public URL of the script. If given, the script is set up first.
            start_time: Position in the script to start from, in ms
            loop: Loop the script

        Returns:
            HSSP state
        """
        if script_url:
            self.setup_script(script_url)
        else:
            self._ensure_mode(MODE_HSSP)
        return self._make_request(
            "PUT",
            "/hssp/play",
            data={"start_time": start_time, "server_time": self.get_server_time(), "loop": loop},
        )

    def pause_script(self) -> Dict[str, Any]:
        """Pause current script"""
        return self._make_request("PUT", "/hssp/pause")

    def resume_script(self) -> Dict[str, Any]:
        """Resume paused script"""
        return self._make_request("PUT", "/hssp/resume", data={"pickUp": False})
