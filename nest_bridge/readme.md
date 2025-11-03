# Nest Camera to RTSP Bridge

This bridge service converts Google Nest camera WebRTC streams to RTSP streams that can be used by any RTSP-compatible application.

## Architecture

```
Google Nest Camera (WebRTC)
    ↓
WebRtcStreamer (aiortc)
    ↓
FFmpegTranscoder (FFmpeg process)
    ↓
MediaMTX RTSP Server
    ↓
RTSP Stream (accessible by any client)
```

## Components

### 1. `bridge_server.py` - Main Orchestrator
- Manages the entire bridge lifecycle
- Authenticates with Google OAuth
- Discovers all Nest cameras
- Creates and manages camera bridges
- Auto-refreshes tokens every 50 minutes

### 2. `webrtc_client.py` - WebRTC Connection
- Establishes WebRTC connection to Nest cameras
- Receives video frames from the camera
- Runs in dedicated async event loop
- Handles connection lifecycle

### 3. `ffmpeg_transcoder.py` - Video Transcoding
- Converts numpy frames to RTSP stream
- Uses FFmpeg subprocess with pipe
- H.264 encoding with ultrafast preset
- Low-latency streaming optimizations

### 4. `sdm_api.py` - Smart Device Management API
- Interacts with Google SDM API
- Discovers cameras
- Generates WebRTC offers

### 5. `google_auth.py` - Authentication
- Handles Google OAuth 2.0 flow
- Manages token refresh
- Stores credentials securely

## Setup

### Prerequisites

1. **Python 3.8+**
2. **FFmpeg** - Must be installed and in PATH
   - Windows: Download from https://ffmpeg.org/download.html
   - Linux: `sudo apt-get install ffmpeg`
   - Mac: `brew install ffmpeg`

3. **MediaMTX** (Optional - can run separately)
   - Download from https://github.com/bluenviron/mediamtx/releases
   - Extract and place in project root or system PATH

### Google Cloud Setup

1. Create a Google Cloud Project
2. Enable Smart Device Management API
3. Create OAuth 2.0 credentials (Desktop App)
4. Create a Device Access Project at https://console.nest.google.com/device-access/
5. Link your Google account with Nest cameras

### Environment Configuration

Create a `.env` file in the project root:

```env
# Google OAuth Credentials
GOOGLE_CLIENT_ID=your_client_id_here
GOOGLE_CLIENT_SECRET=your_client_secret_here
GOOGLE_PROJECT_ID=your_project_id_here

# Device Access Project ID (just the UUID, not the full path)
SDM_PROJECT_ID=your_sdm_project_id_here

# RTSP Server Settings (optional)
RTSP_HOST=0.0.0.0
RTSP_PORT=8554
```

### Install Dependencies

```bash
pip install -r requirements.txt
```

Required packages:
- `aiortc` - WebRTC library
- `google-auth-oauthlib` - Google authentication
- `opencv-python` - Video frame processing
- `numpy` - Array operations
- `requests` - HTTP client
- `python-dotenv` - Environment variable management

## Usage

### Start the Bridge Server

```bash
python start_bridge.py
```

Or directly:

```bash
python -m nest_bridge.bridge_server
```

### First Run

On first run, the server will:
1. Open your browser for Google OAuth authentication
2. Request permissions to access your Nest cameras
3. Save credentials to `token.json`
4. Discover all cameras
5. Start streaming each camera to RTSP

### Access RTSP Streams

Once running, cameras are available at:

```
rtsp://localhost:8554/camera_name
```

Example:
- Camera named "Front Door" → `rtsp://localhost:8554/front_door`
- Camera named "Backyard Cam" → `rtsp://localhost:8554/backyard_cam`

### Test with VLC or FFplay

```bash
# VLC
vlc rtsp://localhost:8554/front_door

# FFplay
ffplay rtsp://localhost:8554/front_door
```

## Configuration

### Change RTSP Port

Edit `.env`:
```env
RTSP_PORT=9554
```

### Change Video Quality

Edit `nest_bridge/bridge_server.py`, in `CameraBridge.__init__()`:

```python
self.ffmpeg_transcoder = FFmpegTranscoder(
    camera_id=self.device_id,
    rtsp_url=self.rtsp_url,
    width=1280,      # Change resolution
    height=720,      # Change resolution
    fps=30           # Change frame rate
)
```

### FFmpeg Encoding Settings

Edit `nest_bridge/ffmpeg_transcoder.py`, in `FFmpegTranscoder.start()`:

```python
command = [
    'ffmpeg',
    # ... other args ...
    '-preset', 'ultrafast',  # Change: ultrafast, superfast, veryfast, faster, fast, medium
    '-b:v', '2000k',         # Change bitrate
    # ... rest of command ...
]
```

## Monitoring

### View Logs

The server outputs detailed logs:
- Authentication status
- Camera discovery
- WebRTC connection status
- Frame processing stats
- Token refresh events

### Periodic Stats

Every minute, the server prints statistics for each camera:
- Frame count
- Frames per second (FPS)
- Uptime

### Manual Stats

While running, check individual camera status:

```python
from nest_bridge.bridge_server import BridgeServer

server = BridgeServer()
# After starting...
for device_id, bridge in server.bridges.items():
    print(bridge.get_stats())
```

## Troubleshooting

### FFmpeg Not Found

**Error:** `FFmpeg not found. Please install FFmpeg and add it to PATH`

**Solution:**
1. Install FFmpeg
2. Ensure it's in your system PATH
3. Test with: `ffmpeg -version`

### No Cameras Found

**Error:** `No cameras found`

**Solution:**
1. Verify your Google account has Nest cameras
2. Check Device Access Project is correctly set up
3. Ensure SDM_PROJECT_ID is correct (UUID only, not full path)
4. Re-authenticate: Delete `token.json` and restart

### WebRTC Connection Timeout

**Error:** `WebRTC connection timeout`

**Solution:**
1. Check your internet connection
2. Verify camera is online in Google Home app
3. Check firewall settings (WebRTC uses UDP)
4. Try restarting the camera

### MediaMTX Not Starting

**Warning:** `Failed to start MediaMTX`

**Solution:**
1. Install MediaMTX manually
2. Start it separately: `./mediamtx`
3. Ensure port 8554 is not already in use
4. Check MediaMTX logs

### Token Expired

**Error:** `Credentials have expired`

**Solution:**
- Server automatically refreshes tokens every 50 minutes
- If manual refresh needed: Delete `token.json` and restart

### High CPU Usage

**Issue:** FFmpeg using too much CPU

**Solution:**
1. Use faster preset: Change `-preset ultrafast` to `-preset superfast`
2. Reduce resolution in `CameraBridge.__init__()`
3. Reduce frame rate

### Stream Lag/Buffering

**Issue:** RTSP stream is laggy

**Solution:**
1. Check network bandwidth
2. Reduce bitrate in `ffmpeg_transcoder.py`
3. Use lower resolution
4. Ensure MediaMTX is using TCP: `rtsp_transport tcp`

## Advanced Usage

### Running as System Service

#### Linux (systemd)

Create `/etc/systemd/system/nest-bridge.service`:

```ini
[Unit]
Description=Nest Camera to RTSP Bridge
After=network.target

[Service]
Type=simple
User=your_user
WorkingDirectory=/path/to/Staff_Monitoring
ExecStart=/path/to/python /path/to/start_bridge.py
Restart=always
RestartSec=10

[Install]
WantedBy=multi-user.target
```

Enable and start:
```bash
sudo systemctl enable nest-bridge
sudo systemctl start nest-bridge
sudo systemctl status nest-bridge
```

#### Windows (NSSM)

1. Download NSSM from https://nssm.cc/
2. Install service:
```cmd
nssm install NestBridge "C:\Python39\python.exe" "C:\Staff_Monitoring\start_bridge.py"
nssm start NestBridge
```

### Docker Deployment

Create `Dockerfile`:

```dockerfile
FROM python:3.9-slim

RUN apt-get update && apt-get install -y ffmpeg

WORKDIR /app
COPY requirements.txt .
RUN pip install -r requirements.txt

COPY . .

CMD ["python", "start_bridge.py"]
```

Build and run:
```bash
docker build -t nest-bridge .
docker run -d --name nest-bridge -p 8554:8554 -v $(pwd)/.env:/app/.env nest-bridge
```

### Multiple Instances

To run multiple bridge servers on the same machine:

1. Use different RTSP ports in `.env`
2. Use different token files in `config.py`
3. Start each instance separately

## API Reference

### BridgeServer

Main orchestrator class.

**Methods:**
- `start()` - Start the bridge server
- `stop()` - Stop the bridge server
- `run_forever()` - Run indefinitely
- `_print_summary()` - Print status summary

### CameraBridge

Represents a single camera bridge.

**Methods:**
- `start()` - Start the bridge
- `stop()` - Stop the bridge
- `get_stats()` - Get statistics dictionary

### FFmpegTranscoder

Handles video transcoding.

**Methods:**
- `start()` - Start FFmpeg process
- `stop()` - Stop FFmpeg process
- `write_frame(frame_np)` - Write a frame
- `is_running()` - Check if running
- `get_stats()` - Get statistics

### WebRtcStreamer

Handles WebRTC connection.

**Methods:**
- `start()` - Start WebRTC connection
- `stop()` - Stop WebRTC connection
- `get_latest_frame()` - Get current frame

## Performance

### Typical Performance Metrics

- **Latency:** 2-5 seconds (WebRTC + RTSP)
- **CPU Usage:** 5-15% per camera (depends on resolution/preset)
- **Memory:** ~200MB per camera
- **Bandwidth:** ~2 Mbps per camera

### Optimization Tips

1. **Lower latency:** Use `-preset ultrafast` and `-tune zerolatency`
2. **Lower CPU:** Use `-preset superfast` or higher
3. **Lower bandwidth:** Reduce bitrate with `-b:v 1000k`
4. **Lower memory:** Reduce frame queue size in WebRTC client

## License

This project is part of the Staff Monitoring system.

## Support

For issues or questions:
1. Check logs for detailed error messages
2. Verify all prerequisites are installed
3. Test individual components (FFmpeg, MediaMTX)
4. Check Google Cloud and Device Access configuration
