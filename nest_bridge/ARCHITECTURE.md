# Nest Bridge Architecture Overview

## System Architecture

```
┌─────────────────────────────────────────────────────────────────┐
│                        Bridge Server                             │
│                     (Main Orchestrator)                          │
│                                                                   │
│  ┌──────────────────────────────────────────────────────────┐  │
│  │  1. Google Authentication (google_auth.py)                │  │
│  │     - OAuth 2.0 Flow                                      │  │
│  │     - Token Management                                    │  │
│  │     - Auto-refresh every 50 mins                          │  │
│  └──────────────────────────────────────────────────────────┘  │
│                             ↓                                    │
│  ┌──────────────────────────────────────────────────────────┐  │
│  │  2. Camera Discovery (sdm_api.py)                         │  │
│  │     - Smart Device Management API                         │  │
│  │     - List all cameras                                    │  │
│  │     - Generate WebRTC offers                              │  │
│  └──────────────────────────────────────────────────────────┘  │
│                             ↓                                    │
│  ┌──────────────────────────────────────────────────────────┐  │
│  │  3. Start MediaMTX RTSP Server                            │  │
│  │     - rtsp://localhost:8554                               │  │
│  │     - Accepts RTSP streams from FFmpeg                    │  │
│  └──────────────────────────────────────────────────────────┘  │
│                             ↓                                    │
│  ┌──────────────────────────────────────────────────────────┐  │
│  │  4. Create Camera Bridges (for each camera)              │  │
│  │                                                            │  │
│  │     ┌──────────────────────────────────────────┐         │  │
│  │     │         Camera Bridge                     │         │  │
│  │     │                                            │         │  │
│  │     │  ┌──────────────────────────────────┐   │         │  │
│  │     │  │  WebRTC Streamer                  │   │         │  │
│  │     │  │  (webrtc_client.py)               │   │         │  │
│  │     │  │  - aiortc library                 │   │         │  │
│  │     │  │  - Async event loop               │   │         │  │
│  │     │  │  - Receives video frames          │   │         │  │
│  │     │  │  - Outputs: numpy arrays (BGR)    │   │         │  │
│  │     │  └──────────────────────────────────┘   │         │  │
│  │     │              ↓ frames                    │         │  │
│  │     │  ┌──────────────────────────────────┐   │         │  │
│  │     │  │  Frame Processing Thread          │   │         │  │
│  │     │  │  - Pulls frames from WebRTC       │   │         │  │
│  │     │  │  - Pushes to FFmpeg               │   │         │  │
│  │     │  └──────────────────────────────────┘   │         │  │
│  │     │              ↓ frames                    │         │  │
│  │     │  ┌──────────────────────────────────┐   │         │  │
│  │     │  │  FFmpeg Transcoder                │   │         │  │
│  │     │  │  (ffmpeg_transcoder.py)           │   │         │  │
│  │     │  │  - Subprocess with stdin pipe     │   │         │  │
│  │     │  │  - H.264 encoding                 │   │         │  │
│  │     │  │  - Outputs to RTSP URL            │   │         │  │
│  │     │  └──────────────────────────────────┘   │         │  │
│  │     │              ↓ RTSP stream               │         │  │
│  │     │  rtsp://localhost:8554/camera_name       │         │  │
│  │     └──────────────────────────────────────────┘         │  │
│  │                                                            │  │
│  │     (Repeated for each camera)                            │  │
│  └──────────────────────────────────────────────────────────┘  │
│                                                                   │
└─────────────────────────────────────────────────────────────────┘
                             ↓
                    RTSP Clients
                  (VLC, FFplay, etc.)
```

## Component Details

### 1. BridgeServer (bridge_server.py)

**Responsibilities:**
- Main orchestrator for the entire system
- Manages authentication
- Discovers cameras
- Creates and manages camera bridges
- Token refresh scheduling
- Graceful shutdown handling

**Key Methods:**
- `start()` - Initialize and start all components
- `stop()` - Stop all components gracefully
- `run_forever()` - Run indefinitely with monitoring

**State Management:**
- Maintains dictionary of active bridges
- Tracks MediaMTX process
- Manages token refresh thread

### 2. CameraBridge (bridge_server.py)

**Responsibilities:**
- Manages a single camera's complete pipeline
- Connects WebRTC streamer and FFmpeg transcoder
- Handles frame flow between components
- Monitors and reports statistics

**Pipeline:**
1. Create WebRtcStreamer instance
2. Establish WebRTC connection
3. Create FFmpegTranscoder instance
4. Start FFmpeg process
5. Spawn frame processing thread
6. Continuously move frames: WebRTC → FFmpeg

**Key Methods:**
- `start()` - Start the complete pipeline
- `stop()` - Stop all components
- `get_stats()` - Get performance metrics

