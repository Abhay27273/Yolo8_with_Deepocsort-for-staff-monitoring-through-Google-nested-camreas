#!/usr/bin/env python3
"""
Google Nest to RTSP Bridge
Converts Google Nest camera WebRTC streams to RTSP for AI processing
"""

import asyncio
import signal
import logging
import sys
from typing import Dict
from datetime import datetime

from config import Config
from nest_bridge.google_auth import get_credentials
from nest_bridge.stream_manager import StreamManager
from nest_bridge.rtsp_transcoder import RTSPTranscoder, RTSPServerManager
from nest_bridge.sdm_api import SmartDeviceManagementAPI  # Import the SDM API

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

class NestBridge:
    """Main bridge orchestrator"""
    
    def __init__(self):
        self.stream_manager: StreamManager = None
        self.rtsp_server: RTSPServerManager = None
        self.transcoders: Dict[str, RTSPTranscoder] = {}
        self.running = False
    
    async def initialize(self):
        """Initialize all components"""
        try:
            logger.info("🚀 Initializing Nest Bridge...")
            
            # Validate configuration
            Config.validate()
            
            # Initialize authentication
            logger.info("🔐 Initializing authentication...")
            creds = get_credentials()
            
            # Start RTSP server
            logger.info("📡 Starting RTSP server...")
            self.rtsp_server = RTSPServerManager(port=Config.RTSP_PORT)
            
            # Try Docker first, fallback to local
            if not self.rtsp_server.start_docker_mediamtx():
                logger.info("📡 Trying local MediaMTX...")
                if not self.rtsp_server.start_mediamtx():
                    raise Exception("Failed to start RTSP server. Please install MediaMTX or run Docker.")
            
            # Initialize stream manager
            logger.info("🎥 Initializing stream manager...")
            self.stream_manager = StreamManager(creds)
            await self.stream_manager.initialize()
            
            # Create transcoders for each camera
            logger.info("🔧 Setting up transcoders...")
            for device_id, stream in self.stream_manager.streams.items():
                transcoder = RTSPTranscoder(
                    camera_id=device_id,
                    camera_name=stream.custom_name,
                    rtsp_port=Config.RTSP_PORT
                )
                self.transcoders[device_id] = transcoder
                
                # Set frame callback to pipe to transcoder
                if stream.webrtc_client:
                    stream.webrtc_client.set_frame_callback(
                        self._create_frame_callback(device_id)
                    )
            
            logger.info("✅ Bridge initialized successfully!")
            
        except Exception as e:
            logger.error(f"❌ Initialization failed: {e}")
            raise
    
    def _create_frame_callback(self, device_id: str):
        """Create frame callback for a specific camera"""
        async def callback(frame, cam_id):
            if device_id in self.transcoders:
                await self.transcoders[device_id].write_frame(frame)
        return callback
    
    async def start(self):
        """Start the bridge"""
        try:
            self.running = True
            
            # Start all streams
            logger.info("🎬 Starting camera streams...")
            await self.stream_manager.start_all_streams()
            
            # Start background tasks
            logger.info("🔄 Starting background tasks...")
            asyncio.create_task(self.stream_manager.token_refresh_loop())
            asyncio.create_task(self.stream_manager.health_check_loop())
            asyncio.create_task(self._status_loop())
            
            logger.info("✅ Bridge is running!")
            self.print_info()
            
            # Keep running
            while self.running:
                await asyncio.sleep(1)
                
        except Exception as e:
            logger.error(f"❌ Error in bridge: {e}")
            await self.shutdown()
    
    async def _status_loop(self):
        """Periodically print status"""
        while self.running:
            await asyncio.sleep(60)  # Every minute
            self.print_status()
    
    def print_info(self):
        """Print bridge information"""
        print("\n" + "="*70)
        print("🎥 NEST BRIDGE - OPERATIONAL")
        print("="*70)
        print(f"📅 Started: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
        print(f"📡 RTSP Server: rtsp://localhost:{Config.RTSP_PORT}/")
        print(f"🎥 Cameras: {len(self.stream_manager.streams)}")
        print("-"*70)
        
        for device_id, stream in self.stream_manager.streams.items():
            transcoder = self.transcoders.get(device_id)
            if transcoder:
                print(f"\n📹 {stream.custom_name}")
                print(f"   ID: {device_id}")
                print(f"   RTSP: {transcoder.rtsp_url}")
                print(f"   Status: {stream.status}")
        
        print("\n" + "="*70)
        print("💡 To view streams:")
        print("   ffplay rtsp://localhost:8554/camera_<ID>")
        print("   vlc rtsp://localhost:8554/camera_<ID>")
        print("\n💡 To use with your AI system:")
        print("   Edit camera URLs to: rtsp://localhost:8554/camera_<ID>")
        print("="*70 + "\n")
    
    def print_status(self):
        """Print current status"""
        print("\n" + "="*70)
        print(f"📊 STATUS UPDATE - {datetime.now().strftime('%H:%M:%S')}")
        print("="*70)
        
        for device_id, stream in self.stream_manager.streams.items():
            transcoder = self.transcoders.get(device_id)
            stats = transcoder.get_stats() if transcoder else {}
            
            status_emoji = {
                'connected': '✅',
                'connecting': '🔄',
                'reconnecting': '🔄',
                'stopped': '⏹️',
                'failed': '❌',
                'error': '❌'
            }.get(stream.status, '❓')
            
            print(f"{status_emoji} {stream.custom_name}")
            print(f"   Status: {stream.status}")
            print(f"   Frames: {stats.get('frames_processed', 0)}")
            print(f"   Resolution: {stats.get('resolution', 'unknown')}")
        
        print("="*70 + "\n")
    
    async def shutdown(self):
        """Shutdown the bridge"""
        logger.info("⏹️ Shutting down bridge...")
        self.running = False
        
        # Stop all streams
        if self.stream_manager:
            await self.stream_manager.stop_all_streams()
        
        # Stop transcoders
        for transcoder in self.transcoders.values():
            transcoder.stop()
        
        # Stop RTSP server
        if self.rtsp_server:
            self.rtsp_server.stop()
        
        logger.info("✅ Bridge shut down successfully")
    
    def setup_signal_handlers(self):
        """Setup signal handlers for graceful shutdown"""
        def signal_handler(sig, frame):
            logger.info("\n⏹️ Received shutdown signal")
            asyncio.create_task(self.shutdown())
        
        signal.signal(signal.SIGINT, signal_handler)
        signal.signal(signal.SIGTERM, signal_handler)

    def discover_devices(self):
        """
        Discover available Nest cameras and return a dict of {camera_name: device_id}
        """
        sdm_api = SmartDeviceManagementAPI()
        cameras = sdm_api.get_cameras()
        devices = {}
        for cam in cameras:
            cam_name = cam.get("traits", {}).get("sdm.devices.traits.Info", {}).get("customName", "Unnamed Camera")
            device_id = cam["name"]
            devices[cam_name] = device_id
        return devices


async def main():
    """Main entry point"""
    
    # Print banner
    print("\n" + "="*70)
    print("🎥 GOOGLE NEST TO RTSP BRIDGE")
    print("="*70)
    print("Converting Nest camera WebRTC streams to RTSP for AI processing")
    print("="*70 + "\n")
    
    # Create and run bridge
    bridge = NestBridge()
    bridge.setup_signal_handlers()
    
    try:
        # Initialize
        await bridge.initialize()
        
        # Start
        await bridge.start()
        
    except KeyboardInterrupt:
        logger.info("\n⏹️ Interrupted by user")
    except Exception as e:
        logger.error(f"❌ Fatal error: {e}")
        import traceback
        traceback.print_exc()
    finally:
        await bridge.shutdown()
        sys.exit(0)


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("\n👋 Goodbye!")
        sys.exit(0)