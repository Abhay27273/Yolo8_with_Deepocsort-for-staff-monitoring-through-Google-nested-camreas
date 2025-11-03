# 🎯 Action Plan - What to Do Right Now

## Current Situation
- ✅ You have Phase 2 code ready (WebRTC components)
- ⏳ Waiting for client to add you to Google Home
- ⏳ Need to complete Google Cloud setup

---

## TODAY - Before Client Access

### Task 1: Set Up Project Structure ⏱️ 10 mins

```bash
# In your VS Code project root (where tracker, yolo, counter folders are)
mkdir nest_bridge
cd nest_bridge
```

Copy these files into `nest_bridge/`:
- ✅ `requirements.txt`
- ✅ `.env.example`
- ✅ `config.py`
- ✅ `google_auth.py`
- ✅ `sdm_api.py`
- ✅ `webrtc_client.py`
- ✅ `stream_manager.py`
- ✅ `rtsp_transcoder.py`
- ✅ `bridge.py`
- ✅ `test_bridge.py`
- ✅ `README.md`
- ✅ `SETUP_GUIDE.md`

### Task 2: Install Dependencies ⏱️ 5 mins

```bash
cd nest_bridge
pip install -r requirements.txt
```

**Expected output:**
```
Successfully installed google-auth-2.23.0 google-auth-oauthlib-1.1.0 ...
```

### Task 3: Install System Tools ⏱️ 10 mins

**FFmpeg:**
```bash
# Ubuntu/Debian
sudo apt update && sudo apt install ffmpeg

# macOS
brew install ffmpeg

# Verify
ffmpeg -version
```

**Docker (Optional but recommended):**
```bash
# Ubuntu
sudo apt install docker.io

# macOS
# Download from https://www.docker.com/products/docker-desktop

# Verify
docker --version
```

### Task 4: Run Test Suite ⏱️ 2 mins

```bash
cd nest_bridge
python test_bridge.py
```

**Expected output:**
```
🎉 All critical tests passed!

Next steps:
  1. Configure .env with your Google credentials
  2. Run: python google_auth.py
  3. Run: python sdm_api.py
  4. Run: python bridge.py
```

✅ **CHECKPOINT:** If all tests pass, you're ready for client access!

---

## AFTER CLIENT ADDS YOU TO GOOGLE HOME

### Task 5: Accept Google Home Invitation ⏱️ 2 mins

1. Check your email for "You're invited to join [Client's] home"
2. Click **Accept invitation**
3. Open Google Home app on your phone
4. Verify you can see client's 5 Nest cameras

### Task 6: Create Google Cloud Project ⏱️ 15 mins

**Step 6.1: Create Project**
1. Go to https://console.cloud.google.com
2. Sign in with YOUR email (the one client added)
3. Click **Select a project** → **New Project**
4. Name: `nest-camera-bridge`
5. Click **Create**
6. **Copy the Project ID** → Save it

**Step 6.2: Enable SDM API**
1. Go to **APIs & Services** → **Library**
2. Search: `Smart Device Management API`
3. Click **Enable**
4. Wait for confirmation

**Step 6.3: Create OAuth Credentials**
1. Go to **APIs & Services** → **Credentials**
2. Click **Configure Consent Screen**
   - User Type: **External**
   - App name: `Nest Camera Bridge`
   - User support email: Your email
   - Developer email: Your email
   - Click **Save and Continue**
   - Scopes: Click **Add or Remove Scopes**
     - Search and add: `https://www.googleapis.com/auth/sdm.service`
     - Click **Update** → **Save and Continue**
   - Test users: Add YOUR email
   - Click **Save and Continue**

3. Back to **Credentials** → **Create Credentials** → **OAuth client ID**
4. Application type: **Desktop app**
5. Name: `Nest Bridge Client`
6. Click **Create**
7. **IMPORTANT:** Copy both:
   - **Client ID** (ends with `.apps.googleusercontent.com`)
   - **Client Secret** (starts with `GOCSPX-`)

### Task 7: Register Device Access ⏱️ 10 mins + $5

