import streamlit as st
import cv2
import numpy as np
from pathlib import Path
import sys

# Add parent directories to path
sys.path.append(str(Path(__file__).parent.parent))

from auth import check_authentication, logout, get_current_user

# Page configuration
st.set_page_config(
    page_title="AI Staff Monitoring",
    page_icon="🎥",
    layout="wide",
    initial_sidebar_state="expanded"
)

# Check authentication
if not check_authentication():
    st.stop()

# Sidebar
with st.sidebar:
    user = get_current_user()
    st.title("🎥 Staff Monitoring")
    st.markdown(f"**Welcome, {user['name']}!**")
    st.markdown(f"Role: {user['role']}")
    st.markdown("---")
    
    # Navigation
    page = st.radio(
        "Navigation",
        ["📹 Live Feeds", "📊 Analytics", "📈 Reports", "⚙️ Settings"]
    )
    
    st.markdown("---")
    if st.button("🚪 Logout"):
        logout()

# Main content area
if page == "📹 Live Feeds":
    st.title("📹 Live Camera Feeds")
    st.markdown("View live feeds from all connected Nest cameras with AI tracking overlay")
    
    # Camera grid
    st.markdown("### Available Cameras")
    
    # Get camera list (from your bridge)
    cameras = [
        {"name": "Front Room camera", "id": "AVPHwEu-", "status": "online"},
        {"name": "Kitchen camera", "id": "AVPHwEuj", "status": "online"},
        {"name": "Outdoor camera", "id": "AVPHwEuw", "status": "online"},
        {"name": "Cellar camera 2", "id": "AVPHwEta", "status": "online"},
        {"name": "2nd room camera", "id": "AVPHwEua", "status": "online"},
        {"name": "Walk in fridge camera", "id": "AVPHwEtG", "status": "online"},
    ]
    
    # Display cameras in grid (2 columns)
    col1, col2 = st.columns(2)
    
    for idx, camera in enumerate(cameras):
        col = col1 if idx % 2 == 0 else col2
        
        with col:
            st.markdown(f"#### {camera['name']}")
            
            # Camera status
            status_color = "🟢" if camera['status'] == "online" else "🔴"
            st.markdown(f"{status_color} Status: {camera['status']}")
            
            # RTSP URL
            rtsp_url = f"rtsp://localhost:8554/camera_{camera['id']}"
            
            # Placeholder for video stream
            # In production, you'd use st.image() with OpenCV capture
            video_placeholder = st.empty()
            
            with st.expander("📊 Camera Stats"):
                stats_col1, stats_col2 = st.columns(2)
                with stats_col1:
                    st.metric("Active Staff", "3")
                    st.metric("Idle Staff", "1")
                with stats_col2:
                    st.metric("Avg Activity", "78%")
                    st.metric("Interactions", "45")
            
            st.markdown("---")

elif page == "📊 Analytics":
    st.title("📊 AI Analytics Dashboard")
    
    # Date range selector
    col1, col2, col3 = st.columns([2, 2, 1])
    with col1:
        start_date = st.date_input("From")
    with col2:
        end_date = st.date_input("To")
    with col3:
        st.markdown("<br>", unsafe_allow_html=True)
        refresh = st.button("🔄 Refresh")
    
    # Summary metrics
    st.markdown("### Today's Summary")
    metric_col1, metric_col2, metric_col3, metric_col4 = st.columns(4)
    
    with metric_col1:
        st.metric("Total Staff Detected", "24", "+3")
    with metric_col2:
        st.metric("Average Active Time", "6.5h", "+0.5h")
    with metric_col3:
        st.metric("Peak Activity Hour", "14:00", "")
    with metric_col4:
        st.metric("Idle Time %", "12%", "-3%")
    
    st.markdown("---")
    
    # Charts (you'll integrate your existing analytics here)
    st.markdown("### Activity Over Time")
    # Placeholder - integrate your existing charts
    st.info("📊 Your existing YOLOv8 + Deep SORT analytics will be displayed here")
    
    # Zone-based analytics
    st.markdown("### Zone-Based Activity")
    zone_col1, zone_col2 = st.columns(2)
    
    with zone_col1:
        st.markdown("#### Most Active Zones")
        st.info("Kitchen: 45% activity\nFront Room: 32% activity")
    
    with zone_col2:
        st.markdown("#### Interaction Hotspots")
        st.info("Counter area: 78 interactions\nDesk area: 45 interactions")

