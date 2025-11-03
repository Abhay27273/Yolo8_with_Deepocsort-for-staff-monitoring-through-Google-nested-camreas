import streamlit as st
import cv2
import numpy as np
from threading import Thread
import time
import sys
from pathlib import Path

# Add parent directories
sys.path.append(str(Path(__file__).parent.parent.parent))

from auth import check_authentication, get_current_user

# Check authentication
if not check_authentication():
    st.stop()

st.set_page_config(page_title="Live Feeds", page_icon="📹", layout="wide")

# Sidebar
with st.sidebar:
    user = get_current_user()
    st.markdown(f"**{user['name']}**")
    st.markdown("---")
    
    st.markdown("### 🎥 Camera Controls")
    show_ai_overlay = st.checkbox("Show AI Detection", value=True)
    show_zones = st.checkbox("Show Activity Zones", value=True)
    show_stats = st.checkbox("Show Statistics", value=True)
    
    st.markdown("---")
    st.markdown("### 📊 Display Options")
    layout = st.radio("Layout", ["Grid (2x3)", "Grid (3x2)", "Single Camera"])
    
    if layout == "Single Camera":
        cameras = [
            "Front Room camera",
            "Kitchen camera",
            "Outdoor camera",
            "Cellar camera 2",
            "2nd room camera",
            "Walk in fridge camera"
        ]
        selected_camera = st.selectbox("Select Camera", cameras)

# Main content
st.title("📹 Live Camera Feeds")

# Camera configuration
CAMERAS = [
    {"name": "Front Room camera", "id": "AVPHwEu-", "rtsp": "rtsp://localhost:8554/camera_AVPHwEu-"},
    {"name": "Kitchen camera", "id": "AVPHwEuj", "rtsp": "rtsp://localhost:8554/camera_AVPHwEuj"},
    {"name": "Outdoor camera", "id": "AVPHwEuw", "rtsp": "rtsp://localhost:8554/camera_AVPHwEuw"},
    {"name": "Cellar camera 2", "id": "AVPHwEta", "rtsp": "rtsp://localhost:8554/camera_AVPHwEta"},
    {"name": "2nd room camera", "id": "AVPHwEua", "rtsp": "rtsp://localhost:8554/camera_AVPHwEua"},
    {"name": "Walk in fridge camera", "id": "AVPHwEtG", "rtsp": "rtsp://localhost:8554/camera_AVPHwEtG"},
]


class CameraStream:
    """Handle individual camera stream"""
    
    def __init__(self, rtsp_url, camera_name):
        self.rtsp_url = rtsp_url
        self.camera_name = camera_name
        self.frame = None
        self.running = False
        self.cap = None
    
    def start(self):
        """Start capturing frames"""
        self.running = True
        self.cap = cv2.VideoCapture(self.rtsp_url)
        Thread(target=self._update_frame, daemon=True).start()
    
    def _update_frame(self):
        """Continuously capture frames"""
        while self.running:
            if self.cap and self.cap.isOpened():
                ret, frame = self.cap.read()
                if ret:
                    self.frame = frame
            time.sleep(0.033)  # ~30 FPS
    
    def get_frame(self):
        """Get latest frame"""
        return self.frame
    
    def stop(self):
        """Stop capturing"""
        self.running = False
        if self.cap:
            self.cap.release()


def draw_ai_overlay(frame, show_detections=True, show_zones=True):
    """Draw AI detection boxes and zones on frame"""
    if frame is None:
        return None
    
    frame = frame.copy()
    
    # Example: Draw detection boxes (integrate your YOLOv8 detections here)
    if show_detections:
        # Placeholder - replace with actual detections from your AI system
        cv2.rectangle(frame, (100, 100), (200, 300), (0, 255, 0), 2)
        cv2.putText(frame, "Person - Active", (100, 90), 
                    cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 255, 0), 2)
    
    # Example: Draw activity zones
    if show_zones:
        # Placeholder - replace with actual zones from your config
        pts = np.array([[50, 50], [300, 50], [300, 400], [50, 400]], np.int32)
        cv2.polylines(frame, [pts], True, (255, 255, 0), 2)
        cv2.putText(frame, "Zone 1", (60, 70), 
                    cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 255, 0), 1)
    
    return frame