1. Go to https://console.nest.google.com/device-access
2. Sign in with YOUR email
3. Click **Create project**
4. Project name: `Client Camera Bridge`
5. **Pay $5 fee** (credit card required)
6. OAuth Client ID: Paste the Client ID from Task 6.3
7. Click **Create project**
8. **Copy the Project ID** (format: `projects/sdm-prod-xxxxx/locations/...`)

### Task 8: Configure .env File ⏱️ 5 mins

```bash
cd nest_bridge
cp .env.example .env
nano .env  # or use VS Code to edit
```

**Fill in these values:**
```bash
# From Task 6.3 (OAuth credentials)
GOOGLE_CLIENT_ID=1234567890-abc123xyz.apps.googleusercontent.com
GOOGLE_CLIENT_SECRET=GOCSPX-abc123xyz789def456

# From Task 6.1 (Google Cloud Project ID)
GOOGLE_PROJECT_ID=nest-camera-bridge-123456

# From Task 7 (Device Access Project ID - FULL PATH)
SDM_PROJECT_ID=projects/sdm-prod-123456789/locations/us-central1

# Leave these as default
REDIRECT_URI=http://localhost:8080
TOKEN_FILE=token.json
RTSP_HOST=0.0.0.0
RTSP_PORT=8554
```

**Save the file** (Ctrl+X, Y, Enter in nano)

### Task 9: Test Authentication ⏱️ 2 mins

```bash
python google_auth.py
```

