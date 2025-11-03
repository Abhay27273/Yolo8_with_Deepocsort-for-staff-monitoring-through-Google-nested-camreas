import asyncio
import logging
import threading
import time
import cv2
from typing import Optional, Any
import numpy as np
from aiortc import (
    RTCPeerConnection, RTCSessionDescription,
    RTCConfiguration, RTCIceServer,
)
from aiortc.mediastreams import MediaStreamError
from av import VideoFrame

# Try to import PLI support - may not be available in all aiortc versions
try:
    from aiortc.rtcp import RtcpPsfbPacket
    PLI_AVAILABLE = True
except ImportError:
    PLI_AVAILABLE = False
    logger = logging.getLogger("WebRtcStreamer")
    logger.warning("PLI packet support not available in this aiortc version")

# Set log level to INFO by default
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("WebRtcStreamer")
logger.setLevel(logging.INFO)

class WebRtcStreamer:
    """
    Handles WebRTC connection to a single Nest camera.
    
    This class runs all asynchronous WebRTC logic in a dedicated background thread 
    to prevent blocking the main (synchronous) application thread (e.g., a GUI).
    """

    def __init__(self, sdm_api: Any, device_name: str):
        self.sdm_api = sdm_api
        self.device_name = device_name
        
        # --- Async and Threading Components ---
        self._thread: Optional[threading.Thread] = None
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._negotiation_done = threading.Event() 
        self._connection_established = threading.Event()  # NEW: Signal when fully connected
        self._negotiation_result: Optional[str] = None
        self._negotiation_error: Optional[Exception] = None
        
        # WebRTC state
        self.pc: Optional[RTCPeerConnection] = None
        self.media_session_id: Optional[str] = None
        self.is_connected = False
        self._frame_queue = asyncio.Queue(maxsize=1) 
        self._process_task: Optional[asyncio.Task] = None
        self.frame_count = 0
        self._pli_task: Optional[asyncio.Task] = None

    def _run_in_thread(self):
        """Method executed by the background thread to initialize and run the dedicated asyncio event loop."""
        try:
            # Set up the new event loop for this thread
            self._loop = asyncio.new_event_loop()
            asyncio.set_event_loop(self._loop)
            
            logger.info(f"Asyncio event loop started in background thread for {self.device_name}.")
            
            # Run the main asynchronous negotiation task
            self._loop.run_until_complete(self._negotiation_task())
            
            # Keep the loop running if negotiation succeeded
            if self._negotiation_result:
                logger.info(f"WebRTC stream is active for {self.device_name}. Starting continuous loop.")
                self._loop.run_forever() 
            
        except Exception as e:
            if not self._negotiation_error:
                self._negotiation_error = e
            logger.error(f"❌ Critical error in async thread for {self.device_name}: {e}")
        finally:
            self._negotiation_done.set() 
            self._connection_established.set()  # Ensure main thread doesn't hang
            
            # Cleanup resources
            if self.pc:
                if self._loop and self._loop.is_running():
                    self._loop.run_until_complete(self._close_pc())
                 
            if self._loop and self._loop.is_running():
                self._loop.stop()
            
            # Clear all pending tasks and close the loop
            if self._loop and not self._loop.is_closed():
                all_tasks = asyncio.all_tasks(self._loop)
                for task in all_tasks:
                    task.cancel()
                # Wait for all tasks to be cancelled
                self._loop.run_until_complete(asyncio.gather(*all_tasks, return_exceptions=True))
                self._loop.close()
            logger.info(f"Asyncio event loop closed for {self.device_name}.")
            
    async def _close_pc(self):
        """Internal helper to safely close the peer connection asynchronously."""
        if self.pc and self.pc.connectionState != "closed":
            try:
                await self.pc.close()
            except Exception as e:
                logger.warning(f"Error closing PeerConnection during cleanup: {e}")

    async def _send_pli_periodically(self):
        """Periodically logs connection status (PLI not available in this aiortc version)."""
        try:
            if not PLI_AVAILABLE:
                logger.info("⚠️ PLI packet support not available - skipping keyframe requests")
                return
            
            while self.is_connected:
                await asyncio.sleep(5)  # Wait 5 seconds between requests
                if self.pc and self.pc.connectionState == "connected":
                    logger.info("� Connection still active, monitoring stream health...")
        except asyncio.CancelledError:
            logger.info("Health monitor task cancelled.")
        except Exception as e:
            logger.error(f"❌ Unhandled error in health monitor task: {e}")

    async def _create_offer(self) -> str:
        """Generate a WebRTC SDP offer with audio, video, and application lines."""
        # Use a simplified and more direct ICE configuration
        config = RTCConfiguration(
            iceServers=[
                RTCIceServer(
                    urls=["stun:stun.l.google.com:19302"]
                )
            ]
        )
        self.pc = RTCPeerConnection(configuration=config)

        # CRITICAL: Register track handler BEFORE any negotiation
        @self.pc.on("track")
        async def on_track(track):
            logger.info(f"📹 Received {track.kind} track for {self.device_name}")
            if track.kind == "video":
                # Start frame processing task
                self._process_task = asyncio.create_task(self._process_frames(track))
                logger.info(f"🎬 Started frame processing task for {self.device_name}")

        @self.pc.on("connectionstatechange")
        async def on_state_change():
            state = self.pc.connectionState
            logger.info(f"🔌 Connection state: {state} ({self.device_name})")
            
            if state == "connected":
                self.is_connected = True
                self._connection_established.set()  # Signal main thread
                logger.info(f"✅ WebRTC fully connected for {self.device_name}")
                # Start sending PLI packets to request keyframes
                if not self._pli_task or self._pli_task.done():
                    self._pli_task = asyncio.create_task(self._send_pli_periodically())
            elif state in ("failed", "closed", "disconnected"):
                self.is_connected = False
                if self._pli_task and not self._pli_task.done():
                    self._pli_task.cancel()
                logger.warning(f"⚠️ Connection lost for {self.device_name}: {state}")

        # Add ICE connection state logging
        @self.pc.on("iceconnectionstatechange")
        def on_ice_connection_state():
            logger.info(f"🧊 ICE Connection state: {self.pc.iceConnectionState}")
            logger.info(f"🧊 ICE Gathering state: {self.pc.iceGatheringState}")

        @self.pc.on("icegatheringstatechange")
        def on_ice_gathering_state():
            logger.info(f"🧊 ICE Gathering state changed: {self.pc.iceGatheringState}")

        # Add tracks/transceivers in the required order: audio, video, application
        self.pc.addTransceiver("audio", direction="recvonly")
        self.pc.addTransceiver("video", direction="recvonly")

        # Create a data channel for the required application m-line
        self.pc.createDataChannel("data")

        offer = await self.pc.createOffer()
        await self.pc.setLocalDescription(offer)

        sdp = self.pc.localDescription.sdp
        # Ensure correct SDP line endings for Google API compatibility
        sdp = sdp.replace('\r\n', '\n').replace('\r', '\n')
        sdp = sdp.replace('\n', '\r\n')
        if not sdp.endswith("\r\n"):
            sdp += "\r\n"

        logger.info(f"✅ SDP offer created ({len(sdp)} chars)")
        return sdp

    async def _set_remote_answer(self, answer_sdp: str):
        """Set the remote SDP answer, cleaning malformed ICE candidates, and start receiving frames."""
        
        # Preprocess the SDP to inject the missing component ID
        cleaned_lines = []
        for line in answer_sdp.splitlines():
            if line.startswith("a=candidate:"):
                content = line[12:]
                fields = content.split()
                
                # Check if the second field (component-id) is NOT a digit
                if len(fields) > 1 and not fields[1].isdigit():
                    fields.insert(1, "1") 
                    fixed_line = "a=candidate:" + " ".join(fields)
                    logger.debug(f"Fixed malformed candidate line: {line} -> {fixed_line}")
                    cleaned_lines.append(fixed_line)
                else:
                    cleaned_lines.append(line)
            else:
                cleaned_lines.append(line)
        
        fixed_sdp = "\r\n".join(cleaned_lines)

        try:
            answer = RTCSessionDescription(sdp=fixed_sdp, type="answer")
            await self.pc.setRemoteDescription(answer)
            logger.info(f"✅ Remote answer set for {self.device_name}")
            # Note: Track and connection handlers are already registered in _create_offer()

        except Exception as e:
            logger.error(f"❌ Error setting remote description: {e}")
            raise

    async def _process_frames(self, track):
        """Receive video frames, convert to NumPy, and put them in the queue."""
        decoder_initialized = False
        consecutive_failures = 0
        max_failures = 50  # Allow 50 failures before giving up (about 1-2 seconds)
        
        while True:
            try:
                frame = await track.recv()
                
                if not decoder_initialized:
                    logger.info("First frame received, attempting to decode...")

                # Attempt to convert to a NumPy array. This is where decoding happens.
                img = frame.to_ndarray(format="bgr24")
                
                if not decoder_initialized:
                    logger.info("✅ Decoder initialized successfully! Video stream is live.")
                    decoder_initialized = True
                
                # Reset failure count on success
                consecutive_failures = 0
                
                # Put the frame in the queue for the main thread
                try:
                    # Try to put the frame without blocking
                    # If queue is full, remove old frame and add new one
                    if self._frame_queue.full():
                        try:
                            self._frame_queue.get_nowait()  # Remove old frame
                        except asyncio.QueueEmpty:
                            pass
                    
                    await self._frame_queue.put(img)  # Use blocking put (but queue should have space now)
                    self.frame_count += 1
                    # Log periodically to show the stream is active
                    if self.frame_count % 30 == 0:  # Every 30 frames (~1 second at 30fps)
                        logger.info(f"📊 Processed {self.frame_count} frames so far")
                except Exception as e:
                    logger.warning(f"⚠️ Error adding frame to queue: {e}")

            except MediaStreamError as e:
                logger.warning(f"⚠️ MediaStreamError receiving frame: {e}. This can be normal during startup.")
                consecutive_failures += 1
                if consecutive_failures > max_failures:
                    logger.error(f"❌ Too many consecutive frame receive errors. Stopping processing.")
                    break
                await asyncio.sleep(0.1) # Wait a bit before retrying
            except Exception as e:
                # This catches the av.error.ValueError from to_ndarray on bad frames
                logger.warning(f"⚠️ Error processing frame: {e}. Waiting for a keyframe.")
                consecutive_failures += 1
                if consecutive_failures > max_failures:
                    logger.error(f"❌ Failed to decode a frame after {max_failures} attempts. Stopping.")
                    break
                await asyncio.sleep(0.1) # Wait a bit before retrying
            except asyncio.CancelledError:
                logger.info("Frame processing task was cancelled.")
                break

        logger.info(f"⏹️ Frame processing stopped for {self.device_name}")

    async def _negotiation_task(self) -> Optional[str]:
        """
        The main asynchronous task running in the dedicated thread.
        This handles the entire negotiation process using 'await'.
        """
        try:
            # 1. Create SDP Offer (async)
            offer_sdp = await self._create_offer()

            # 2. Execute the stream command (synchronous API call, run safely in a thread)
            command_result = await asyncio.to_thread(
                self.sdm_api.generate_webrtc_stream, 
                self.device_name, 
                offer_sdp
            )

            if not command_result or not command_result.get("answerSdp"):
                self._negotiation_error = Exception("Failed to get WebRTC answer from Google API.")
                logger.error(f"❌ {self._negotiation_error}")
                return None
            
            self.media_session_id = command_result.get("mediaSessionId")
            answer_sdp = command_result.get("answerSdp")

            # 3. Apply the remote answer (async)
            await self._set_remote_answer(answer_sdp)
            
            # 4. CRITICAL FIX: Wait for actual connection establishment
            logger.info(f"⏳ Waiting for WebRTC connection to establish...")
            timeout = 10  # 10 seconds timeout
            start_time = time.time()
            
            while not self.is_connected and (time.time() - start_time) < timeout:
                if self.pc.connectionState == "connected":
                    self.is_connected = True
                    break
                elif self.pc.connectionState in ("failed", "closed"):
                    raise Exception(f"Connection failed: {self.pc.connectionState}")
                await asyncio.sleep(0.1)
            
            if not self.is_connected:
                raise Exception("Connection timeout: Did not reach 'connected' state within 10 seconds")
            
            logger.info(f"✅ WebRTC connection fully established for {self.device_name}")
            
            self._negotiation_result = answer_sdp
            self._connection_established.set()  # Signal success
            return answer_sdp

        except Exception as e:
            self._negotiation_error = e
            logger.error(f"❌ WebRTC negotiation failed for {self.device_name}: {e}")
            return None
        finally:
            self._negotiation_done.set()

    # --- Synchronous methods (called from main.py) ---

    def start_negotiation(self) -> Optional[str]:
        """
        Starts the dedicated async thread and waits for the WebRTC negotiation result.
        This is the synchronous entry point for main.py.
        """
        if self._thread and self._thread.is_alive():
            logger.warning("Streamer thread already running.")
            return self._negotiation_result

        # Start the background thread
        self._thread = threading.Thread(target=self._run_in_thread, daemon=True)
        self._thread.start()
        
        # Wait for negotiation to complete
        self._negotiation_done.wait(timeout=30)
        
        if self._negotiation_error:
            logger.error(f"❌ WebRTC negotiation failed with error: {self._negotiation_error}")
            return None
            
        if not self._negotiation_result:
            logger.error("❌ WebRTC negotiation timed out or failed to produce a result.")
            return None

        logger.info(f"WebRTC negotiation successful for {self.device_name}. Waiting for connection...")
        
        # NEW: Wait for the connection to be fully established
        connected = self._connection_established.wait(timeout=20)
        if not connected:
            logger.error(f"❌ Timed out waiting for WebRTC connection to establish for {self.device_name}.")
            self.stop()
            return None
            
        logger.info(f"✅ WebRTC connection fully established for {self.device_name}")
        return self._negotiation_result

    def stop(self):
        """Stops the WebRTC connection and the background thread."""
        if self._thread is None:
            return

        logger.info(f"Stopping WebRTC streamer for {self.device_name}...")
        self.is_connected = False

        if self._loop and self._loop.is_running():
            # Schedule cleanup tasks in the loop's thread
            asyncio.run_coroutine_threadsafe(self._shutdown_async(), self._loop)

        # Wait for the thread to finish
        self._thread.join(timeout=10)
        if self._thread.is_alive():
            logger.warning(f"⚠️ WebRTC streamer thread for {self.device_name} did not stop gracefully.")
            
        self._thread = None
        logger.info(f"WebRTC streamer thread stopped for {self.device_name}.")

    async def _shutdown_async(self):
        """Asynchronously clean up all resources."""
        tasks_to_cancel = []
        if self._pli_task and not self._pli_task.done():
            tasks_to_cancel.append(self._pli_task)

        if self._process_task and not self._process_task.done():
            tasks_to_cancel.append(self._process_task)
        
        for task in tasks_to_cancel:
            task.cancel()
        
        if tasks_to_cancel:
            await asyncio.gather(*tasks_to_cancel, return_exceptions=True)

        await self._close_pc()

        # Stop the loop after cleanup
        if self._loop and self._loop.is_running():
            self._loop.call_soon_threadsafe(self._loop.stop)

    def is_ready(self) -> bool:
        """Check if the streamer is ready to provide frames."""
        return (
            self.is_connected and 
            self.pc is not None and 
            self.pc.connectionState == "connected" and
            self._loop is not None and
            self._loop.is_running()
        )

    def read_frame(self) -> Optional[np.ndarray]:
        """
        Synchronously pulls the latest decoded NumPy frame from the queue.
        Safely accesses the async queue from the synchronous main thread.
        """
        # IMPROVED: Use is_ready() instead of just is_connected
        if not self.is_ready():
            return None

        # Create an async coroutine to get a frame with timeout
        async def get_frame_async():
            try:
                # Use asyncio.wait_for to add a timeout to the get operation
                frame = await asyncio.wait_for(self._frame_queue.get(), timeout=0.01)
                return frame
            except asyncio.TimeoutError:
                return None

        # Use run_coroutine_threadsafe to safely access the async queue
        future = asyncio.run_coroutine_threadsafe(get_frame_async(), self._loop)
        try:
            frame = future.result(timeout=0.05)
            return frame
        except Exception as e:
            # Silently return None - this is normal if no frame is ready
            return None

    def frame_iterator(self):
        """
        Generator that yields the latest frame from the stream.
        This is a synchronous method designed to be called from a different thread.
        """
        while self.is_ready():
            frame = self.read_frame()
            if frame is not None:
                yield frame
            else:
                time.sleep(0.001)  # Sleep for 1ms

    def preprocess(self, frame: np.ndarray, imgsz=(640, 640)) -> np.ndarray:
        """
        Prepares a single frame for YOLOv8 inference.
        This is a synchronous method.
        """
        # Resize and pad the image to the target size
        img = self.letterbox(frame, imgsz, auto=False)[0]
        
        # Convert BGR to RGB
        img = img.transpose((2, 0, 1))[::-1]  # HWC to CHW, BGR to RGB
        img = np.ascontiguousarray(img)
        
        # Normalize to [0.0, 1.0]
        img = img.astype(np.float32) / 255.0
        
        return img

    def letterbox(self, im, new_shape=(640, 640), color=(114, 114, 114), auto=True, scaleFill=False, scaleup=True, stride=32):
        """Resize and pad image while meeting stride-multiple constraints"""
        shape = im.shape[:2]  # current shape [height, width]
        if isinstance(new_shape, int):
            new_shape = (new_shape, new_shape)

        # Scale ratio (new / old)
        r = min(new_shape[0] / shape[0], new_shape[1] / shape[1])
        if not scaleup:  # only scale down, do not scale up
            r = min(r, 1.0)

        # Compute padding
        ratio = r, r
        new_unpad = int(round(shape[1] * r)), int(round(shape[0] * r))
        dw, dh = new_shape[1] - new_unpad[0], new_shape[0] - new_unpad[1]
        
        if auto:  # minimum rectangle
            dw, dh = np.mod(dw, stride), np.mod(dh, stride)
        elif scaleFill:  # stretch
            dw, dh = 0.0, 0.0
            new_unpad = (new_shape[1], new_shape[0])
            ratio = new_shape[1] / shape[1], new_shape[0] / shape[0]

        dw /= 2
        dh /= 2

        if shape[::-1] != new_unpad:  # resize
            im = cv2.resize(im, new_unpad, interpolation=cv2.INTER_LINEAR)
        
        top, bottom = int(round(dh - 0.1)), int(round(dh + 0.1))
        left, right = int(round(dw - 0.1)), int(round(dw + 0.1))
        im = cv2.copyMakeBorder(im, top, bottom, left, right, cv2.BORDER_CONSTANT, value=color)
        
        return im, ratio, (dw, dh)

    def stop(self):
        """Stops the stream, closes the peer connection, and terminates the async thread."""
        self.is_connected = False

        if self._loop and self._loop.is_running():
            # Cancel the frame processing task
            if self._process_task:
                self._loop.call_soon_threadsafe(self._process_task.cancel)
                
            # Close the PeerConnection
            if self.pc and self.pc.connectionState != "closed":
                self._loop.call_soon_threadsafe(
                    lambda: asyncio.create_task(self._close_pc())
                )
            
            # Stop the stream via API
            if self.media_session_id and self.sdm_api:
                self._loop.call_soon_threadsafe(
                    lambda: asyncio.create_task(
                        asyncio.to_thread(self.sdm_api.stop_stream, self.device_name, self.media_session_id)
                    )
                )

            # Stop the event loop
            self._loop.call_soon_threadsafe(self._loop.stop)
            
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=2)
            logger.info(f"WebRTC streamer thread stopped for {self.device_name}.")
            
        self._thread = None
        self._loop = None
        self.media_session_id = None
        self.pc = None