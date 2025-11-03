import asyncio
import subprocess
import logging
import numpy as np
from typing import Optional, Dict
from av import VideoFrame
import cv2

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

class RTSPTranscoder:
    """Transcodes WebRTC video frames to RTSP stream using FFmpeg"""
    
    def __init__(self, camera_id: str, camera_name: str, rtsp_port: int = 8554):
        self.camera_id = camera_id
        self.camera_name = camera_name
        self.rtsp_port = rtsp_port
        self.rtsp_path = f"/camera_{camera_id}"
        self.rtsp_url = f"rtsp://localhost:{rtsp_port}{self.rtsp_path}"
        
        self.ffmpeg_process: Optional[subprocess.Popen] = None
        self.frame_count = 0
        self.is_running = False
        
        # Video parameters (will be set from first frame)
        self.width: Optional[int] = None
        self.height: Optional[int] = None
        self.fps = 30  # Default FPS
    
    def start(self, width: int = 1920, height: int = 1080, fps: int = 30):
        """
        Start FFmpeg process for RTSP streaming.
        
        Args:
            width: Video width
            height: Video height
            fps: Frames per second
        """
        self.width = width
        self.height = height
        self.fps = fps
        
        # FFmpeg command to receive rawvideo and output RTSP
        ffmpeg_cmd = [
            'ffmpeg',
            '-y',  # Overwrite output
            '-f', 'rawvideo',
            '-vcodec', 'rawvideo',
            '-pix_fmt', 'bgr24',
            '-s', f'{width}x{height}',
            '-r', str(fps),
            '-i', '-',  # Read from stdin
            '-c:v', 'libx264',
            '-preset', 'ultrafast',
            '-tune', 'zerolatency',
            '-g', str(fps * 2),  # Keyframe interval
            '-b:v', '2000k',  # Bitrate
            '-maxrate', '2000k',
            '-bufsize', '4000k',
            '-pix_fmt', 'yuv420p',
            '-f', 'rtsp',
            '-rtsp_transport', 'tcp',
            self.rtsp_url
        ]
        
        try:
            self.ffmpeg_process = subprocess.Popen(
                ffmpeg_cmd,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                bufsize=10**8
            )
            
            self.is_running = True
            logger.info(f"✅ FFmpeg started for {self.camera_name}")
            logger.info(f"📡 RTSP URL: {self.rtsp_url}")
            
        except Exception as e:
            logger.error(f"❌ Error starting FFmpeg for {self.camera_name}: {e}")
            self.is_running = False
    
    async def write_frame(self, frame: VideoFrame):
        """
        Write a video frame to FFmpeg stdin.
        
        Args:
            frame: VideoFrame from WebRTC
        """
        if not self.is_running or not self.ffmpeg_process:
            return
        
        try:
            # Convert frame to numpy array (BGR format for OpenCV/FFmpeg)
            img = frame.to_ndarray(format="bgr24")
            
            # Initialize dimensions from first frame
            if self.width is None or self.height is None:
                self.height, self.width = img.shape[:2]
                logger.info(f"📐 Frame size detected: {self.width}x{self.height}")
                self.start(self.width, self.height, self.fps)
                return
            
            # Resize if needed
            if img.shape[:2] != (self.height, self.width):
                img = cv2.resize(img, (self.width, self.height))
            
            # Write to FFmpeg stdin
            self.ffmpeg_process.stdin.write(img.tobytes())
            self.frame_count += 1
            
            # Log every 30 frames
            if self.frame_count % 30 == 0:
                logger.debug(f"📊 {self.camera_name}: {self.frame_count} frames transcoded")
            
        except BrokenPipeError:
            logger.error(f"❌ FFmpeg pipe broken for {self.camera_name}")
            self.is_running = False
        except Exception as e:
            logger.error(f"❌ Error writing frame for {self.camera_name}: {e}")
    
    def stop(self):
        """Stop FFmpeg process"""
        if self.ffmpeg_process:
            try:
                self.ffmpeg_process.stdin.close()
                self.ffmpeg_process.terminate()
                self.ffmpeg_process.wait(timeout=5)
                logger.info(f"⏹️ FFmpeg stopped for {self.camera_name}")
            except subprocess.TimeoutExpired:
                self.ffmpeg_process.kill()
                logger.warning(f"⚠️ FFmpeg killed (timeout) for {self.camera_name}")
            except Exception as e:
                logger.error(f"❌ Error stopping FFmpeg for {self.camera_name}: {e}")
            finally:
                self.ffmpeg_process = None
                self.is_running = False
    
    def get_stats(self) -> Dict:
        """Get transcoder statistics"""
        return {
            'camera_id': self.camera_id,
            'camera_name': self.camera_name,
            'rtsp_url': self.rtsp_url,
            'is_running': self.is_running,
            'frames_processed': self.frame_count,
            'resolution': f"{self.width}x{self.height}" if self.width and self.height else "unknown",
            'fps': self.fps
        }