**What will happen:**
1. Browser opens automatically
2. Google login page appears
3. Sign in with YOUR email (the one added to client's Home)
4. Click **Allow** to grant permissions
5. Browser shows "Authentication successful!"

**Expected terminal output:**
```
✅ Authentication successful!
✅ Access Token obtained: ya29.a0AfB_byC...
✅ Token expires: 2025-10-08 15:30:00
✅ Credentials saved to token.json
```

✅ **CHECKPOINT:** If this works, authentication is complete!

### Task 10: Test Camera Discovery ⏱️ 1 min

```bash
python sdm_api.py
```

**Expected output:**
```
🔍 Listing all devices...
✅ Found 5 device(s)
✅ Found 5 camera(s)

============================================================
Device Name: enterprises/.../devices/AVPHw...
Type: sdm.devices.types.CAMERA
Parent Relations: [...]

Traits:
  - sdm.devices.traits.Info
      customName: Front Door Camera
  - sdm.devices.traits.CameraLiveStream
============================================================

[... 4 more cameras ...]
```

✅ **CHECKPOINT:** If you see all 5 cameras, API integration is complete!

---

## NEXT - Start Streaming

### Task 11: Start RTSP Server ⏱️ 2 mins

**Option A: Docker (Recommended)**
```bash
docker run -d \
  --name nest-mediamtx \
  -p 8554:8554 \
  -p 8889:8889 \
  --restart unless-stopped \
  bluenviron/mediamtx:latest

# Verify it's running
docker ps | grep mediamtx
```

**Option B: Binary**
```bash
# Download MediaMTX
wget https://github.com/bluenviron/mediamtx/releases/download/v1.3.0/mediamtx_v1.3.0_linux_amd64.tar.gz
tar -xzf mediamtx_v1.3.0_linux_amd64.tar.gz

# Run in background
./mediamtx &
```

### Task 12: Run the Bridge ⏱️ 1 min

```bash
python bridge.py
```

**Expected output:**
```
🎥 NEST BRIDGE - OPERATIONAL
====================================================================
📡 RTSP Server: rtsp://localhost:8554/
🎥 Cameras: 5

📹 Front Door Camera
   ID: AVPHw123
   RTSP: rtsp://localhost:8554/camera_AVPHw123
   Status: connected

📹 Back Door Camera
   ID: XYZ456
   RTSP: rtsp://localhost:8554/camera_XYZ456
   Status: connected

[... 3 more cameras ...]
```

✅ **CHECKPOINT:** All cameras showing "Status: connected"? Perfect!

### Task 13: Test a Stream ⏱️ 1 min

Open a new terminal:
```bash
# Pick any camera RTSP URL from the output above
ffplay rtsp://localhost:8554/camera_AVPHw123
```

**Expected:** You should see live video from the Nest camera!

---

## FINALLY - Integrate with Your AI System

### Task 14: Update Camera URLs ⏱️ 5 mins

In your existing `tracker/yolo/counter` code, find where you define camera URLs.

**Before:**
```python
camera_url = "rtsp://192.168.1.100:554/stream"
```

**After:**
```python
camera_url = "rtsp://localhost:8554/camera_AVPHw123"
```

### Task 15: Test with Your AI System ⏱️ 5 mins

```bash
# Keep bridge.py running in one terminal
# In another terminal, run your AI system
cd ../tracker  # or wherever your AI system is
python your_main_script.py
```

Your YOLOv8 + Deep SORT system should now process the Nest camera feeds!

---

## 📊 Timeline Estimate

| Phase | Tasks | Time | Can Do Now? |
|-------|-------|------|-------------|
| **Setup** | 1-4 | 30 mins | ✅ YES |
| **Google Cloud** | 5-8 | 30 mins | ⏳ After client adds you |
| **Testing** | 9-10 | 5 mins | ⏳ After client adds you |
| **Deployment** | 11-13 | 5 mins | ⏳ After client adds you |
| **Integration** | 14-15 | 10 mins | ⏳ After client adds you |
| **TOTAL** | | ~80 mins | |

---

## 🆘 What If Something Goes Wrong?

### "No cameras found" (Task 10)
```bash
# Check SDM_PROJECT_ID format
cat .env | grep SDM_PROJECT_ID
# Should be: projects/sdm-prod-xxxxx/locations/...

# Re-authenticate
rm token.json
python google_auth.py
```

### "FFmpeg not found" (Task 12)
```bash
# Install FFmpeg
sudo apt install ffmpeg  # Ubuntu
brew install ffmpeg      # macOS
```

### "Port 8554 in use" (Task 11)
```bash
# Find what's using it
sudo lsof -i :8554

# Kill it or use a different port in .env
RTSP_PORT=8555
```

### "Authentication failed" (Task 9)
1. Check `.env` has correct Client ID and Secret
2. Verify you're signing in with the email that was added to Google Home
3. Check you added yourself as a test user in OAuth consent screen

---

## 📞 What to Tell Your Client

### Professional Update Message:

```
Hi [Client],

Thank you for offering admin access. To proceed with the Google Nest 
camera integration, please add the following email to your Google Home 
account:

[YOUR EMAIL ADDRESS]

Steps for you:
1. Open Google Home app
2. Go to Settings → Household
3. Tap "Add member"
4. Enter: [YOUR EMAIL]
5. Send invitation

Once I receive and accept the invitation, I'll be able to:
- Configure the Google API integration
- Test camera connections
- Set up the bridge service for your AI system

This process maintains your account security as you can revoke my 
access at any time from the Google Home app.

Expected timeline after access is granted: 1-2 hours for complete 
setup and testing.

Please let me know once the invitation is sent.

Best regards
```

---

## ✅ Daily Checklist (While Waiting for Client)

- [x] Create nest_bridge folder
- [ ] Copy all code files
- [ ] Install Python dependencies
- [ ] Install FFmpeg
- [ ] Install Docker (optional)
- [ ] Run test_bridge.py
- [ ] Review README.md
- [ ] Prepare client message
- [ ] Send email address to client

**Once these are done, you're 100% ready to proceed immediately when client grants access!**

---

## 🎯 Success Criteria

You'll know everything is working when:

1. ✅ `python google_auth.py` → Shows "Authentication successful!"
2. ✅ `python sdm_api.py` → Lists all 5 cameras
3. ✅ `python bridge.py` → Shows all cameras "connected"
4. ✅ `ffplay rtsp://localhost:8554/camera_XXX` → Shows live video
5. ✅ Your AI system can process the RTSP feeds

**That's it! The bridge is operational and ready for production deployment.**