### 3. WebRtcStreamer (webrtc_client.py)

**Responsibilities:**
- Establish WebRTC connection to Nest camera
- Receive video frames
- Convert frames to numpy arrays
- Manage connection lifecycle

**Technical Details:**
- Uses `aiortc` library for WebRTC
- Runs in dedicated async event loop
- Separate thread to avoid blocking
- Frame queue for thread-safe access

**Key Methods:**
- `start()` - Connect to camera via WebRTC
- `stop()` - Close WebRTC connection
- `get_latest_frame()` - Get current frame (numpy array)

### 4. FFmpegTranscoder (ffmpeg_transcoder.py)

**Responsibilities:**
- Accept numpy frames from WebRTC
- Encode to H.264 video
- Stream to RTSP endpoint
- Monitor encoding performance

**Technical Details:**
- Spawns FFmpeg subprocess
- Pipes raw video to stdin
- Uses libx264 codec
- Optimized for low latency

**FFmpeg Pipeline:**
```
stdin (raw BGR24) → libx264 encoder → RTSP output
```

**Key Methods:**
- `start()` - Start FFmpeg process
- `stop()` - Stop FFmpeg gracefully
- `write_frame(frame)` - Write single frame
- `is_running()` - Check process status
- `get_stats()` - Get transcoding metrics

### 5. SmartDeviceManagementAPI (sdm_api.py)

**Responsibilities:**
- Interface with Google SDM API
- Discover cameras
- Generate WebRTC stream offers
- Execute camera commands

**Key Methods:**
- `get_devices()` - List all devices
- `get_cameras()` - Filter camera devices
- `execute_command()` - Send commands to devices

### 6. Google Authentication (google_auth.py)

**Responsibilities:**
- Handle OAuth 2.0 flow
- Store and retrieve tokens
- Refresh expired tokens
- Manage credentials lifecycle

**Key Methods:**
- `authenticate()` - Perform OAuth flow
- `get_credentials()` - Get valid credentials
- Auto-refresh on expiry

### 7. Configuration (config.py)

**Responsibilities:**
- Centralized configuration management
- Environment variable loading
- Default values

**Configuration Items:**
- OAuth credentials
- SDM project ID
- RTSP server settings
- Token refresh interval

## Data Flow

### Frame Flow
```
Nest Camera
    ↓ (WebRTC)
WebRtcStreamer
    ↓ (numpy array, BGR format, 640x480)
Frame Processing Thread
    ↓ (numpy array)
FFmpegTranscoder.write_frame()
    ↓ (raw bytes via stdin pipe)
FFmpeg Process
    ↓ (H.264 encoded, RTSP protocol)
MediaMTX RTSP Server
    ↓ (RTSP stream)
Any RTSP Client
```

### Authentication Flow
```
1. BridgeServer.start()
2. google_auth.get_credentials()
3. Check for token.json
   - If exists and valid → Use it
   - If expired → Refresh
   - If missing → Open browser for OAuth
4. Save credentials to token.json
5. Create SDM API client with credentials
6. Every 50 mins → Refresh token
```

### Camera Discovery Flow
```
1. SmartDeviceManagementAPI.get_devices()
2. Filter devices with CameraLiveStream trait
3. For each camera:
   - Extract device info
   - Get custom name
   - Create CameraBridge
   - Start bridge
```

## Threading Model

### Main Thread
- Runs BridgeServer.run_forever()
- Periodic stats printing
- Signal handling (Ctrl+C)

### Token Refresh Thread
- Background thread in BridgeServer
- Sleeps for 50 minutes
- Refreshes credentials
- Updates SDM API client

### Frame Processing Threads (per camera)
- One thread per camera bridge
- Continuously pulls frames from WebRTC
- Pushes frames to FFmpeg
- Monitors frame rate

### Async Event Loop Thread (per camera)
- One thread per WebRtcStreamer
- Dedicated asyncio event loop
- Handles WebRTC async operations
- Frame queue for thread-safe access

### FFmpeg Subprocesses (per camera)
- One subprocess per camera
- Runs independently
- Reads from stdin pipe
- Outputs to RTSP

## Thread Safety

### Shared Resources

**WebRtcStreamer.get_latest_frame()**
- Thread-safe via asyncio queue
- Frame processing thread reads
- Async event loop writes

**FFmpegTranscoder.write_frame()**
- Thread-safe via threading.Lock
- Prevents concurrent stdin writes

**BridgeServer.bridges**
- Read-only after initialization
- No concurrent modification

## Error Handling

### WebRTC Connection Errors
- Timeout detection (30 seconds)
- Automatic cleanup on failure
- Bridge marked as failed

