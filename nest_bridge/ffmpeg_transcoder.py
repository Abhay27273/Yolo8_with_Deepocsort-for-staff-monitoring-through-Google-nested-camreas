"""
FFmpeg Transcoder Module
Responsibility: Convert WebRTC frames → RTSP
Takes numpy frames from WebRTC and streams them to RTSP via FFmpeg
"""

import subprocess
import numpy as np
import logging
from typing import Optional
import threading
import time

logger = logging.getLogger(__name__)


class FFmpegTranscoder:
    """Takes numpy frames and streams to RTSP via FFmpeg"""
    
    def __init__(self, camera_id: str, rtsp_url: str, width: int = 640, height: int = 480, fps: int = 30):
        """
        Initialize FFmpeg transcoder
        
        Args:
            camera_id: Unique identifier for the camera
            rtsp_url: RTSP URL to stream to (e.g., rtsp://localhost:8554/camera1)
            width: Frame width in pixels
            height: Frame height in pixels
            fps: Frames per second
        """
        self.camera_id = camera_id
        self.rtsp_url = rtsp_url
        self.width = width
        self.height = height
        self.fps = fps
        
        self.process: Optional[subprocess.Popen] = None
        self.running = False
        self.frame_count = 0
        self.last_frame_time = None
        
        # Thread lock for writing frames
        self.lock = threading.Lock()
        
        logger.info(f"Initialized FFmpegTranscoder for camera {camera_id}")
        logger.info(f"Target RTSP URL: {rtsp_url}")
        logger.info(f"Resolution: {width}x{height} @ {fps}fps")
    
    def start(self) -> bool:
        """
        Start the FFmpeg process
        
        Returns:
            bool: True if started successfully, False otherwise
        """
        if self.running:
            logger.warning(f"FFmpeg process already running for camera {self.camera_id}")
            return True
        
        try:
            # FFmpeg command to read raw video from stdin and output to RTSP
            command = [
                'ffmpeg',
                '-y',  # Overwrite output files
                '-f', 'rawvideo',  # Input format
                '-vcodec', 'rawvideo',
                '-pix_fmt', 'bgr24',  # Pixel format (OpenCV uses BGR)
                '-s', f'{self.width}x{self.height}',  # Frame size
                '-r', str(self.fps),  # Frame rate
                '-i', '-',  # Input from stdin
                '-c:v', 'libx264',  # Video codec
                '-preset', 'ultrafast',  # Encoding speed (ultrafast, superfast, veryfast, faster, fast, medium, slow, slower, veryslow)
                '-tune', 'zerolatency',  # Optimize for low latency
                '-pix_fmt', 'yuv420p',  # Output pixel format
                '-g', str(self.fps * 2),  # GOP size (keyframe interval)
                '-b:v', '2000k',  # Video bitrate
                '-maxrate', '2000k',
                '-bufsize', '4000k',
                '-f', 'rtsp',  # Output format
                '-rtsp_transport', 'tcp',  # Use TCP for RTSP
                self.rtsp_url
            ]
            
            logger.info(f"Starting FFmpeg process for camera {self.camera_id}")
            logger.debug(f"FFmpeg command: {' '.join(command)}")
            
            # Start FFmpeg process
            self.process = subprocess.Popen(
                command,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                bufsize=10**8
            )
            
            self.running = True
            self.frame_count = 0
            self.last_frame_time = time.time()
            
            logger.info(f"FFmpeg process started successfully for camera {self.camera_id}")
            return True
            
        except FileNotFoundError:
            logger.error("FFmpeg not found. Please install FFmpeg and add it to PATH")
            return False
        except Exception as e:
            logger.error(f"Failed to start FFmpeg process: {e}")
            return False
    
    def write_frame(self, frame_np: np.ndarray) -> bool:
        """
        Write a frame to FFmpeg stdin
        
        Args:
            frame_np: Numpy array representing the frame (BGR format)
            
        Returns:
            bool: True if frame was written successfully, False otherwise
        """
        if not self.running or self.process is None:
            logger.warning(f"FFmpeg process not running for camera {self.camera_id}")
            return False
        
        try:
            with self.lock:
                # Check if process is still alive
                if self.process.poll() is not None:
                    logger.error(f"FFmpeg process died for camera {self.camera_id}")
                    self.running = False
                    return False
                
                # Resize frame if necessary
                if frame_np.shape[0] != self.height or frame_np.shape[1] != self.width:
                    import cv2
                    frame_np = cv2.resize(frame_np, (self.width, self.height))
                
                # Ensure frame is in BGR format
                if len(frame_np.shape) != 3 or frame_np.shape[2] != 3:
                    logger.error(f"Invalid frame format: {frame_np.shape}")
                    return False
                
                # Write frame to stdin
                self.process.stdin.write(frame_np.tobytes())
                self.process.stdin.flush()
                
                self.frame_count += 1
                
                # Log FPS every 30 frames
                if self.frame_count % 30 == 0:
                    current_time = time.time()
                    if self.last_frame_time:
                        elapsed = current_time - self.last_frame_time
                        actual_fps = 30 / elapsed
                        logger.debug(f"Camera {self.camera_id}: Frame {self.frame_count}, FPS: {actual_fps:.2f}")
                    self.last_frame_time = current_time
                
                return True
                
        except BrokenPipeError:
            logger.error(f"Broken pipe error for camera {self.camera_id}")
            self.running = False
            return False
        except Exception as e:
            logger.error(f"Error writing frame for camera {self.camera_id}: {e}")
            return False
    
    def stop(self):
        """Stop the FFmpeg process"""
        if not self.running:
            logger.info(f"FFmpeg process not running for camera {self.camera_id}")
            return
        
        logger.info(f"Stopping FFmpeg process for camera {self.camera_id}")
        
        try:
            with self.lock:
                if self.process and self.process.stdin:
                    self.process.stdin.close()
                
                if self.process:
                    # Wait for process to terminate
                    try:
                        self.process.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        logger.warning(f"FFmpeg process did not terminate gracefully, killing it")
                        self.process.kill()
                        self.process.wait()
                    
                    # Log any stderr output
                    if self.process.stderr:
                        stderr_output = self.process.stderr.read().decode('utf-8', errors='ignore')
                        if stderr_output:
                            logger.debug(f"FFmpeg stderr for camera {self.camera_id}:\n{stderr_output}")
                
                self.running = False
                self.process = None
                
                logger.info(f"FFmpeg process stopped for camera {self.camera_id}. Total frames: {self.frame_count}")
                
        except Exception as e:
            logger.error(f"Error stopping FFmpeg process for camera {self.camera_id}: {e}")
    
    def is_running(self) -> bool:
        """
        Check if the FFmpeg process is running
        
        Returns:
            bool: True if running, False otherwise
        """
        if not self.running or self.process is None:
            return False
        
        # Check if process is still alive
        if self.process.poll() is not None:
            self.running = False
            return False
        
        return True
    
    def get_stats(self) -> dict:
        """
        Get transcoder statistics
        
        Returns:
            dict: Statistics including frame count, running status, etc.
        """
        return {
            'camera_id': self.camera_id,
            'rtsp_url': self.rtsp_url,
            'running': self.is_running(),
            'frame_count': self.frame_count,
            'width': self.width,
            'height': self.height,
            'fps': self.fps
        }
    
    def __enter__(self):
        """Context manager entry"""
        self.start()
        return self
    
    def __exit__(self, exc_type, exc_val, exc_tb):
        """Context manager exit"""
        self.stop()
    
    def __del__(self):
        """Destructor to ensure cleanup"""
        if self.running:
            self.stop()


# Example usage
if __name__ == "__main__":
    # Configure logging
    logging.basicConfig(
        level=logging.DEBUG,
        format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
    )
    
    # Example: Create a transcoder and send test frames
    import cv2
    
    transcoder = FFmpegTranscoder(
        camera_id="test_camera",
        rtsp_url="rtsp://localhost:8554/test",
        width=640,
        height=480,
        fps=30
    )
    
    if transcoder.start():
        print("Transcoder started successfully")
        
        # Generate some test frames (colored frames)
        try:
            for i in range(100):
                # Create a test frame (gradient)
                frame = np.zeros((480, 640, 3), dtype=np.uint8)
                frame[:, :, 0] = (i * 2) % 256  # Blue channel
                frame[:, :, 1] = (i * 3) % 256  # Green channel
                frame[:, :, 2] = (i * 5) % 256  # Red channel
                
                if not transcoder.write_frame(frame):
                    print("Failed to write frame")
                    break
                
                time.sleep(1/30)  # Simulate 30 FPS
                
        except KeyboardInterrupt:
            print("Interrupted by user")
        finally:
            transcoder.stop()
            print(f"Stats: {transcoder.get_stats()}")
    else:
        print("Failed to start transcoder")