elif page == "📈 Reports":
    st.title("📈 Reports & Exports")
    
    st.markdown("### Generate Reports")
    
    report_col1, report_col2 = st.columns(2)
    
    with report_col1:
        st.markdown("#### Report Type")
        report_type = st.selectbox(
            "Select report type",
            ["Daily Summary", "Weekly Summary", "Monthly Summary", "Custom Range"]
        )
        
        if report_type == "Custom Range":
            start_date = st.date_input("Start Date")
            end_date = st.date_input("End Date")
    
    with report_col2:
        st.markdown("#### Export Format")
        export_format = st.selectbox(
            "Select format",
            ["PDF", "CSV", "Excel", "JSON"]
        )
        
        cameras_to_include = st.multiselect(
            "Cameras to include",
            ["All Cameras", "Front Room", "Kitchen", "Outdoor", "Cellar", "2nd room", "Walk in fridge"],
            default=["All Cameras"]
        )
    
    if st.button("📥 Generate Report", use_container_width=True):
        with st.spinner("Generating report..."):
            # Integrate your existing report generation
            st.success("✅ Report generated successfully!")
            st.download_button(
                label="📥 Download Report",
                data="Report content here",  # Your actual report data
                file_name=f"staff_report_{report_type}.{export_format.lower()}",
                mime="application/pdf"
            )
    
    st.markdown("---")
    st.markdown("### Recent Reports")
    st.info("Your previously generated reports will appear here")

elif page == "⚙️ Settings":
    st.title("⚙️ System Settings")
    
    settings_tab1, settings_tab2, settings_tab3 = st.tabs(
        ["🎥 Cameras", "🎯 Zones", "👤 Account"]
    )
    
    with settings_tab1:
        st.markdown("### Camera Configuration")
        
        st.markdown("#### Connected Cameras")
        for camera in cameras:
            with st.expander(f"{camera['name']} - {camera['status']}"):
                enable = st.checkbox(f"Enable {camera['name']}", value=True, key=f"enable_{camera['id']}")
                resolution = st.selectbox(
                    "Resolution",
                    ["1920x1080", "1280x720", "640x480"],
                    key=f"res_{camera['id']}"
                )
                fps = st.slider("FPS", 10, 30, 25, key=f"fps_{camera['id']}")
                
                if st.button(f"Save {camera['name']}", key=f"save_{camera['id']}"):
                    st.success(f"✅ Settings saved for {camera['name']}")
    
    with settings_tab2:
        st.markdown("### Zone Configuration")
        st.info("🎯 Use the canvas below to draw activity zones on camera feeds")
        
        selected_camera_for_zones = st.selectbox(
            "Select camera to configure zones",
            [cam['name'] for cam in cameras]
        )
        
        st.markdown("#### Zone Drawing Tool")
        st.info("📌 Your existing zone drawing tool will be integrated here")
        
        # Integrate your existing zone configuration UI
    
    with settings_tab3:
        st.markdown("### Account Settings")
        
        user = get_current_user()
        
        st.markdown("#### Profile")
        st.text_input("Username", value=user['username'], disabled=True)
        st.text_input("Name", value=user['name'])
        st.text_input("Role", value=user['role'], disabled=True)
        
        st.markdown("#### Change Password")
        with st.form("change_password_form"):
            old_password = st.text_input("Current Password", type="password")
            new_password = st.text_input("New Password", type="password")
            confirm_password = st.text_input("Confirm New Password", type="password")
            
            if st.form_submit_button("🔒 Change Password"):
                if new_password == confirm_password:
                    # Integrate your password change logic
                    st.success("✅ Password changed successfully!")
                else:
                    st.error("❌ Passwords don't match")

# Footer
st.markdown("---")
st.caption("🤖 AI Staff Monitoring System v2.0 | Powered by YOLOv8 + Deep SORT")