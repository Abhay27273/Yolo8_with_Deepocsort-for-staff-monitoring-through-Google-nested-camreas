"""
Nest Bridge - Quick Start Examples
"""

# ============================================================================
# Example 1: Basic Usage - Start Bridge Server
# ============================================================================

from nest_bridge.bridge_server import BridgeServer

# Create and start the bridge server
server = BridgeServer()
server.run_forever()  # Runs until Ctrl+C


# ============================================================================
# Example 2: Programmatic Control
# ============================================================================

from nest_bridge.bridge_server import BridgeServer
import time

# Create server
server = BridgeServer()

# Start the server
if server.start():
    print("Bridge server started successfully!")
    
    # Run for a specific duration
    try:
        time.sleep(3600)  # Run for 1 hour
    except KeyboardInterrupt:
        print("Stopping...")
    finally:
        server.stop()
else:
    print("Failed to start bridge server")


# ============================================================================
# Example 3: Monitor Statistics
# ============================================================================

from nest_bridge.bridge_server import BridgeServer
import time

server = BridgeServer()

if server.start():
    try:
        while True:
            # Print stats every 30 seconds
            time.sleep(30)
            
            print("\n" + "="*60)
            print("CAMERA STATISTICS")
            print("="*60)
            
            for device_id, bridge in server.bridges.items():
                stats = bridge.get_stats()
                
                print(f"\nCamera: {stats['camera_name']}")
                print(f"  Status: {'🟢 Running' if stats['is_running'] else '🔴 Stopped'}")
                print(f"  RTSP URL: {stats['rtsp_url']}")
                print(f"  Frames: {stats['frame_count']}")
                print(f"  FPS: {stats['fps']:.2f}")
                print(f"  Uptime: {stats['uptime_seconds']:.0f}s")
                print(f"  WebRTC: {'✅ Connected' if stats['webrtc_connected'] else '❌ Disconnected'}")
                print(f"  FFmpeg: {'✅ Running' if stats['ffmpeg_running'] else '❌ Stopped'}")
                
    except KeyboardInterrupt:
        pass
    finally:
        server.stop()


# ============================================================================
# Example 4: Custom FFmpeg Transcoder
# ============================================================================

from nest_bridge.ffmpeg_transcoder import FFmpegTranscoder
import numpy as np
import time

# Create transcoder with custom settings
transcoder = FFmpegTranscoder(
    camera_id="my_camera",
    rtsp_url="rtsp://localhost:8554/my_stream",
    width=1280,
    height=720,
    fps=30
)

# Start transcoding
if transcoder.start():
    print("Transcoder started!")
    
    # Send some test frames
    for i in range(300):  # 10 seconds at 30fps
        # Create a test frame (gradient pattern)
        frame = np.zeros((720, 1280, 3), dtype=np.uint8)
        frame[:, :, 0] = (i * 2) % 256  # Blue
        frame[:, :, 1] = (i * 3) % 256  # Green
        frame[:, :, 2] = (i * 5) % 256  # Red
        
        transcoder.write_frame(frame)
        time.sleep(1/30)  # 30 FPS
    
    # Get stats
    print(transcoder.get_stats())
    
    # Stop transcoder
    transcoder.stop()


# ============================================================================
# Example 5: Context Manager Usage
# ============================================================================

from nest_bridge.ffmpeg_transcoder import FFmpegTranscoder
import cv2

# Use context manager for automatic cleanup
with FFmpegTranscoder("camera1", "rtsp://localhost:8554/test") as transcoder:
    # Open a video file or camera
    cap = cv2.VideoCapture(0)  # Use webcam
    
    while True:
        ret, frame = cap.read()
        if not ret:
            break
        
        # Send frame to RTSP
        if not transcoder.write_frame(frame):
            break
    
    cap.release()
# Transcoder automatically stopped


# ============================================================================
# Example 6: Handle Individual Camera Bridge
# ============================================================================

