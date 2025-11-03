Step 1: Running the Application
Launch the application:

bash
python main.py
Initial setup in the GUI:

The application starts in "Configuration Mode"
You'll see the video feed on the left panel

Step 2: Configuring ROIs (Regions of Interest)
Draw ROIs:

Make sure you're in Configuration Mode (default)
Left-click on the video to create points for your ROI
Right-click to complete the ROI polygon

Assign ROI types:
Click "Add Staff ROI" to mark an area as staff zone
Click "Add Customer ROI" to mark an area as customer zone

You can create multiple ROIs of each type
Reset if needed:
Use "Reset ROIs" if you make a mistake

Step 3: Video Source Selection
Choose video source:

Select from Webcam, Video File, or RTSP Stream
For RTSP, enter the stream URL
For video file, click "Browse" to select your video file

Step 4: Start Processing
Switch to Tracking Mode:

Click the "Tracking Mode" button
Start processing:
Click "Start Processing" to begin tracking and analysis

Step 5: Monitor the Tracking
View real-time tracking:

Staff will be shown with colored boxes (yellow for active, purple for interaction, red for idle)
Customers will be shown with green boxes
Trails show movement paths

Monitor statistics:

Check the "Real-time Statistics" panel for counts of staff, customers, and their states
View the "Performance Data" tab for detailed staff performance metrics
View analytics charts:

The timeline chart shows activity distribution over time
The pie chart shows overall activity percentages

Step 6: Export Data
Export results:

Click "Export Data" to save performance reports
Select a directory to save the data
The system will generate JSON, CSV files, and visualizations

Step 7: Stop Processing
End the session:

Click "Stop Processing" when done
The application will generate final reports


RTSP converted from the Live Youtube Video : 
https://manifest.googlevideo.com/api/manifest/hls_playlist/expire/1758834557/ei/HVvVaOLIKa_6xN8PufydWQ/ip/202.47.45.205/id/N5VvslhWmtY.1/itag/96/source/yt_live_broadcast/requiressl/yes/ratebypass/yes/live/1/sgoap/gir%3Dyes%3Bitag%3D140/sgovp/gir%3Dyes%3Bitag%3D137/rqh/1/hls_chunk_host/rr7---sn-jtcxg-3ipee.googlevideo.com/xpc/EgVo2aDSNQ%3D%3D/playlist_duration/30/manifest_duration/30/bui/ATw7iSWnyWXPYkMKeqUqOg74Cdh0pvsyOA-Kfffy74-Qen821ScWljNNRMRltgSS-Wiy2u4aKeqg4lgH/spc/hcYD5RIAi7qsmUsiuO-75IcFSCzrY3y94PsRnb8t2pcok8P4NINEzoLurjgRrF-GnBE/vprv/1/playlist_type/DVR/initcwndbps/520000/met/1758812958,/mh/u-/mm/44/mn/sn-jtcxg-3ipee/ms/lva/mv/m/mvi/7/pl/24/rms/lva,lva/dover/11/pacing/0/keepalive/yes/fexp/51331020,51552689,51565116,51565681,51580968/mt/1758812473/sparams/expire,ei,ip,id,itag,source,requiressl,ratebypass,live,sgoap,sgovp,rqh,xpc,playlist_duration,manifest_duration,bui,spc,vprv,playlist_type/sig/AJfQdSswRAIgKr63X2aulohD_UITUxnyP43mbKt703D6f8JuG4qwKnACIHd0T4JYUfuKMZvbIb3r_PbH-0WqPRa4GGHG7vRVmgdC/lsparams/hls_chunk_host,initcwndbps,met,mh,mm,mn,ms,mv,mvi,pl,rms/lsig/APaTxxMwRQIgI2rpmblP4eqIdIVhPJj9ASjZ_S2c2pCo_pHox6MHmJkCIQCzQF17cRDWHRhRS9LJlzPJ4X0Tep5cZxwhO831mI0ulA%3D%3D/playlist/index.m3u8