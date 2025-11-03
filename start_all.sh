#!/bin/bash
# Start MediaMTX
mediamtx &

# Start the bridge
python /app/nest_bridge/bridge.py &

# Start AI tracker
python /app/tracker/main.py
