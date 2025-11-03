
# CCTV AI Analytics Dashboard

This application provides **real-time staff and customer analytics** using CCTV, RTSP streams, or video files. It allows you to configure regions of interest (ROIs), track staff and customers, monitor interactions, and generate performance reports.

## Features

- Real-time video analytics from Webcam, Video Files, or RTSP streams
- ROI configuration for **Staff Zones** and **Customer Zones**
- Staff activity detection: Active, Idle, and Interaction states
- Customer tracking with movement trails
- Real-time statistics and performance metrics
- Analytics charts: Timeline & Activity Distribution
- Export results in **JSON, CSV, and visualizations**

## Installation

1. Clone the repository:git clone https://github.com/your-repo/STAFF_MONITORING.gitcd STAFF_MONITORING
2. Install dependencies:pip install -r requirements.txt
3. Run the application:
   python main.py

## 📌 Usage Guide

**Step 1: Launch the Application**Run: python main.py

- The app starts in **Configuration Mode**
- Left panel shows the video feed

**Step 2: Configure ROIs (Regions of Interest)**

- Draw ROI: Left-click to create points, Right-click to close the polygon
- Assign ROI types: Staff ROI → staff zone, Customer ROI → customer zone
- Multiple ROIs can be created
- Use Reset ROIs to clear mistakes

**Step 3: Select Video Source**

- Webcam
- Video File (browse to select file)
- RTSP Stream (enter RTSP URL)

**Step 4: Start Processing**

- Switch to Tracking Mode
- Click Start Processing

**Step 5: Monitor Tracking**

- Visualization: Staff → Yellow (active), Purple (interaction), Red (idle); Customers → Green; Trails indicate movement
- Real-time Statistics Panel: Staff count, Customer count, Activity states
- Performance Data Tab: Detailed staff performance metrics
- Analytics Charts: Timeline chart (activity over time), Pie chart (activity distribution)

**Step 6: Export Data**

- Click Export Data
- Choose directory
- Exports include JSON files, CSV reports, and Visualizations

**Step 7: Stop Processing**

- Click Stop Processing
- Final reports are automatically generated

## 📂 Output Files

- JSON → structured data logs
- CSV → tabular reports
- Charts → timeline & activity pie charts

## ⚡ Requirements

- Python 3.8+
- GPU recommended (CUDA support for real-time performance)
- Libraries: see requirements.txt

## 📌 Notes

- Works with RTSP streams, video files, and webcams
- ROI setup is required before starting processing
- GPU acceleration significantly improves performance


RTSP link for testing, converted from a live YouTube video :


https://manifest.googlevideo.com/api/manifest/hls_playlist/expire/1758834557/ei/HVvVaOLIKa_6xN8PufydWQ/ip/202.47.45.205/id/N5VvslhWmtY.1/itag/96/source/yt_live_broadcast/requiressl/yes/ratebypass/yes/live/1/sgoap/gir%3Dyes%3Bitag%3D140/sgovp/gir%3Dyes%3Bitag%3D137/rqh/1/hls_chunk_host/rr7---sn-jtcxg-3ipee.googlevideo.com/xpc/EgVo2aDSNQ%3D%3D/playlist_duration/30/manifest_duration/30/bui/ATw7iSWnyWXPYkMKeqUqOg74Cdh0pvsyOA-Kfffy74-Qen821ScWljNNRMRltgSS-Wiy2u4aKeqg4lgH/spc/hcYD5RIAi7qsmUsiuO-75IcFSCzrY3y94PsRnb8t2pcok8P4NINEzoLurjgRrF-GnBE/vprv/1/playlist_type/DVR/initcwndbps/520000/met/1758812958,/mh/u-/mm/44/mn/sn-jtcxg-3ipee/ms/lva/mv/m/mvi/7/pl/24/rms/lva,lva/dover/11/pacing/0/keepalive/yes/fexp/51331020,51552689,51565116,51565681,51580968/mt/1758812473/sparams/expire,ei,ip,id,itag,source,requiressl,ratebypass,live,sgoap,sgovp,rqh,xpc,playlist_duration,manifest_duration,bui,spc,vprv,playlist_type/sig/AJfQdSswRAIgKr63X2aulohD_UITUxnyP43mbKt703D6f8JuG4qwKnACIHd0T4JYUfuKMZvbIb3r_PbH-0WqPRa4GGHG7vRVmgdC/lsparams/hls_chunk_host,initcwndbps,met,mh,mm,mn,ms,mv,mvi,pl,rms/lsig/APaTxxMwRQIgI2rpmblP4eqIdIVhPJj9ASjZ_S2c2pCo_pHox6MHmJkCIQCzQF17cRDWHRhRS9LJlzPJ4X0Tep5cZxwhO831mI0ulA%3D%3D/playlist/index.m3u8