class RTSPServerManager:
    """Manages RTSP server (using MediaMTX or rtsp-simple-server)"""
    
    def __init__(self, port: int = 8554):
        self.port = port
        self.server_process: Optional[subprocess.Popen] = None
        self.is_running = False
    
    def start_mediamtx(self):
        """
        Start MediaMTX RTSP server.
        Note: MediaMTX must be installed on the system.
        Download from: https://github.com/bluenviron/mediamtx/releases
        """
        try:
            # Check if MediaMTX is installed
            result = subprocess.run(['which', 'mediamtx'], capture_output=True)
            if result.returncode != 0:
                logger.error("❌ MediaMTX not found. Please install it first.")
                logger.info("📥 Download: https://github.com/bluenviron/mediamtx/releases")
                return False
            
            # Start MediaMTX
            self.server_process = subprocess.Popen(
                ['mediamtx'],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE
            )
            
            self.is_running = True
            logger.info(f"✅ MediaMTX RTSP server started on port {self.port}")
            logger.info(f"📡 Server endpoint: rtsp://localhost:{self.port}/camera_*")
            return True
            
        except Exception as e:
            logger.error(f"❌ Error starting MediaMTX: {e}")
            return False
    
    def start_docker_mediamtx(self):
        """
        Start MediaMTX using Docker.
        Easier alternative if Docker is available.
        """
        try:
            docker_cmd = [
                'docker', 'run', '-d',
                '--name', 'nest-mediamtx',
                '-p', f'{self.port}:8554',
                '-p', '8889:8889',
                '--restart', 'unless-stopped',
                'bluenviron/mediamtx:latest'
            ]
            
            result = subprocess.run(docker_cmd, capture_output=True, text=True)
            
            if result.returncode == 0:
                self.is_running = True
                logger.info(f"✅ MediaMTX Docker container started on port {self.port}")
                logger.info(f"📡 Server endpoint: rtsp://localhost:{self.port}/camera_*")
                return True
            else:
                logger.error(f"❌ Error starting MediaMTX Docker: {result.stderr}")
                return False
                
        except Exception as e:
            logger.error(f"❌ Error starting MediaMTX Docker: {e}")
            return False
    
    def stop(self):
        """Stop RTSP server"""
        if self.server_process:
            try:
                self.server_process.terminate()
                self.server_process.wait(timeout=5)
                logger.info("⏹️ RTSP server stopped")
            except subprocess.TimeoutExpired:
                self.server_process.kill()
                logger.warning("⚠️ RTSP server killed (timeout)")
            except Exception as e:
                logger.error(f"❌ Error stopping RTSP server: {e}")
            finally:
                self.server_process = None
                self.is_running = False
        
        # If using Docker
        try:
            subprocess.run(['docker', 'stop', 'nest-mediamtx'], capture_output=True)
            subprocess.run(['docker', 'rm', 'nest-mediamtx'], capture_output=True)
            logger.info("⏹️ MediaMTX Docker container stopped")
        except:
            pass
    
    def get_status(self) -> Dict:
        """Get server status"""
        return {
            'is_running': self.is_running,
            'port': self.port,
            'endpoint': f"rtsp://localhost:{self.port}/"
        }


# Test the transcoder
async def test_transcoder():
    """Test RTSP transcoder with synthetic frames"""
    
    print("🧪 Testing RTSP Transcoder...")
    print("="*60)
    
    # Create transcoder
    transcoder = RTSPTranscoder(
        camera_id="test_cam",
        camera_name="Test Camera",
        rtsp_port=8554
    )
    
    # Start with known dimensions
    transcoder.start(width=640, height=480, fps=30)
    
    print(f"✅ Transcoder initialized")
    print(f"📡 RTSP URL: {transcoder.rtsp_url}")
    print(f"\n💡 You can view this stream using:")
    print(f"   ffplay {transcoder.rtsp_url}")
    print(f"   OR")
    print(f"   vlc {transcoder.rtsp_url}")
    print("\n⏳ Generating test frames for 10 seconds...\n")
    
    try:
        # Generate synthetic frames
        for i in range(300):  # 10 seconds at 30fps
            # Create a test frame (BGR format)
            frame = np.zeros((480, 640, 3), dtype=np.uint8)
            
            # Add some visual content
            # Blue background with frame counter
            frame[:] = (200, 100, 50)  # BGR
            cv2.putText(
                frame, 
                f"Frame {i}", 
                (50, 240), 
                cv2.FONT_HERSHEY_SIMPLEX, 
                2, 
                (255, 255, 255), 
                3
            )
            
            # Simulate VideoFrame-like object
            class FakeVideoFrame:
                def to_ndarray(self, format="bgr24"):
                    return frame
            
            await transcoder.write_frame(FakeVideoFrame())
            await asyncio.sleep(1/30)  # 30 FPS
        
        print("\n✅ Test completed successfully!")
        print(f"📊 Stats: {transcoder.get_stats()}")
        
    except KeyboardInterrupt:
        print("\n⏹️ Test interrupted")
    finally:
        transcoder.stop()


if __name__ == "__main__":
    print("\n" + "="*60)
    print("RTSP TRANSCODER TEST")
    print("="*60 + "\n")
    print("⚠️  Prerequisites:")
    print("   1. FFmpeg must be installed")
    print("   2. MediaMTX or rtsp-simple-server must be running")
    print("   3. Port 8554 must be available\n")
    print("To start MediaMTX with Docker:")
    print("   docker run -p 8554:8554 -p 8889:8889 bluenviron/mediamtx\n")
    print("="*60 + "\n")
    
    asyncio.run(test_transcoder())