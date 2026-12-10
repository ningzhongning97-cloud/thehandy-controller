"""
Main API client for The Handy Controller
"""

import time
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


class HandyController:
    """Main controller class for interacting with The Handy device"""

    def __init__(self, connection_key: Optional[str] = None):
        """
        Initialize The Handy Controller

        Args:
            connection_key: Connection key for the device. If not provided, will use env variable
        """
        self.config = get_config()
        self.connection_key = connection_key or self.config.CONNECTION_KEY
        
        if not self.connection_key:
            raise HandyConnectionError("Connection key is required. Set HANDY_CONNECTION_KEY environment variable.")
        
        self.base_url = self.config.API_BASE_URL
        self.timeout = self.config.REQUEST_TIMEOUT
        self.session = requests.Session()
        self._is_connected = False
        self._device_info = None
        self._server_time_offset: Optional[int] = None
        self._script_position_ms = 0
        self._script_started_at: Optional[int] = None

    def _get_headers(self) -> Dict[str, str]:
        """Get request headers with authentication"""
        return {
            "Content-Type": "application/json",
            "X-Connection-Key": self.connection_key,
        }

    def _make_request(
        self,
        method: str,
        endpoint: str,
        data: Optional[Dict[str, Any]] = None,
        params: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """
        Make HTTP request to The Handy API

        Args:
            method: HTTP method (GET, POST, PUT, DELETE)
            endpoint: API endpoint
            data: Request body data
            params: Query parameters

        Returns:
            Response data as dictionary

        Raises:
            HandyTimeoutError: If request times out
            HandyAPIError: If API request fails
            HandyDeviceError: If device returns an error
        """
        url = f"{self.base_url}{endpoint}"
        headers = self._get_headers()

        try:
            response = self.session.request(
                method=method,
                url=url,
                json=data,
                params=params,
                headers=headers,
                timeout=self.timeout,
            )

            if response.status_code == 200 or response.status_code == 201:
                return response.json() if response.text else {}
            elif response.status_code == 401:
                raise HandyConnectionError("Invalid connection key")
            elif response.status_code == 404:
                raise HandyAPIError(f"Endpoint not found: {endpoint}")
            else:
                raise HandyDeviceError(f"Device error: {response.status_code} - {response.text}")

        except requests.Timeout:
            raise HandyTimeoutError(f"Request timed out after {self.timeout} seconds")
        except requests.RequestException as e:
            raise HandyAPIError(f"Request failed: {str(e)}")

    def connect(self) -> bool:
        """
        Connect to the device

        Returns:
            True if connection successful
        """
        try:
            self._device_info = self.get_device_info()
            if not self._device_info.get("connected", False):
                self._is_connected = False
                raise HandyConnectionError("设备未在线，请检查 The Handy 是否已连上 WiFi，以及 Connection Key 是否正确")
            self._is_connected = True
            logger.info(f"Connected to device: {self._device_info}")
            return True
        except HandyConnectionError:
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
        """
        Get device information (v2: /connected)
        """
        return self._make_request("GET", "/connected")

    def get_status(self) -> Dict[str, Any]:
        """
        Get current device status (v2: /info)
        """
        return self._make_request("GET", "/info")

    def set_speed(self, speed: int) -> Dict[str, Any]:
        """
        Set device speed via HAMP mode (0-100)
        """
        if not 0 <= speed <= 100:
            raise ValueError("Speed must be between 0 and 100")
        # v2: set mode → velocity → start
        self._make_request("PUT", "/mode", data={"mode": 0})
        self._make_request("PUT", "/hamp/velocity", data={"velocity": speed})
        return self._make_request("PUT", "/hamp/start")

    def set_position(self, position: int) -> Dict[str, Any]:
        """
        Set absolute slide position (0-100)
        """
        if not 0 <= position <= 100:
            raise ValueError("Position must be between 0 and 100")
        return self._make_request("PUT", "/slide/position/absolute/timestep",
                                  data={"position": position, "duration": 300})

    def stop(self) -> Dict[str, Any]:
        """Stop the device (HAMP stop)"""
        return self._make_request("PUT", "/hamp/stop")

    def set_stroke(self, min_pos: int, max_pos: int) -> Dict[str, Any]:
        """Set stroke range: min_pos=bottom, max_pos=top (0-100 each)"""
        self._make_request("PUT", "/slide/min", data={"position": min_pos})
        return self._make_request("PUT", "/slide/max", data={"position": max_pos})

    def set_depth_and_pos(self, center: int, depth: int) -> Dict[str, Any]:
        """Set center position and stroke depth. depth=0 is shallow, 100 is full stroke."""
        half = int(depth / 2)
        min_pos = max(0, center - half)
        max_pos = min(100, center + half)
        return self.set_stroke(min_pos, max_pos)

    # ------------------------------------------------------------------
    # Script playback (HSSP: Handy Synchronized Script Protocol, API v2)
    #
    # API v2 has no script library, so there is nothing to list. A script
    # is a funscript (or CSV) hosted at a public URL. The device downloads
    # it during /hssp/setup, then /hssp/play starts it at a given point in
    # time, synchronised to the Handy server clock.
    # ------------------------------------------------------------------

    MODE_HAMP = 0
    MODE_HSSP = 1

    def get_server_time(self) -> int:
        """Return the Handy server time in milliseconds (v2: GET /servertime)."""
        return int(self._make_request("GET", "/servertime")["serverTime"])

    def sync_server_time(self, samples: int = 5) -> int:
        """
        Estimate the offset between the local clock and the Handy server clock.

        Uses the average of several round trips, assuming the server time is
        sampled halfway through each request.

        Returns:
            Offset in milliseconds (server time minus local time)
        """
        if samples < 1:
            raise ValueError("samples must be at least 1")
        offsets = []
        for _ in range(samples):
            sent = self._now_ms()
            server_time = self.get_server_time()
            received = self._now_ms()
            offsets.append(server_time + (received - sent) / 2 - received)
        self._server_time_offset = round(sum(offsets) / len(offsets))
        return self._server_time_offset

    def estimated_server_time(self) -> int:
        """Current server time estimated from the local clock and the synced offset."""
        if self._server_time_offset is None:
            self.sync_server_time()
        return self._now_ms() + self._server_time_offset

    def setup_script(self, url: str, sha256: Optional[str] = None) -> Dict[str, Any]:
        """
        Load a script onto the device (v2: PUT /mode, then PUT /hssp/setup)

        Args:
            url: Public URL of a funscript or CSV script
            sha256: Optional SHA-256 of the script, lets the device skip a
                download it already has cached

        Returns:
            Response data from /hssp/setup
        """
        if not url or not url.startswith(("http://", "https://")):
            raise ValueError("Script URL must be an http(s) URL")
        self._make_request("PUT", "/mode", data={"mode": self.MODE_HSSP})
        data: Dict[str, Any] = {"url": url}
        if sha256:
            data["sha256"] = sha256
        result = self._make_request("PUT", "/hssp/setup", data=data)
        self._script_position_ms = 0
        self._script_started_at = None
        return result

    def play_script(self, start_time: int = 0) -> Dict[str, Any]:
        """
        Start the loaded script (v2: PUT /hssp/play)

        Args:
            start_time: Position in the script to start from, in milliseconds

        Returns:
            Response data
        """
        if start_time < 0:
            raise ValueError("start_time must be 0 or more")
        result = self._make_request(
            "PUT",
            "/hssp/play",
            data={
                "estimatedServerTime": self.estimated_server_time(),
                "startTime": int(start_time),
            },
        )
        self._script_position_ms = int(start_time)
        self._script_started_at = self._now_ms()
        return result

    def stop_script(self) -> Dict[str, Any]:
        """Stop script playback and rewind to the start (v2: PUT /hssp/stop)"""
        result = self._make_request("PUT", "/hssp/stop")
        self._script_position_ms = 0
        self._script_started_at = None
        return result

    def pause_script(self) -> Dict[str, Any]:
        """
        Pause the script.

        API v2 has no pause endpoint, so this stops playback and remembers the
        current position so that resume_script() can continue from there.
        """
        position = self.get_script_position()
        result = self._make_request("PUT", "/hssp/stop")
        self._script_position_ms = position
        self._script_started_at = None
        return result

    def resume_script(self) -> Dict[str, Any]:
        """Resume the script from where pause_script() stopped it."""
        return self.play_script(self._script_position_ms)

    def get_script_position(self) -> int:
        """Locally tracked script position in milliseconds."""
        if self._script_started_at is None:
            return self._script_position_ms
        return self._script_position_ms + (self._now_ms() - self._script_started_at)

    def get_script_state(self) -> Dict[str, Any]:
        """Get the HSSP state reported by the device (v2: GET /hssp/state)"""
        return self._make_request("GET", "/hssp/state")

    @staticmethod
    def _now_ms() -> int:
        return int(time.time() * 1000)
