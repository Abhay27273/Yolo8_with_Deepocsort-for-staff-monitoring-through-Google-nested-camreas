"""
Bridge Server Module
Responsibility: Standalone service that runs the bridge
Main orchestrator for Nest WebRTC to RTSP bridge
"""

import asyncio
import logging
import signal
import sys
import subprocess
import time
import threading
from typing import Dict, Optional, List
from datetime import datetime, timedelta
import os

if __package__ is None or __package__ == "":
    sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from nest_bridge.google_auth import get_credentials
from nest_bridge.sdm_api import SmartDeviceManagementAPI
from nest_bridge.webrtc_client import WebRtcStreamer
from nest_bridge.ffmpeg_transcoder import FFmpegTranscoder
from nest_bridge.config import Config

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


class CameraBridge:
    """Represents a single camera bridge (WebRTC → FFmpeg → RTSP)"""
    
    def __init__(self, device_info: Dict, sdm_api: SmartDeviceManagementAPI, rtsp_base_url: str):
        """
        Initialize camera bridge
        
        Args:
            device_info: Camera device information from SDM API
            sdm_api: SDM API client instance
            rtsp_base_url: Base RTSP URL (e.g., rtsp://localhost:8554)
        """
        self.device_info = device_info
        self.device_name = device_info['name']
        self.device_id = self._extract_device_id(device_info['name'])
        self.custom_name = self._get_custom_name(device_info)
        
        # Create sanitized stream name for RTSP URL
        self.stream_name = self.custom_name.lower().replace(' ', '_').replace('-', '_')
        self.rtsp_url = f"{rtsp_base_url}/{self.stream_name}"
        
        # Components
        self.sdm_api = sdm_api
        self.webrtc_streamer: Optional[WebRtcStreamer] = None
        self.ffmpeg_transcoder: Optional[FFmpegTranscoder] = None
        
        # State
        self.is_running = False
        self.frame_count = 0
        self.last_frame_time = None
        self.start_time = None
        self._frame_thread: Optional[threading.Thread] = None
        self._stop_event = threading.Event()
        
        logger.info(f"Created bridge for camera: {self.custom_name} → {self.rtsp_url}")
    
    @staticmethod
    def _extract_device_id(device_name: str) -> str:
        """Extract short device ID from full name"""
        return device_name.split('/')[-1][:8]
    
    @staticmethod
    def _get_custom_name(device_info: Dict) -> str:
        """Get custom name from device traits"""
        traits = device_info.get('traits', {})
        info_trait = traits.get('sdm.devices.traits.Info', {})
        return info_trait.get('customName', 'Unknown Camera')
    
    def start(self) -> bool:
        """
        Start the camera bridge
        
        Returns:
            bool: True if started successfully
        """
        if self.is_running:
            logger.warning(f"Bridge already running for {self.custom_name}")
            return True
        
        try:
            logger.info(f"Starting bridge for {self.custom_name}...")
            
            # 1. Create WebRTC streamer
            self.webrtc_streamer = WebRtcStreamer(self.sdm_api, self.device_name)
            
            # 2. Start WebRTC connection
            logger.info(f"Connecting WebRTC for {self.custom_name}...")
            result = self.webrtc_streamer.start_negotiation()
            if not result:
                logger.error(f"Failed to start WebRTC negotiation for {self.custom_name}")
                self.stop()
                return False
            
            # Connection already established by start_negotiation (it waits internally)
            if not self.webrtc_streamer.is_connected:
                logger.error(f"WebRTC connection not established for {self.custom_name}")
                self.stop()
                return False
            
            logger.info(f"✅ WebRTC connected for {self.custom_name}")
            
            # 3. Create FFmpeg transcoder
            self.ffmpeg_transcoder = FFmpegTranscoder(
                camera_id=self.device_id,
                rtsp_url=self.rtsp_url,
                width=640,
                height=480,
                fps=30
            )
            
            # 4. Start FFmpeg
            logger.info(f"Starting FFmpeg transcoder for {self.custom_name}...")
            if not self.ffmpeg_transcoder.start():
                logger.error(f"Failed to start FFmpeg for {self.custom_name}")
                self.stop()
                return False
            
            logger.info(f"✅ FFmpeg transcoder started for {self.custom_name}")
            
            # 5. Start frame processing thread
            self.is_running = True
            self.start_time = datetime.now()
            self._stop_event.clear()
            self._frame_thread = threading.Thread(target=self._process_frames, daemon=True)
            self._frame_thread.start()
            
            logger.info(f"✅ Bridge started successfully for {self.custom_name}")
            return True
            
        except Exception as e:
            logger.error(f"Error starting bridge for {self.custom_name}: {e}")
            self.stop()
            return False
    
    def _process_frames(self):
        """Process frames from WebRTC and send to FFmpeg (runs in separate thread)"""
        logger.info(f"Frame processing thread started for {self.custom_name}")
        
        while not self._stop_event.is_set() and self.is_running:
            try:
                # Get frame from WebRTC streamer
                frame = self.webrtc_streamer.read_frame()
                
                if frame is not None:
                    # Send frame to FFmpeg
                    if self.ffmpeg_transcoder and self.ffmpeg_transcoder.write_frame(frame):
                        self.frame_count += 1
                        
                        # Log stats every 100 frames
                        if self.frame_count % 100 == 0:
                            uptime = (datetime.now() - self.start_time).total_seconds()
                            fps = self.frame_count / uptime if uptime > 0 else 0
                            logger.info(f"{self.custom_name}: {self.frame_count} frames, {fps:.2f} FPS")
                else:
                    # No frame available, wait a bit
                    time.sleep(0.01)
                
            except Exception as e:
                logger.error(f"Error processing frame for {self.custom_name}: {e}")
                time.sleep(0.1)
        
        logger.info(f"Frame processing thread stopped for {self.custom_name}")
    
    def stop(self):
        """Stop the camera bridge"""
        if not self.is_running:
            return
        
        logger.info(f"Stopping bridge for {self.custom_name}...")
        
        self.is_running = False
        self._stop_event.set()
        
        # Stop frame processing thread
        if self._frame_thread and self._frame_thread.is_alive():
            self._frame_thread.join(timeout=5)
        
        # Stop FFmpeg transcoder
        if self.ffmpeg_transcoder:
            self.ffmpeg_transcoder.stop()
            self.ffmpeg_transcoder = None
        
        # Stop WebRTC streamer
        if self.webrtc_streamer:
            self.webrtc_streamer.stop()
            self.webrtc_streamer = None
        
        logger.info(f"✅ Bridge stopped for {self.custom_name}. Total frames: {self.frame_count}")
    
    def get_stats(self) -> Dict:
        """Get bridge statistics"""
        uptime = (datetime.now() - self.start_time).total_seconds() if self.start_time else 0
        fps = self.frame_count / uptime if uptime > 0 else 0
        
        return {
            'camera_name': self.custom_name,
            'device_id': self.device_id,
            'rtsp_url': self.rtsp_url,
            'is_running': self.is_running,
            'frame_count': self.frame_count,
            'uptime_seconds': uptime,
            'fps': fps,
            'webrtc_connected': self.webrtc_streamer.is_connected if self.webrtc_streamer else False,
            'ffmpeg_running': self.ffmpeg_transcoder.is_running() if self.ffmpeg_transcoder else False
        }