def display_camera_grid():
    """Display all cameras in grid layout"""
    
    # Create grid
    if layout == "Grid (2x3)":
        cols = 2
    else:
        cols = 3
    
    # Display cameras
    rows = (len(CAMERAS) + cols - 1) // cols
    
    for row in range(rows):
        columns = st.columns(cols)
        for col_idx in range(cols):
            camera_idx = row * cols + col_idx
            if camera_idx < len(CAMERAS):
                camera = CAMERAS[camera_idx]
                
                with columns[col_idx]:
                    st.markdown(f"#### {camera['name']}")
                    
                    # Video placeholder
                    video_placeholder = st.empty()
                    
                    # Try to open RTSP stream
                    try:
                        cap = cv2.VideoCapture(camera['rtsp'])
                        
                        if cap.isOpened():
                            ret, frame = cap.read()
                            if ret:
                                # Apply AI overlay
                                if show_ai_overlay:
                                    frame = draw_ai_overlay(frame, show_ai_overlay, show_zones)
                                
                                # Convert BGR to RGB
                                frame = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                                
                                # Display frame
                                video_placeholder.image(frame, use_column_width=True)
                                
                                # Show stats
                                if show_stats:
                                    stat_col1, stat_col2, stat_col3 = st.columns(3)
                                    with stat_col1:
                                        st.metric("Active", "2")
                                    with stat_col2:
                                        st.metric("Idle", "0")
                                    with stat_col3:
                                        st.metric("Activity", "85%")
                            else:
                                video_placeholder.error(f"❌ No signal from {camera['name']}")
                        else:
                            video_placeholder.warning(f"⚠️ Connecting to {camera['name']}...")
                        
                        cap.release()
                        
                    except Exception as e:
                        video_placeholder.error(f"❌ Error: {str(e)}")
                    
                    st.markdown("---")


def display_single_camera():
    """Display single selected camera"""
    
    # Find selected camera
    camera = next((cam for cam in CAMERAS if cam['name'] == selected_camera), None)
    
    if camera:
        st.markdown(f"### {camera['name']}")
        
        # Video display
        video_col, stats_col = st.columns([3, 1])
        
        with video_col:
            video_placeholder = st.empty()
            
            # Try to open RTSP stream
            try:
                cap = cv2.VideoCapture(camera['rtsp'])
                
                if cap.isOpened():
                    ret, frame = cap.read()
                    if ret:
                        # Apply AI overlay
                        if show_ai_overlay:
                            frame = draw_ai_overlay(frame, show_ai_overlay, show_zones)
                        
                        # Convert BGR to RGB
                        frame = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                        
                        # Display frame (larger)
                        video_placeholder.image(frame, use_column_width=True)
                    else:
                        video_placeholder.error(f"❌ No signal from {camera['name']}")
                else:
                    video_placeholder.warning(f"⚠️ Connecting to {camera['name']}...")
                
                cap.release()
                
            except Exception as e:
                video_placeholder.error(f"❌ Error: {str(e)}")
        
        with stats_col:
            if show_stats:
                st.markdown("### 📊 Stats")
                st.metric("Active Staff", "3", "+1")
                st.metric("Idle Staff", "0", "-1")
                st.metric("Activity %", "92%", "+5%")
                st.metric("Interactions", "47", "+3")
                
                st.markdown("---")
                st.markdown("### 🎯 Zones")
                st.success("Zone 1: Active")
                st.success("Zone 2: Active")
                st.info("Zone 3: No activity")


# Display based on layout
if layout == "Single Camera":
    display_single_camera()
else:
    display_camera_grid()

# Auto-refresh
if st.button("🔄 Refresh All Cameras"):
    st.rerun()

# Auto-refresh every 5 seconds
time.sleep(5)
st.rerun()