import asyncio
import logging
from typing import Dict, List, Optional
from datetime import datetime, timedelta
from nest_bridge.sdm_api import SmartDeviceManagementAPI
from nest_bridge.google_auth import get_credentials
from nest_bridge.webrtc_client import WebRtcStreamer

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


class CameraStream:
    """Represents a single camera stream"""
    
    def __init__(self, device_info: Dict):
        self.device_name = device_info['name']
        self.device_id = self._extract_device_id(device_info['name'])
        self.custom_name = self._get_custom_name(device_info)
        self.device_type = device_info.get('type', 'Unknown')
        self.webrtc_client: Optional[NestWebRTCClient] = None
        self.media_session_id: Optional[str] = None
        self.last_reconnect: Optional[datetime] = None
        self.reconnect_attempts = 0
        self.status = "initialized"
    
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
    
    def get_info(self) -> Dict:
        """Get stream information"""
        return {
            'device_id': self.device_id,
            'custom_name': self.custom_name,
            'device_name': self.device_name,
            'status': self.status,
            'reconnect_attempts': self.reconnect_attempts,
            'is_connected': self.webrtc_client.is_connected if self.webrtc_client else False
        }


class StreamManager:
    """Manages multiple camera streams"""
    
    def __init__(self, credentials):
        self.credentials = credentials
        self.sdm_api = SmartDeviceManagementAPI()  # Will use credentials internally
        self.streams: Dict[str, CameraStream] = {}
        self.token_refresh_task: Optional[asyncio.Task] = None
        self.health_check_task: Optional[asyncio.Task] = None
        self.running = False
    
    async def initialize(self):
        """Initialize stream manager and discover cameras"""
        logger.info("🔍 Discovering cameras...")
        
        # Get all cameras
        cameras = self.sdm_api.get_cameras()
        
        if not cameras:
            logger.warning("⚠️ No cameras found!")
            return
        
        # Create stream objects
        for camera in cameras:
            stream = CameraStream(camera)
            self.streams[stream.device_id] = stream
            logger.info(f"✅ Discovered: {stream.custom_name} ({stream.device_id})")
        
        logger.info(f"✅ Initialized {len(self.streams)} camera stream(s)")
    
    async def start_stream(self, device_id: str) -> bool:
        """
        Start streaming from a specific camera.
        
        Args:
            device_id: Camera device ID
        
        Returns:
            bool: True if stream started successfully
        """
        if device_id not in self.streams:
            logger.error(f"❌ Camera {device_id} not found")
            return False
        
        stream = self.streams[device_id]
        stream.status = "connecting"
        
        try:
            # Instantiate WebRTC client before generating offer
            stream.webrtc_client = NestWebRTCClient(stream.custom_name, stream.device_id)
            # Generate WebRTC offer
            logger.info(f"🔧 Generating WebRTC offer for {stream.custom_name}...")
            offer_sdp = await stream.webrtc_client.create_offer()

            # Request WebRTC stream from Google
            logger.info(f"📡 Requesting stream from Google for {stream.custom_name}...")
            # FIX: Use the updated function name 'start_webrtc_stream'
            result = self.sdm_api.start_webrtc_stream(stream.device_name, offer_sdp)

            if not result:
                logger.error(f"❌ Failed to generate stream for {stream.custom_name}")
                stream.status = "failed"
                return False

            answer_sdp = result.get('answerSdp')
            media_session_id = result.get('mediaSessionId')

            if not answer_sdp or not media_session_id:
                logger.error(f"❌ Invalid response from Google for {stream.custom_name}")
                stream.status = "failed"
                return False

            stream.media_session_id = media_session_id

            # Connect
            logger.info(f"🔌 Establishing WebRTC connection for {stream.custom_name}...")
            await stream.webrtc_client.set_remote_answer(answer_sdp)

            stream.status = "connected"
            stream.last_reconnect = datetime.now()
            stream.reconnect_attempts = 0
            
            logger.info(f"✅ Stream started: {stream.custom_name}")
            return True
            
        except Exception as e:
            logger.error(f"❌ Error starting stream for {stream.custom_name}: {e}")
            stream.status = "error"
            stream.reconnect_attempts += 1
            return False
    
    async def stop_stream(self, device_id: str) -> bool:
        """Stop streaming from a specific camera"""
        if device_id not in self.streams:
            return False
        
        stream = self.streams[device_id]
        
        try:
            # Close WebRTC connection
            if stream.webrtc_client:
                await stream.webrtc_client.close()
            
            # Stop stream on Google's side
            if stream.media_session_id:
                self.sdm_api.stop_stream(stream.device_name, stream.media_session_id)
            
            stream.status = "stopped"
            logger.info(f"⏹️ Stream stopped: {stream.custom_name}")
            return True
            
        except Exception as e:
            logger.error(f"❌ Error stopping stream for {stream.custom_name}: {e}")
            return False
    
    async def start_all_streams(self):
        """Start all camera streams"""
        logger.info(f"🚀 Starting all {len(self.streams)} camera streams...")
        
        tasks = []
        for device_id in self.streams.keys():
            tasks.append(self.start_stream(device_id))
        
        results = await asyncio.gather(*tasks, return_exceptions=True)
        
        successful = sum(1 for r in results if r is True)
        logger.info(f"✅ Started {successful}/{len(self.streams)} streams")
    
    async def stop_all_streams(self):
        """Stop all camera streams"""
        logger.info("⏹️ Stopping all streams...")
        
        tasks = []
        for device_id in self.streams.keys():
            tasks.append(self.stop_stream(device_id))
        
        await asyncio.gather(*tasks, return_exceptions=True)
        logger.info("✅ All streams stopped")
    
    async def health_check_loop(self):
        """Periodically check stream health and reconnect if needed"""
        while self.running:
            try:
                await asyncio.sleep(30)  # Check every 30 seconds
                
                for device_id, stream in self.streams.items():
                    if stream.status == "connected":
                        # Check if connection is still alive
                        if stream.webrtc_client and not stream.webrtc_client.is_connected:
                            logger.warning(f"⚠️ Stream disconnected: {stream.custom_name}")
                            stream.status = "reconnecting"
                            
                            # Attempt reconnect (max 3 times)
                            if stream.reconnect_attempts < 3:
                                logger.info(f"🔄 Reconnecting {stream.custom_name}...")
                                await self.stop_stream(device_id)
                                await asyncio.sleep(5)
                                await self.start_stream(device_id)
                            else:
                                logger.error(f"❌ Max reconnect attempts reached for {stream.custom_name}")
                                stream.status = "failed"
                
            except Exception as e:
                logger.error(f"❌ Error in health check: {e}")
    
    async def token_refresh_loop(self):
        """Periodically refresh OAuth token"""
        while self.running:
            try:
                # Wait 50 minutes
                await asyncio.sleep(3000)
                
                logger.info("🔄 Refreshing OAuth token...")
                # Re-fetch credentials (which handles refresh internally)
                self.credentials = get_credentials()
                logger.info("✅ Token refreshed")
                
            except Exception as e:
                logger.error(f"❌ Error refreshing token: {e}")
    
    async def run(self):
        """Run the stream manager"""
        self.running = True
        
        # Initialize
        await self.initialize()
        
        # Start background tasks
        self.token_refresh_task = asyncio.create_task(self.token_refresh_loop())
        self.health_check_task = asyncio.create_task(self.health_check_loop())
        
        # Start all streams
        await self.start_all_streams()
        
        logger.info("✅ Stream manager running")
        
        try:
            # Keep running
            while self.running:
                await asyncio.sleep(1)
        except KeyboardInterrupt:
            logger.info("⏹️ Shutting down...")
        finally:
            await self.shutdown()
    
    def get_status(self) -> Dict:
        """Get status of all streams"""
        return {
            'total_streams': len(self.streams),
            'streams': [stream.get_info() for stream in self.streams.values()]
        }
    
    def print_status(self):
        """Print formatted status"""
        status = self.get_status()
        
        print("\n" + "="*70)
        print(f"📊 STREAM MANAGER STATUS - {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
        print("="*70)
        print(f"Total Cameras: {status['total_streams']}")
        print("-"*70)
        
        for stream in status['streams']:
            status_emoji = {
                'connected': '✅',
                'connecting': '🔄',
                'reconnecting': '🔄',
                'stopped': '⏹️',
                'failed': '❌',
                'initialized': '⚪'
            }.get(stream['status'], '❓')
            
            print(f"{status_emoji} {stream['custom_name']}")
            print(f"   ID: {stream['device_id']}")
            print(f"   Status: {stream['status']}")
            print(f"   Connected: {stream['is_connected']}")
            print(f"   Reconnect attempts: {stream['reconnect_attempts']}")
            print()
        
        print("="*70 + "\n")


# Test the stream manager
async def test_stream_manager():
    """Test stream manager initialization"""
    from config import Config
    
    try:
        Config.validate()
        
        # Initialize
        logger.info("🔐 Initializing authentication...")
        credentials = get_credentials()
        if not credentials:
            raise RuntimeError("Authentication failed")
        token = credentials.token
        logger.info(f"✅ Authenticated (token: {token[:20]}...)")
        
        manager = StreamManager(credentials)
        
        # Initialize and discover cameras
        await manager.initialize()
        
        # Print status
        manager.print_status()
        
        print("\n✅ Stream manager test complete")
        print("⏳ To start streams, call: await manager.start_all_streams()")
        
    except Exception as e:
        print(f"\n❌ Error: {e}")


if __name__ == "__main__":
    asyncio.run(test_stream_manager())