class BridgeServer:
    """Main bridge orchestrator - runs independently"""
    
    def __init__(self):
        """Initialize the bridge server"""
        self.credentials = None
        self.sdm_api: Optional[SmartDeviceManagementAPI] = None
        self.bridges: Dict[str, CameraBridge] = {}
        self.mediamtx_process: Optional[subprocess.Popen] = None
        self.running = False
        self.token_refresh_thread: Optional[threading.Thread] = None
        self._stop_event = threading.Event()
        
        # Signal handlers
        signal.signal(signal.SIGINT, self._signal_handler)
        signal.signal(signal.SIGTERM, self._signal_handler)
        
        logger.info("Bridge Server initialized")
    
    def _signal_handler(self, signum, frame):
        """Handle shutdown signals"""
        logger.info(f"Received signal {signum}, shutting down gracefully...")
        self.stop()
        sys.exit(0)
    
    def start(self) -> bool:
        """
        Start the bridge server
        
        Steps:
        1. Authenticate with Google
        2. Get all cameras
        3. Start MediaMTX RTSP server
        4. For each camera:
           - Create WebRtcStreamer
           - Create FFmpegTranscoder
           - Pipe frames: WebRTC → FFmpeg → RTSP
        5. Keep running in background
        6. Auto-refresh tokens every 50 mins
        
        Returns:
            bool: True if started successfully
        """
        if self.running:
            logger.warning("Bridge server already running")
            return True
        
        try:
            # Step 1: Authenticate with Google
            logger.info("=" * 60)
            logger.info("Step 1: Authenticating with Google...")
            logger.info("=" * 60)
            
            self.credentials = get_credentials()
            if not self.credentials:
                logger.error("❌ Failed to get credentials")
                return False
            
            logger.info("✅ Successfully authenticated with Google")
            
            # Step 2: Initialize SDM API and get cameras
            logger.info("=" * 60)
            logger.info("Step 2: Discovering cameras...")
            logger.info("=" * 60)
            
            self.sdm_api = SmartDeviceManagementAPI()
            cameras = self.sdm_api.get_cameras()
            
            if not cameras:
                logger.error("❌ No cameras found")
                return False
            
            logger.info(f"✅ Found {len(cameras)} camera(s)")
            
            # Step 3: Start MediaMTX RTSP server
            logger.info("=" * 60)
            logger.info("Step 3: Starting MediaMTX RTSP server...")
            logger.info("=" * 60)
            
            if not self._start_mediamtx():
                logger.warning("⚠️ Failed to start MediaMTX, continuing anyway...")
                logger.info("Please ensure MediaMTX is running manually")
            else:
                logger.info("✅ MediaMTX RTSP server started")
            
            # Wait a bit for MediaMTX to fully start
            time.sleep(2)
            
            # Step 4: Create bridges for each camera
            logger.info("=" * 60)
            logger.info("Step 4: Creating camera bridges...")
            logger.info("=" * 60)
            
            rtsp_base_url = f"rtsp://{Config.RTSP_HOST}:{Config.RTSP_PORT}"
            
            for camera in cameras:
                try:
                    bridge = CameraBridge(camera, self.sdm_api, rtsp_base_url)
                    self.bridges[bridge.device_id] = bridge
                    
                    # Start the bridge
                    if bridge.start():
                        logger.info(f"✅ Bridge started for {bridge.custom_name}")
                    else:
                        logger.error(f"❌ Failed to start bridge for {bridge.custom_name}")
                        
                except Exception as e:
                    logger.error(f"❌ Error creating bridge for camera: {e}")
            
            if not self.bridges:
                logger.error("❌ No bridges were created")
                return False
            
            running_bridges = sum(1 for b in self.bridges.values() if b.is_running)
            logger.info(f"✅ {running_bridges}/{len(self.bridges)} bridge(s) running")
            
            # Step 5: Start token refresh thread
            logger.info("=" * 60)
            logger.info("Step 5: Starting background services...")
            logger.info("=" * 60)
            
            self.running = True
            self._stop_event.clear()
            
            self.token_refresh_thread = threading.Thread(
                target=self._token_refresh_loop,
                daemon=True
            )
            self.token_refresh_thread.start()
            
            logger.info("✅ Token refresh service started")
            
            # Print summary
            self._print_summary()
            
            return True
            
        except Exception as e:
            logger.error(f"❌ Error starting bridge server: {e}")
            self.stop()
            return False
    
    def _start_mediamtx(self) -> bool:
        """
        Start MediaMTX RTSP server
        
        Returns:
            bool: True if started successfully
        """
        try:
            # Check if MediaMTX is already running
            if self._check_mediamtx_running():
                logger.info("MediaMTX already running")
                return True
            
            # Try to find MediaMTX executable
            mediamtx_paths = [
                'mediamtx',  # In PATH
                './mediamtx',  # Current directory
                '../mediamtx',  # Parent directory
                'C:\\mediamtx\\mediamtx.exe',  # Windows default
                '/usr/local/bin/mediamtx',  # Linux default
            ]
            
            mediamtx_cmd = None
            for path in mediamtx_paths:
                if os.path.exists(path) or path == 'mediamtx':
                    mediamtx_cmd = path
                    break
            
            if not mediamtx_cmd:
                logger.warning("MediaMTX executable not found")
                return False
            
            # Start MediaMTX process
            logger.info(f"Starting MediaMTX from: {mediamtx_cmd}")
            
            self.mediamtx_process = subprocess.Popen(
                [mediamtx_cmd],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                creationflags=subprocess.CREATE_NEW_PROCESS_GROUP if sys.platform == 'win32' else 0
            )
            
            # Wait a bit and check if it started
            time.sleep(2)
            
            if self.mediamtx_process.poll() is None:
                logger.info("MediaMTX process started")
                return True
            else:
                logger.error("MediaMTX process exited immediately")
                return False
                
        except Exception as e:
            logger.error(f"Error starting MediaMTX: {e}")
            return False
    
    def _check_mediamtx_running(self) -> bool:
        """Check if MediaMTX is already running"""
        try:
            import socket
            sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            result = sock.connect_ex(('localhost', Config.RTSP_PORT))
            sock.close()
            return result == 0
        except:
            return False
    
    def _token_refresh_loop(self):
        """Background thread to refresh tokens periodically"""
        logger.info("Token refresh loop started")
        
        while not self._stop_event.is_set() and self.running:
            # Wait for refresh interval (50 minutes)
            for _ in range(Config.TOKEN_REFRESH_INTERVAL):
                if self._stop_event.is_set():
                    break
                time.sleep(1)
            
            if self._stop_event.is_set():
                break
            
            # Refresh credentials
            logger.info("Refreshing credentials...")
            try:
                self.credentials = get_credentials()
                if self.credentials:
                    # Update SDM API with new credentials
                    self.sdm_api = SmartDeviceManagementAPI()
                    logger.info("✅ Credentials refreshed successfully")
                else:
                    logger.error("❌ Failed to refresh credentials")
            except Exception as e:
                logger.error(f"❌ Error refreshing credentials: {e}")
        
        logger.info("Token refresh loop stopped")
    
    def _print_summary(self):
        """Print server status summary"""
        logger.info("=" * 60)
        logger.info("BRIDGE SERVER STATUS")
        logger.info("=" * 60)
        
        for device_id, bridge in self.bridges.items():
            status = "🟢 RUNNING" if bridge.is_running else "🔴 STOPPED"
            logger.info(f"{status} {bridge.custom_name}")
            logger.info(f"  Device ID: {device_id}")
            logger.info(f"  RTSP URL: {bridge.rtsp_url}")
            logger.info(f"  Frames: {bridge.frame_count}")
        
        logger.info("=" * 60)
        logger.info(f"Total Bridges: {len(self.bridges)}")
        running_bridges = sum(1 for b in self.bridges.values() if b.is_running)
        logger.info(f"Running Bridges: {running_bridges}")
        logger.info("=" * 60)
        logger.info("Bridge server is running. Press Ctrl+C to stop.")
        logger.info("=" * 60)
    
    def stop(self):
        """Stop the bridge server"""
        if not self.running:
            return
        
        logger.info("Stopping bridge server...")
        
        self.running = False
        self._stop_event.set()
        
        # Stop all bridges
        for device_id, bridge in self.bridges.items():
            bridge.stop()
        
        # Stop token refresh thread
        if self.token_refresh_thread and self.token_refresh_thread.is_alive():
            self.token_refresh_thread.join(timeout=5)
        
        # Stop MediaMTX
        if self.mediamtx_process:
            try:
                self.mediamtx_process.terminate()
                self.mediamtx_process.wait(timeout=5)
                logger.info("MediaMTX stopped")
            except:
                self.mediamtx_process.kill()
        
        logger.info("✅ Bridge server stopped")
    
    def run_forever(self):
        """Run the server indefinitely"""
        if not self.start():
            logger.error("Failed to start bridge server")
            return
        
        try:
            # Keep the main thread alive
            while self.running:
                time.sleep(1)
                
                # Periodically print stats
                if int(time.time()) % 60 == 0:  # Every minute
                    self._print_stats()
                    
        except KeyboardInterrupt:
            logger.info("Keyboard interrupt received")
        finally:
            self.stop()
    
    def _print_stats(self):
        """Print periodic statistics"""
        logger.info("-" * 60)
        logger.info("PERIODIC STATS")
        for device_id, bridge in self.bridges.items():
            stats = bridge.get_stats()
            logger.info(f"{stats['camera_name']}: {stats['frame_count']} frames, "
                       f"{stats['fps']:.2f} FPS, uptime: {stats['uptime_seconds']:.0f}s")
        logger.info("-" * 60)


def main():
    """Main entry point"""
    logger.info("=" * 60)
    logger.info("NEST CAMERA TO RTSP BRIDGE")
    logger.info("=" * 60)
    
    # Create and start server
    server = BridgeServer()
    server.run_forever()


if __name__ == '__main__':
    main()
