import requests
import logging
from typing import List, Dict, Any, Optional
from .google_auth import get_credentials # Assumes google_auth.py exists and handles authentication

logger = logging.getLogger("NestSDM")
logger.setLevel(logging.INFO)

# Base URL for the SDM API
SDM_API_BASE_URL = "https://smartdevicemanagement.googleapis.com/v1"

class SmartDeviceManagementAPI:
    """
    Client for interacting with the Google Smart Device Management (SDM) API.
    Handles device discovery and WebRTC stream control.
    """

    def __init__(self):
        # Retrieve authenticated Google credentials
        self.credentials = get_credentials()
        self.auth_session = self._create_auth_session()
        # Using the ID from your logs for context
        self.enterprise_id = "7a62353f-6684-49d6-905e-8ba9c6af861b"
        logger.info("SDM API initialized successfully.")

    def _create_auth_session(self) -> requests.Session:
        """Creates a requests session with the required authentication header."""
        session = requests.Session()
        session.headers.update({
            "Authorization": f"Bearer {self.credentials.token}",
            "Content-Type": "application/json"
        })
        return session

    def get_devices(self) -> List[Dict[str, Any]]:
        """Lists all authorized devices."""
        url = f"{SDM_API_BASE_URL}/enterprises/{self.enterprise_id}/devices"
        
        try:
            response = self.auth_session.get(url)
            response.raise_for_status()
            data = response.json()
            devices = data.get("devices", [])
            logger.info(f"✅ Found {len(devices)} device(s)")
            return devices
        except requests.exceptions.HTTPError as e:
            logger.error(f"❌ Error listing devices: {e}")
            logger.error(f"📄 Response Body: {e.response.text}")
            return []
        except Exception as e:
            logger.error(f"❌ An unexpected error occurred during device listing: {e}")
            return []

    def get_cameras(self) -> List[Dict[str, Any]]:
        """
        Filters the devices list to return only cameras capable of live streaming.
        
        FIX: Relaxed the check for 'GenerateWebRtcStream' in supportedCommands.
        If a device has the 'CameraLiveStream' trait, we assume it's a camera we can
        try to stream from, as the previous strict check was filtering out all devices.
        """
        devices = self.get_devices()
        cameras = []
        for device in devices:
            traits = device.get("traits", {})
            
            # Check for the general CameraLiveStream trait
            if "sdm.devices.traits.CameraLiveStream" in traits:
                # Add the device if it supports live streaming
                cameras.append(device)
                
                # OPTIONAL: Check for the specific WebRTC command for logging clarity
                is_webrtc_supported = "sdm.devices.commands.CameraLiveStream.GenerateWebRtcStream" in \
                                      traits.get("sdm.devices.traits.CameraLiveStream", {}).get("supportedCommands", [])
                
                if not is_webrtc_supported:
                    logger.warning(f"⚠️ Camera '{device.get('name', 'Unknown')}' lacks explicit WebRTC command listing. Proceeding anyway.")
            else:
                logger.debug(f"Skipping device '{device.get('name', 'Unknown')}' as it is not a CameraLiveStream device.")
                
        if not cameras:
            logger.error("🚫 No devices with the 'CameraLiveStream' trait were found.")
            
        return cameras

    def execute_command(self, device_name: str, command: str, params: Optional[Dict] = None) -> Optional[Dict]:
        """Generic method to execute a command on a device."""
        url = f"{SDM_API_BASE_URL}/{device_name}:executeCommand"
        payload = {"command": command}
        if params:
            payload["params"] = params
        
        logger.info(f"📡 Sending command '{command}' to: {url}")
        
        try:
            response = self.auth_session.post(url, json=payload)
            response.raise_for_status()
            return response.json().get("results")
        except requests.exceptions.HTTPError as e:
            logger.error(f"❌ Error executing command '{command}': {e}")
            logger.error(f"📄 Status Code: {e.response.status_code}")
            logger.error(f"📄 Response Body: {e.response.text}")
            return None
        except Exception as e:
            logger.error(f"❌ An unexpected error occurred during command execution: {e}")
            return None

    def generate_webrtc_stream(self, device_name: str, offer_sdp: str) -> Optional[Dict]:
        """
        Starts a WebRTC stream and returns the Answer SDP and Media Session ID.
        This correctly calls the supported WebRTC command.
        """
        command = "sdm.devices.commands.CameraLiveStream.GenerateWebRtcStream"
        return self.execute_command(device_name, command, {"offerSdp": offer_sdp})

    def stop_stream(self, device_name: str, media_session_id: str) -> Optional[Dict]:
        """Stops the active WebRTC stream using the Media Session ID."""
        command = "sdm.devices.commands.CameraLiveStream.StopWebRtcStream"
        return self.execute_command(device_name, command, {"mediaSessionId": media_session_id})
