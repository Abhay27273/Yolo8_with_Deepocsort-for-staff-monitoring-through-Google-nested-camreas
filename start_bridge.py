"""
Start the Nest to RTSP Bridge Server
Run this script to start the bridge service
"""

import sys
import os

# Add parent directory to path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from nest_bridge.bridge_server import main

if __name__ == '__main__':
    main()
