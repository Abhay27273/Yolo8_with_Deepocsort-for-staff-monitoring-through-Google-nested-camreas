# Nest Bridge - Quick Start Guide

## What You Just Created

You now have a complete Nest Camera to RTSP bridge system with the following components:

### Core Components

1. **`bridge_server.py`** - Main orchestrator
   - Manages authentication
   - Discovers cameras
   - Creates camera bridges
   - Auto-refreshes tokens

2. **`ffmpeg_transcoder.py`** - Video transcoding
   - Converts WebRTC frames to RTSP
   - H.264 encoding with FFmpeg
   - Low-latency streaming

3. **`webrtc_client.py`** - WebRTC connection (already exists)
   - Connects to Nest cameras
   - Receives video frames

4. **`bridge_service.py`** - Service wrapper
   - Compatibility layer

### Supporting Files

5. **`examples.py`** - 10 usage examples
6. **`README.md`** - Complete documentation
7. **`ARCHITECTURE.md`** - System architecture
8. **`start_bridge.py`** - Easy startup script

## How to Use

### Step 1: Check Prerequisites

Run the diagnostic tool to verify everything is set up:

```bash
python nest_bridge/diagnostic.py
```

This will check:
- Python version (3.8+)
- Required packages
- FFmpeg installation
- Environment configuration
- Port availability

### Step 2: Configure Environment

Create a `.env` file in the project root:

```env
GOOGLE_CLIENT_ID=your_client_id_here
GOOGLE_CLIENT_SECRET=your_client_secret_here
GOOGLE_PROJECT_ID=your_project_id_here
SDM_PROJECT_ID=your_sdm_project_id_here
RTSP_PORT=8554
```

### Step 3: Install Dependencies

```bash
pip install aiortc google-auth-oauthlib opencv-python numpy requests python-dotenv
```

Or if you have a requirements.txt:

```bash
pip install -r requirements.txt
```

### Step 4: Start the Bridge

```bash
python start_bridge.py
```

On first run:
1. Browser will open for Google authentication
2. Grant permissions to access Nest cameras
3. Credentials saved to `token.json`
4. Cameras discovered automatically
5. RTSP streams started

### Step 5: Access Streams

Your cameras are now available via RTSP:

```
rtsp://localhost:8554/camera_name
```

Test with VLC:
```bash
vlc rtsp://localhost:8554/front_door
```

Or FFplay:
```bash
ffplay rtsp://localhost:8554/front_door
```

## System Flow

```
Start Bridge Server
    ↓
Authenticate with Google
    ↓
Discover Cameras
    ↓
Start MediaMTX (if available)
    ↓
For Each Camera:
    - Create WebRTC connection
    - Start FFmpeg transcoder
    - Stream frames: WebRTC → FFmpeg → RTSP
    ↓
Keep Running
    - Auto-refresh tokens every 50 mins
    - Monitor connections
    - Print periodic stats
```

## File Structure

```
Staff_Monitoring/
├── nest_bridge/
│   ├── __init__.py
│   ├── bridge_server.py       ← Main orchestrator (NEW)
│   ├── bridge_service.py      ← Service wrapper (NEW)
│   ├── ffmpeg_transcoder.py   ← FFmpeg integration (NEW)
│   ├── webrtc_client.py       ← WebRTC connection (existing)
│   ├── sdm_api.py             ← Google SDM API (existing)
│   ├── google_auth.py         ← Authentication (existing)
│   ├── config.py              ← Configuration (existing)
│   ├── examples.py            ← Usage examples (NEW)
│   ├── README.md              ← Documentation (NEW)
│   ├── ARCHITECTURE.md        ← Architecture docs (NEW)
│   └── diagnostic.py          ← Diagnostic tool (existing)
├── start_bridge.py            ← Easy startup (NEW)
├── .env                       ← Configuration
└── token.json                 ← Auth token (created on first run)
```

## Common Commands

### Start the bridge
```bash
python start_bridge.py
```

### Run diagnostics
```bash
python nest_bridge/diagnostic.py
```

### Test a stream
```bash
vlc rtsp://localhost:8554/camera_name
```

### View logs
The bridge prints detailed logs to console. To save logs:
```bash
python start_bridge.py > bridge.log 2>&1
```

### Stop the bridge
Press `Ctrl+C` in the terminal

## Troubleshooting

### "No module named 'ultralytics.yolo'"
This is from `main_test.py`, not the bridge. Install:
```bash
pip install ultralytics
```

### "FFmpeg not found"
Install FFmpeg and add to PATH:
- Windows: https://ffmpeg.org/download.html
- Linux: `sudo apt-get install ffmpeg`
- Mac: `brew install ffmpeg`

### "No cameras found"
1. Check your Nest account has cameras
2. Verify SDM_PROJECT_ID is correct
3. Re-authenticate: delete `token.json`

### "Port 8554 already in use"
Either:
1. Change RTSP_PORT in `.env`
2. Or stop existing service on that port

## Examples

### Example 1: Basic Usage
```python
from nest_bridge.bridge_server import BridgeServer

server = BridgeServer()
server.run_forever()
```

### Example 2: With Stats Monitoring
```python
from nest_bridge.bridge_server import BridgeServer
import time

server = BridgeServer()
if server.start():
    while True:
        time.sleep(30)
        for bridge in server.bridges.values():
            stats = bridge.get_stats()
            print(f"{stats['camera_name']}: {stats['fps']:.2f} FPS")
```

### Example 3: Standalone FFmpeg Transcoder
```python
from nest_bridge.ffmpeg_transcoder import FFmpegTranscoder
import cv2

transcoder = FFmpegTranscoder(
    camera_id="test",
    rtsp_url="rtsp://localhost:8554/test",
    width=1280,
    height=720,
    fps=30
)

if transcoder.start():
    cap = cv2.VideoCapture(0)  # Webcam
    
    while True:
        ret, frame = cap.read()
        if not ret:
            break
        transcoder.write_frame(frame)
    
    cap.release()
    transcoder.stop()
```

## Next Steps

1. **Test the bridge:**
   ```bash
   python start_bridge.py
   ```

2. **View streams in VLC:**
   Open VLC → Media → Open Network Stream → Enter RTSP URL

3. **Integrate with your app:**
   Use the RTSP URLs in your monitoring application

4. **Run as service:**
   See README.md for systemd/NSSM setup instructions

5. **Monitor performance:**
   Check logs for FPS, frame counts, and connection status

## Performance Tips

### Lower CPU usage:
- Change FFmpeg preset to `superfast` instead of `ultrafast`
- Lower resolution (640x480 instead of 1280x720)
- Lower frame rate (15 FPS instead of 30 FPS)

### Lower latency:
- Keep `ultrafast` preset
- Use TCP for RTSP: `-rtsp_transport tcp`
- Enable `zerolatency` tune

### Better quality:
- Use `medium` preset
- Increase bitrate: `-b:v 4000k`
- Higher resolution

## Support

See full documentation in:
- `nest_bridge/README.md` - Complete guide
- `nest_bridge/ARCHITECTURE.md` - System architecture
- `nest_bridge/examples.py` - 10 usage examples

## Success Checklist

- [ ] Python 3.8+ installed
- [ ] FFmpeg installed and in PATH
- [ ] All Python packages installed
- [ ] `.env` file configured
- [ ] Google OAuth credentials set up
- [ ] Device Access Project created
- [ ] Port 8554 available (or alternative configured)
- [ ] MediaMTX installed (optional)

Once all items checked:
```bash
python start_bridge.py
```

Your cameras will be streaming to RTSP! 🎉