from nest_bridge.bridge_server import CameraBridge
from nest_bridge.sdm_api import SmartDeviceManagementAPI

# Initialize API
sdm_api = SmartDeviceManagementAPI()

# Get cameras
cameras = sdm_api.get_cameras()

if cameras:
    # Create bridge for first camera
    camera_info = cameras[0]
    bridge = CameraBridge(
        device_info=camera_info,
        sdm_api=sdm_api,
        rtsp_base_url="rtsp://localhost:8554"
    )
    
    # Start bridge
    if bridge.start():
        print(f"Bridge started for {bridge.custom_name}")
        print(f"RTSP URL: {bridge.rtsp_url}")
        
        # Let it run
        try:
            input("Press Enter to stop...")
        except KeyboardInterrupt:
            pass
        
        # Stop bridge
        bridge.stop()


# ============================================================================
# Example 7: Authentication Only
# ============================================================================

from nest_bridge.google_auth import get_credentials

# Get credentials (will open browser if needed)
credentials = get_credentials()

if credentials:
    print("Successfully authenticated!")
    print(f"Token: {credentials.token[:20]}...")
    print(f"Expires: {credentials.expiry}")
else:
    print("Authentication failed")


# ============================================================================
# Example 8: Discover Cameras Only
# ============================================================================

from nest_bridge.sdm_api import SmartDeviceManagementAPI

# Initialize API
api = SmartDeviceManagementAPI()

# Get all cameras
cameras = api.get_cameras()

print(f"Found {len(cameras)} camera(s):\n")

for camera in cameras:
    name = camera.get('name', 'Unknown')
    traits = camera.get('traits', {})
    
    # Get custom name
    info = traits.get('sdm.devices.traits.Info', {})
    custom_name = info.get('customName', 'N/A')
    
    print(f"Camera: {custom_name}")
    print(f"  Device Name: {name}")
    print(f"  Type: {camera.get('type', 'Unknown')}")
    print()


# ============================================================================
# Example 9: WebRTC Streamer Standalone
# ============================================================================

from nest_bridge.webrtc_client import WebRtcStreamer
from nest_bridge.sdm_api import SmartDeviceManagementAPI
import cv2

# Get API and cameras
api = SmartDeviceManagementAPI()
cameras = api.get_cameras()

if cameras:
    camera = cameras[0]
    device_name = camera['name']
    
    # Create WebRTC streamer
    streamer = WebRtcStreamer(api, device_name)
    
    # Start streaming
    if streamer.start():
        print("WebRTC connected!")
        
        # Display frames in OpenCV window
        while True:
            frame = streamer.get_latest_frame()
            
            if frame is not None:
                cv2.imshow('Nest Camera', frame)
                
                if cv2.waitKey(1) & 0xFF == ord('q'):
                    break
        
        cv2.destroyAllWindows()
        streamer.stop()


# ============================================================================
# Example 10: Error Handling and Retry Logic
# ============================================================================

from nest_bridge.bridge_server import BridgeServer
import time
import logging

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

def start_with_retry(max_retries=3, retry_delay=10):
    """Start bridge server with retry logic"""
    
    for attempt in range(max_retries):
        logger.info(f"Starting bridge server (attempt {attempt + 1}/{max_retries})...")
        
        server = BridgeServer()
        
        if server.start():
            logger.info("✅ Bridge server started successfully!")
            return server
        else:
            logger.error(f"❌ Failed to start bridge server (attempt {attempt + 1})")
            
            if attempt < max_retries - 1:
                logger.info(f"Retrying in {retry_delay} seconds...")
                time.sleep(retry_delay)
            else:
                logger.error("❌ All retry attempts failed")
                return None
    
    return None

# Use it
server = start_with_retry(max_retries=3, retry_delay=10)

if server:
    try:
        server.run_forever()
    finally:
        server.stop()
else:
    print("Failed to start server after multiple attempts")