### FFmpeg Process Errors
- Broken pipe detection
- Process death monitoring
- Automatic restart capability

### Token Expiration
- Automatic refresh before expiry
- Fallback to re-authentication

### Camera Disconnection
- WebRTC connection monitoring
- Reconnection logic (optional)

## Performance Characteristics

### Latency
- WebRTC latency: ~1-2 seconds
- FFmpeg encoding: ~0.5 seconds
- RTSP streaming: ~0.5-1 seconds
- **Total latency: 2-4 seconds**

### CPU Usage (per camera)
- ultrafast preset: 5-10%
- superfast preset: 10-15%
- medium preset: 20-30%

### Memory Usage (per camera)
- WebRTC: ~50MB
- FFmpeg: ~100MB
- Python overhead: ~50MB
- **Total: ~200MB per camera**

### Network Bandwidth (per camera)
- Input (WebRTC): ~1-2 Mbps
- Output (RTSP): ~2 Mbps
- **Total: ~3-4 Mbps per camera**

## Scalability

### Single Machine Limits
- **Recommended:** 4-8 cameras
- **Maximum:** 10-15 cameras (depends on CPU)

### Bottlenecks
1. CPU (FFmpeg encoding)
2. Network bandwidth
3. Memory

### Scaling Strategies
1. **Horizontal:** Multiple machines, each running subset of cameras
2. **Vertical:** More CPU cores, faster encoding
3. **Optimization:** Lower resolution, faster presets

## Security Considerations

### Credentials
- Stored in `token.json`
- Contains access token and refresh token
- Should be protected (file permissions)

### RTSP Streams
- No authentication by default
- MediaMTX can add authentication
- Consider firewall rules

### Network
- RTSP uses TCP by default
- Can be tunneled via VPN
- SSL/TLS not supported (use stunnel)

## Deployment Options

### 1. Direct Execution
```bash
python start_bridge.py
```

### 2. System Service
- Linux: systemd
- Windows: NSSM
- Auto-start on boot

### 3. Docker Container
- Isolated environment
- Easy deployment
- Resource limits

### 4. Kubernetes
- Multiple replicas
- Load balancing
- Auto-scaling

## Monitoring and Observability

### Logs
- Structured logging
- Log levels (DEBUG, INFO, WARNING, ERROR)
- Timestamps and component names

### Metrics
- Frame count
- FPS (frames per second)
- Uptime
- Connection status

### Health Checks
- WebRTC connection status
- FFmpeg process status
- Token validity
- MediaMTX availability

## Future Enhancements

### Potential Improvements
1. **Automatic Reconnection:** Handle camera disconnects
2. **Dynamic Quality:** Adjust encoding based on CPU
3. **Motion Detection:** Only stream when motion detected
4. **Recording:** Save streams to disk
5. **Web UI:** Monitor and control via browser
6. **REST API:** Programmatic control
7. **Multi-stream:** Multiple resolutions per camera
8. **Audio Support:** Include audio in streams
9. **PTZ Control:** Pan/tilt/zoom camera control
10. **Event Notifications:** Push notifications for events

## Troubleshooting Guide

### Common Issues

**1. "No module named 'ultralytics.yolo'"**
- Solution: Install ultralytics: `pip install ultralytics`

**2. "FFmpeg not found"**
- Solution: Install FFmpeg and add to PATH

**3. "No cameras found"**
- Solution: Check Google/Nest account, SDM project

**4. "WebRTC connection timeout"**
- Solution: Check network, firewall, camera online status

**5. "Token expired"**
- Solution: Delete token.json, re-authenticate

### Debug Mode

Enable debug logging:
```python
import logging
logging.basicConfig(level=logging.DEBUG)
```

### Testing Components Individually

**Test Authentication:**
```bash
python -m nest_bridge.google_auth
```

**Test Camera Discovery:**
```bash
python -m nest_bridge.sdm_api
```

**Test FFmpeg:**
```bash
python -m nest_bridge.ffmpeg_transcoder
```

## Resources

### Documentation
- [Google SDM API](https://developers.google.com/nest/device-access)
- [aiortc Documentation](https://aiortc.readthedocs.io/)
- [FFmpeg Documentation](https://ffmpeg.org/documentation.html)
- [MediaMTX GitHub](https://github.com/bluenviron/mediamtx)

### Tools
- VLC Media Player - Test RTSP streams
- FFplay - Command-line RTSP player
- Wireshark - Network debugging
- Process Monitor - Monitor subprocesses

## License and Credits

This bridge is part of the Staff Monitoring system.

**Key Technologies:**
- Python 3.8+
- aiortc (WebRTC)
- FFmpeg (video encoding)
- MediaMTX (RTSP server)
- Google SDM API (Nest cameras)
