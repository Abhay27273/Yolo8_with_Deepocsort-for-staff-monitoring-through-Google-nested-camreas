import cv2
import psutil
from datetime import datetime, timedelta
import time
import os
import random
import math
import json
import csv
import matplotlib
matplotlib.use('Agg')  # Use non-interactive backend
import matplotlib.pyplot as plt
import numpy as np
import sys
import platform
from pathlib import Path
import torch
import io
from PIL import Image
import seaborn as sns
import pandas as pd
from collections import deque, defaultdict
import torch.backends.cudnn as cudnn
import warnings
import threading
from queue import Queue
from nest_bridge.bridge import NestBridge
from nest_bridge.sdm_api import SmartDeviceManagementAPI
from nest_bridge.google_auth import get_credentials
from nest_bridge.webrtc_client import WebRtcStreamer
from nest_bridge.bridge_server import BridgeServer
from aiortc.contrib.media import MediaStreamError
import av
import asyncio
import logging

# Set up logging for debugging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Configure WebRTC settings with error handling
try:
    # Enhanced jitter buffer settings
    if hasattr(WebRtcStreamer, 'JITTER_BUFFER_DELAY'):
        WebRtcStreamer.JITTER_BUFFER_DELAY = 2000  # 2 seconds for better stability
    if hasattr(WebRtcStreamer, 'MAX_QUEUE_SIZE'):
        WebRtcStreamer.MAX_QUEUE_SIZE = 120  # Larger buffer
    if hasattr(WebRtcStreamer, 'KEYFRAME_INTERVAL'):
        WebRtcStreamer.KEYFRAME_INTERVAL = 3  # Request keyframe every 3 seconds
except Exception as e:
    logger.warning(f"Could not configure WebRTC settings: {e}")

# Custom error-resilient H264 decoder
def create_decoder_with_error_handling():
    """Create H264 decoder with robust error handling"""
    try:
        codec = av.CodecContext.create('h264', 'r')
        codec.options = {
            'err_detect': 'ignore_err',  # More lenient error detection
            'skip_loop_filter': 48,      # Skip deblocking on error
            'skip_idct': 48,             # Skip IDCT on error
            'skip_frame': 0,             # Don't skip frames by default
            'strict': -2,                # Be less strict
            'flags': 'low_delay',        # Low delay mode
            'flags2': 'fast'             # Fast decoding
        }
        codec.thread_count = 2  # Use 2 threads for decoding
        return codec
    except Exception as e:
        logger.error(f"Error creating decoder: {e}")
        return None

# Frame quality checker
class FrameQualityChecker:
    """Check frame quality and detect corruption"""
    def __init__(self):
        self.consecutive_errors = 0
        self.max_consecutive_errors = 5
        self.last_good_frame = None
        
    def check_frame(self, frame):
        """Check if frame is valid"""
        if frame is None:
            self.consecutive_errors += 1
            return False, self.last_good_frame
            
        try:
            # Check frame dimensions
            if not hasattr(frame, 'shape') or len(frame.shape) != 3:
                self.consecutive_errors += 1
                return False, self.last_good_frame
                
            # Check for corrupted data (all black or all white)
            mean_val = np.mean(frame)
            if mean_val < 5 or mean_val > 250:
                self.consecutive_errors += 1
                logger.warning(f"Suspicious frame detected (mean={mean_val})")
                return False, self.last_good_frame
                
            # Frame is good
            self.consecutive_errors = 0
            self.last_good_frame = frame.copy()
            return True, frame
            
        except Exception as e:
            logger.error(f"Error checking frame quality: {e}")
            self.consecutive_errors += 1
            return False, self.last_good_frame
            
    def should_reset_decoder(self):
        """Check if decoder should be reset"""
        return self.consecutive_errors >= self.max_consecutive_errors

# Frame buffer with smoothing
class FrameBuffer:
    """Buffer frames to smooth out network jitter"""
    def __init__(self, max_size=10):
        self.frames = deque(maxlen=max_size)
        self.timestamps = deque(maxlen=max_size)
        
    def add_frame(self, frame, timestamp):
        """Add frame to buffer"""
        if frame is not None:
            self.frames.append(frame.copy())
            self.timestamps.append(timestamp)
            
    def get_frame(self):
        """Get next frame from buffer"""
        if len(self.frames) > 0:
            return self.frames.popleft()
        return None
        
    def clear(self):
        """Clear buffer"""
        self.frames.clear()
        self.timestamps.clear()

# Initialize global instances
frame_quality_checker = FrameQualityChecker()
frame_buffer = FrameBuffer(max_size=15)

# Suppress specific matplotlib warnings
warnings.filterwarnings("ignore", category=UserWarning, message="Starting a Matplotlib GUI outside of the main thread")

# limit the number of cpus used by high performance libraries
os.environ["OMP_NUM_THREADS"] = "1"
os.environ["OPENBLAS_NUM_THREADS"] = "1"
os.environ["MKL_NUM_THREADS"] = "1"
os.environ["VECLIB_MAXIMUM_THREADS"] = "1"
os.environ["NUMEXPR_NUM_THREADS"] = "1"
os.environ['OPENCV_OPENGL_WINDOW'] = 'false'

FILE = Path(__file__).resolve()
ROOT = FILE.parents[0]  # yolov5 strongsort root directory
WEIGHTS = ROOT / 'weights'

if str(ROOT) not in sys.path:
    sys.path.append(str(ROOT))  # add ROOT to PATH
if str(ROOT / 'yolov8') not in sys.path:
    sys.path.append(str(ROOT / 'yolov8'))  # add yolov5 ROOT to PATH
if str(ROOT / 'trackers' / 'strongsort') not in sys.path:
    sys.path.append(str(ROOT / 'trackers' / 'strongsort'))  # add strong_sort ROOT to PATH

ROOT = Path(os.path.relpath(ROOT, Path.cwd()))  # relative

from yolov8.ultralytics.nn.autobackend import AutoBackend
from yolov8.ultralytics.yolo.data.dataloaders.stream_loaders import LoadImages, LoadStreams
from yolov8.ultralytics.yolo.data.utils import IMG_FORMATS, VID_FORMATS
from yolov8.ultralytics.yolo.utils import DEFAULT_CFG, LOGGER, SETTINGS, callbacks, colorstr, ops
from yolov8.ultralytics.yolo.utils.checks import check_file, check_imgsz, print_args, check_requirements
from yolov8.ultralytics.yolo.utils.files import increment_path
from yolov8.ultralytics.yolo.utils.torch_utils import select_device
from yolov8.ultralytics.yolo.utils.ops import Profile, non_max_suppression, scale_boxes, process_mask, process_mask_native
from yolov8.ultralytics.yolo.data.augment import LetterBox
from yolov8.ultralytics.yolo.utils.plotting import Annotator, colors, save_one_box

from trackers.multi_tracker_zoo import create_tracker

from PyQt5.QtWidgets import (
    QApplication, QMainWindow, QVBoxLayout, QHBoxLayout, QWidget,
    QPushButton, QLabel, QComboBox, QGroupBox, QTextEdit, QFileDialog,
    QSpinBox, QDoubleSpinBox, QCheckBox, QTabWidget, QTableWidget,
    QTableWidgetItem, QHeaderView, QMessageBox, QProgressBar, QSplitter,
    QSizePolicy, QFrame, QGridLayout, QLineEdit, QAction, QMenu, QToolBar,
    QDialog, QDateEdit, QCalendarWidget, QDialogButtonBox, QFormLayout, QScrollArea
)
from PyQt5.QtCore import Qt, QThread, pyqtSignal, pyqtSlot, QTimer, QPoint, QSize, QDate
from PyQt5.QtGui import QImage, QPixmap, QFont, QIcon, QPainter, QPen, QColor, QPalette, QKeySequence

# Constants
CONFIG_MODE = 0
TRACKING_MODE = 1
MOVEMENT_THRESHOLD = 2  # Pixels movement to be considered active
IDLE_TIME_THRESHOLD = 3  # Seconds to be considered idle
INTERACTION_DISTANCE = 200  # Pixels for interaction detection (1.3 feet ka x)
INTERACTION_DURATION_THRESHOLD = 3  # Minimum seconds for valid interaction

# Color constants
RED = (0, 0, 200)
BLACK = (0, 0, 0)
BLUE = (255, 0, 0)
GRAY = (50, 50, 50)
GREEN = (0, 150, 0)
YELLOW = (42, 200, 200)
WHITE = (255, 255, 255)
PALETTE = (2 ** 11 - 1, 2 ** 15 - 1, 2 ** 20 - 1)


class DiscoveryThread(QThread):
    """Thread to discover Nest cameras without freezing the GUI."""
    devices_discovered = pyqtSignal(list)
    discovery_failed = pyqtSignal(str)
    
    def __init__(self, parent=None):
        super().__init__(parent)
        
    def run(self):
        try:
            # Get credentials and create API client
            credentials = get_credentials()
            api = SmartDeviceManagementAPI(credentials)
            
            # Get list of devices
            devices = api.list_devices()
            
            # Filter for cameras and extract relevant info
            cameras = []
            for device in devices:
                if device['type'].endswith('.camera'):
                    camera_info = {
                        'id': device['name'],
                        'name': device.get('traits', {}).get('Info', {}).get('customName', 'Unknown Camera')
                    }
                    cameras.append(camera_info)
            
            self.devices_discovered.emit(cameras)
            
        except Exception as e:
            self.discovery_failed.emit(str(e))

    def __init__(self, parent=None):
        super().__init__(parent)
        self.main_window = parent

    def run(self):
        try:
            # Initialize the bridge if it doesn't exist
            if self.main_window.nest_bridge is None:
                self.main_window.nest_bridge = NestBridge()
            
            # Discover devices and emit the result
            devices = self.main_window.nest_bridge.discover_devices()
            device_list = [{'name': name, 'id': dev_id} for name, dev_id in devices.items()]
            self.devices_discovered.emit(device_list)
        except Exception as e:
            import traceback
            traceback.print_exc()
            self.discovery_failed.emit(f"Failed to discover devices: {e}")


class TrackingBackend:
    def __init__(self):
        self.roi_points = []
        self.current_roi = []
        self.rois = []  # List of dictionaries: {'points': [], 'type': 'staff' or 'customer'}
        self.drawing_roi = False
        self.roi_completed = False
        self.object_classifications = {}  # Track ID to classification mapping
        self.object_positions = {}  # Track ID to position history
        self.object_states = {}  # Track ID to state (active, idle, interaction)
        
        # Staff time tracking
        self.staff_time_data = {}
        self.daily_summaries = {}
        self.staff_last_active_time = {}  # Track last active time for idle detection
        
        # Zone time tracking
        self.zone_times = defaultdict(lambda: defaultdict(list))  # {track_id: {zone_id: [(entry_time, exit_time)]}}
        self.current_zone = {}  # Current zone for each track ID
        self.zone_counter = 1  # Unique ID for each zone
        
        # Person tracking for behavior-based classification
        self.person_tracks = {}  # {track_id: {movement_history, zone_times, classification, etc}}
        self.interaction_distance = 150  # pixels for interaction detection
        self.staff_movement_threshold = 100  # pixels per 3 seconds to be considered staff
        self.classification_delay = 3.0  # seconds before auto-classifying
        self.current_interaction_count = 0  # Track current interactions for UI
        
        # Interaction tracking
        self.interactions = defaultdict(lambda: defaultdict(list))  # {(staff_id, customer_id): [start_time, end_time]}
        self.ongoing_interactions = {}  # {(staff_id, customer_id): start_time}
        
        # Program state
        self.program_state = CONFIG_MODE  # Start in configuration mode
        
        # Video source
        self.video_source = ''
        
        # Data structures for tracking visualization
        self.data_deque = {}
        self.location_data_deque = {}
        self.id_start_times = {}
        
        # Peak hours tracking
        self.hourly_activity = defaultdict(lambda: {
            'staff_count': 0,
            'customer_count': 0,
            'interaction_count': 0,
            'active_time': 0
        })
        self.current_hour = datetime.now().hour
        
        # Weekly data storage
        self.weekly_data = defaultdict(list)
        
    def compute_color_for_labels(self, label):
        if label == 0:  # person
            color = (85, 45, 255)
        elif label == 2:  # Car
            color = (222, 82, 175)
        elif label == 3:  # Motobike
            color = (0, 204, 255)
        elif label == 5:  # Bus
            color = (0, 149, 255)
        else:
            color = [int((p * (label ** 2 - label + 1)) % 255) for p in PALETTE]
        return tuple(color)

    def resize_img(self, img, target_size):
        height, width = img.shape[:2]
        if width > height:
            new_width = target_size
            new_height = int(height * (target_size / width))
        else:
            new_height = target_size
            new_width = int(width * (target_size / height))

        resized_img = cv2.resize(img, (new_width, new_height))
        return resized_img

    def fill_polygon_with_transparency(self, img, points, color, alpha):
        overlay = img.copy()
        cv2.fillPoly(overlay, [np.array(points, dtype=np.int32)], color)
        cv2.addWeighted(overlay, alpha, img, 1 - alpha, 0, img)
        return img

    def draw_3d_oval_5skip(self, img, location_deque, color, layers=1, opacity=0.01, skip_interval=20):
        overlay = img.copy()
        for idx, center in enumerate(location_deque):
            if (idx + 1) % skip_interval == 0:
                inner_w, inner_h = 15, 6
                cv2.ellipse(overlay, center, (inner_w, inner_h), 0, 0, 360, color, -1)
                i = 1
                outer_w, outer_h = inner_w + i * 10, inner_h + i * 2
                cv2.ellipse(overlay, center, (outer_w, outer_h), 0, 0, 360,
                            (color[0], color[1], max(0, color[2] - i * 20)), 2)
        cv2.addWeighted(overlay, opacity, img, 1 - opacity, 0, img)

    def draw_3d_oval(self, img, center, radius, color, layers=1, opacity=0.01):
        overlay = img.copy()
        inner_w = 25 * 2
        inner_h = 13
        
        cv2.ellipse(overlay, (center[0], center[1]), (inner_w, inner_h), 0, 0, 360,
                    (color[0], color[1], color[2]), -1)

        for i in range(1, layers + 1):
            outer_w = inner_w + i * 10
            outer_h = inner_h + i * 2
            cv2.ellipse(overlay, (center[0], center[1]), (outer_w, outer_h), 0, 0, 360,
                        (color[0], color[1], max(0, color[2] - i * 20)), 2)

        cv2.addWeighted(overlay, opacity, img, 1 - opacity, 0, img)
                
    def draw_boxes(self, img, full_vid_path, all_frame_count, bbox, names, count, object_id, identities=None, offset=(0, 0)):
        font = cv2.FONT_HERSHEY_SIMPLEX
        
        for key in list(self.data_deque):
            if key not in identities:
                self.data_deque.pop(key)
        
        for key in list(self.location_data_deque):
            if key not in identities:
                self.location_data_deque.pop(key)
            
        for i, box in enumerate(bbox):
            x1, y1, x2, y2 = [int(i) for i in box]
            x1 += offset[0]
            x2 += offset[0]
            y1 += offset[1]
            y2 += offset[1]
    
            center = (int((x1+x2)/2), int(y2))
            location_center = (int((x2+x1)/ 2), int(y2))

            id = int(identities[i]) if identities is not None else 0
            
            if id not in self.data_deque:  
                self.data_deque[id] = deque(maxlen=25) 

            if id not in self.location_data_deque:  
                self.location_data_deque[id] = deque(maxlen=500) 

            color = self.compute_color_for_labels(object_id[i])
            obj_name = names[object_id[i]]
            label = '{}{:d}'.format("", id) + ":"+ '%s' % (obj_name)
            
            self.data_deque[id].appendleft(center)
            self.location_data_deque[id].appendleft(location_center)
            
            self.draw_3d_oval(img, location_center, radius=35, color=(0,200,0), layers=1, opacity=0.1)
            self.draw_3d_oval_5skip(img, self.location_data_deque[id], color=(255, 255, 255), layers=1, opacity=0.1, skip_interval=5)

            classification = self.object_classifications.get(id, "unknown")
            state = self.object_states.get(id, "active")
            
            if classification == "staff":
                if state == "active":
                    color = (0, 255, 0)  # Green for active staff
                    state_label = "Active"
                elif state == "interaction":
                    color = (0, 255, 255)  # Yellow for interaction
                    state_label = "Interaction"
                elif state == "idle":
                    color = (0, 165, 255)  # Orange for idle
                    state_label = "Idle"
                else:
                    color = (0, 255, 0)  # Default green
                    state_label = "Active"
                label = f'Staff-{id} ({state_label})'
            elif classification == "customer":
                if state == "interaction":
                    color = (255, 0, 255)  # Magenta when interacting with staff
                    label = f'Customer-{id} (Interacting)'
                else:
                    color = (255, 0, 0)  # Blue for customers
                    label = f'Customer-{id}'
            else:
                color = (128, 128, 128)  # Gray for unknown
                label = f'Person-{id}'

            self.ui_box(box, id, img, BLACK, label=label, color=color, line_thickness=2)
    
            for j in range(1, len(self.data_deque[id])):
                if self.data_deque[id][j - 1] is None or self.data_deque[id][j] is None:
                    continue
                
                thickness = int(np.sqrt(64 / float(j + j)) * 3.5)

        return img

    def ui_box(self, x, id, img, text_color, color=None, label=None, line_thickness=None):
        tl = line_thickness or 3
        c1, c2 = (int(x[0]), int(x[1])), (int(x[2]), int(x[3]))
        conf = random.randint(89, 98)

        # Use instance variables
        if id not in self.id_start_times:
            self.id_start_times[id] = time.time()
            if self.object_classifications.get(id) == "staff":
                self.staff_last_active_time[id] = time.time()

        elapsed_seconds = int(time.time() - self.id_start_times[id])
        minutes = elapsed_seconds // 60
        seconds = elapsed_seconds % 60

        padding = 40
        text_y_offset = 500 + c1[1] + padding

        if text_y_offset + (4 * padding) > c2[1]:
            text_y_offset = c2[1] - (4 * padding)

        cv2.putText(img, f'ID {id}', (10 + c1[0], text_y_offset),
                    0, tl / 3, [225, 255, 255], thickness=2, lineType=cv2.LINE_AA)
        text_y_offset += padding

        cv2.putText(img, f'0.{conf} %', (10 + c1[0], text_y_offset),
                    0, tl / 3, [225, 255, 255], thickness=2, lineType=cv2.LINE_AA)
        text_y_offset += padding

        cv2.putText(img, f'Duration {minutes:02}:{seconds:02}', (10 + c1[0], text_y_offset),
                    0, tl / 3, [225, 255, 255], thickness=2, lineType=cv2.LINE_AA)
        text_y_offset += padding

        if label:
            cv2.putText(img, label, (10 + c1[0], text_y_offset),
                        0, tl / 3, [225, 255, 255], thickness=2, lineType=cv2.LINE_AA)
            tf = max(tl - 1, 4)
            t_size = cv2.getTextSize(label, 0, fontScale=tl / 3, thickness=tf)[0]
            img = self.draw_border(img, (c1[0], c1[1] - t_size[1] - 3),
                            (c1[0] + t_size[0], c1[1] + 3), color, 1, 4, 2)
            cv2.putText(img, label, (c1[0], c1[1] - 2),
                        0, tl / 3, text_color, thickness=2, lineType=cv2.LINE_AA)

        # Use the color parameter for the rectangle (FIX: was hardcoded to green)
        box_color = color if color is not None else (0, 255, 0)
        cv2.rectangle(img, c1, c2, box_color, thickness=tl, lineType=cv2.LINE_AA)

        return img

    def draw_border(self, img, pt1, pt2, color, thickness, r, d):
        x1,y1 = pt1
        x2,y2 = pt2
        # Top left
        cv2.line(img, (x1 + r, y1), (x1 + r + d, y1), color, thickness)
        cv2.line(img, (x1, y1 + r), (x1, y1 + r + d), color, thickness)
        cv2.ellipse(img, (x1 + r, y1 + r), (r, r), 180, 0, 90, color, thickness)
        # Top right
        cv2.line(img, (x2 - r, y1), (x2 - r - d, y1), color, thickness)
        cv2.line(img, (x2, y1 + r), (x2, y1 + r + d), color, thickness)
        cv2.ellipse(img, (x2 - r, y1 + r), (r, r), 270, 0, 90, color, thickness)
        # Bottom left
        cv2.line(img, (x1 + r, y2), (x1 + r + d, y2), color, thickness)
        cv2.line(img, (x1, y2 - r), (x1, y2 - r - d), color, thickness)
        cv2.ellipse(img, (x1 + r, y2 - r), (r, r), 90, 0, 90, color, thickness)
        # Bottom right
        cv2.line(img, (x2 - r, y2), (x2 - r - d, y2), color, thickness)
        cv2.line(img, (x2, y2 - r), (x2, y2 - r - d), color, thickness)
        cv2.ellipse(img, (x2 - r, y2 - r), (r, r), 0, 0, 90, color, thickness)

        cv2.rectangle(img, (x1 + r, y1), (x2 - r, y2), color, -1, cv2.LINE_AA)
        cv2.rectangle(img, (x1, y1 + r), (x2, y2 - r - d), color, -1, cv2.LINE_AA)
        
        cv2.circle(img, (x1 +r, y1+r), 2, color, 5)
        cv2.circle(img, (x2 -r, y1+r), 2, color, 5)
        cv2.circle(img, (x1 +r, y2-r), 2, color, 5)
        cv2.circle(img, (x2 -r, y2-r), 2, color, 5)
        
        return img

    def is_point_in_roi(self, point, roi):
        if len(roi) < 3:
            return False
        return cv2.pointPolygonTest(np.array(roi), point, False) >= 0

    def calculate_distance(self, point1, point2):
        return math.sqrt((point1[0] - point2[0])**2 + (point1[1] - point2[1])**2)

    def update_object_states(self, identities, bbox_xyxy):
        current_centers = {}
        current_bottom_centers = {}
        current_time = time.time()
        
        for i, box in enumerate(bbox_xyxy):
            id = int(identities[i])
            x1, y1, x2, y2 = [int(i) for i in box]
            # Use bottom center instead of center for more accurate positioning
            bottom_center = (int((x1+x2)/2), int(y2))
            
            current_bottom_centers[id] = bottom_center
            
            if id not in self.object_positions:
                self.object_positions[id] = deque(maxlen=10)
            
            if id not in self.object_states:
                self.object_states[id] = "active"
                if self.object_classifications.get(id) == "staff":
                    self.staff_last_active_time[id] = current_time
                    
            self.object_positions[id].append(bottom_center)  # Store bottom center

        staff_ids = [id for id in current_bottom_centers if self.object_classifications.get(id) == "staff"]
        customer_ids = [id for id in current_bottom_centers if self.object_classifications.get(id) == "customer"]
        
        for sid in staff_ids:
            if len(self.object_positions.get(sid, [])) < 2:
                continue
                
            prev_pos = self.object_positions[sid][-2]
            curr_pos = self.object_positions[sid][-1]
            
            movement = self.calculate_distance(prev_pos, curr_pos)
            
            if movement > MOVEMENT_THRESHOLD:
                self.object_states[sid] = "active"
                self.staff_last_active_time[sid] = current_time
                continue
                
            staff_bottom = current_bottom_centers.get(sid)
            if staff_bottom is None:
                continue
                
            min_distance = float('inf')
            for cid in customer_ids:
                customer_bottom = current_bottom_centers.get(cid)
                if customer_bottom is None:
                    continue
                    
                dist = self.calculate_distance(staff_bottom, customer_bottom)
                if dist < min_distance:
                    min_distance = dist
                    
            if min_distance < INTERACTION_DISTANCE:
                self.object_states[sid] = "interaction"
                self.staff_last_active_time[sid] = current_time
                continue
                
            last_active = self.staff_last_active_time.get(sid, current_time)
            if current_time - last_active > IDLE_TIME_THRESHOLD:
                self.object_states[sid] = "idle"

    def update_staff_time_data(self, id, state, frame_time):
        if id not in self.staff_time_data:
            self.staff_time_data[id] = {
                'active_time': 0.0,
                'idle_time': 0.0,
                'interaction_time': 0.0,
                'last_state': state,
                'last_update': time.time(),
                'first_seen': time.time(),
                'last_seen': time.time(),
                'interaction_count': 0,
                'interaction_duration': 0.0
            }
            return
        
        current_time = time.time()
        elapsed = current_time - self.staff_time_data[id]['last_update']
        self.staff_time_data[id]['last_update'] = current_time
        self.staff_time_data[id]['last_seen'] = current_time
        
        valid_states = ["active", "idle", "interaction"]
        if state not in valid_states:
            state = self.staff_time_data[id]['last_state']
        
        prev_state = self.staff_time_data[id]['last_state']
        
        if prev_state == "active":
            self.staff_time_data[id]['active_time'] += elapsed
        elif prev_state == "idle":
            self.staff_time_data[id]['idle_time'] += elapsed
        elif prev_state == "interaction":
            self.staff_time_data[id]['interaction_time'] += elapsed
        
        self.staff_time_data[id]['last_state'] = state

    def classify_person_by_behavior(self, track_id, bbox, current_time):
        """Classify person as staff or customer based on behavior patterns"""
        # Get bottom center for tracking
        x1, y1, x2, y2 = [int(i) for i in bbox]
        bottom_center = (int((x1+x2)/2), int(y2))
        
        # Initialize track if new
        if track_id not in self.person_tracks:
            self.person_tracks[track_id] = {
                'positions': deque(maxlen=90),  # Track last 3 seconds at 30fps
                'first_seen': current_time,
                'classification': 'unknown',
                'staff_zone_time': 0.0,
                'customer_zone_time': 0.0,
                'last_position': None
            }
        
        track = self.person_tracks[track_id]
        
        # Store position with timestamp
        track['positions'].append((bottom_center[0], bottom_center[1], current_time))
        track['last_position'] = bottom_center
        
        # Check if in staff/customer zones
        in_staff_zone = False
        in_customer_zone = False
        
        for roi in self.rois:
            if self.is_point_in_roi(bottom_center, roi['points']):
                if roi['type'] == 'staff':
                    in_staff_zone = True
                    track['staff_zone_time'] += 0.033  # ~30fps
                elif roi['type'] == 'customer':
                    in_customer_zone = True
                    track['customer_zone_time'] += 0.033
                break
        
        # Calculate recent movement (sliding window of last 3 seconds)
        recent_movement = 0.0
        if len(track['positions']) >= 2:
            # Calculate total movement over recent positions
            for i in range(1, len(track['positions'])):
                x1, y1, _ = track['positions'][i-1]
                x2, y2, _ = track['positions'][i]
                distance = np.sqrt((x2 - x1)**2 + (y2 - y1)**2)
                recent_movement += distance
        
        time_since_first_seen = current_time - track['first_seen']
        
        # IMMEDIATE CLASSIFICATION for obvious cases (after just 10 frames = 0.3 seconds)
        if len(track['positions']) >= 10 and track['classification'] == 'unknown':
            # Very high movement = definitely staff (walking, serving)
            if recent_movement > 150:  # Increased threshold - staff move A LOT
                track['classification'] = 'staff'
                logger.info(f"Track {track_id} IMMEDIATELY classified as STAFF (high movement: {recent_movement:.1f} pixels)")
                return 'staff'
            # Very low movement = likely customer (seated, minimal body movement)
            elif recent_movement < 25:  # Decreased threshold - customers are very stationary
                track['classification'] = 'customer'
                logger.info(f"Track {track_id} IMMEDIATELY classified as CUSTOMER (stationary: {recent_movement:.1f} pixels)")
                return 'customer'
        
        # ZONE-BASED CLASSIFICATION (if ROI zones exist)
        if len(self.rois) > 0 and track['classification'] == 'unknown':
            # Staff: spends significant time in staff zone
            if track['staff_zone_time'] > 1.0:  # Reduced from 2.0 to 1.0 second
                track['classification'] = 'staff'
                logger.info(f"Track {track_id} classified as STAFF (zone-based: {track['staff_zone_time']:.1f}s in staff zone)")
                return 'staff'
            
            # Customer: primarily in customer zone, minimal staff zone time
            elif track['customer_zone_time'] > 1.0 and track['staff_zone_time'] < 0.5:
                track['classification'] = 'customer'
                logger.info(f"Track {track_id} classified as CUSTOMER (zone-based: {track['customer_zone_time']:.1f}s in customer zone)")
                return 'customer'
        
        # MOVEMENT-BASED CLASSIFICATION (after delay period)
        if time_since_first_seen >= self.classification_delay and track['classification'] == 'unknown':
            if len(track['positions']) >= 30:
                # Staff typically move more (serving, working) - walking around constantly
                if recent_movement > 100:  # Increased from 80 - staff are very active
                    track['classification'] = 'staff'
                    logger.info(f"Track {track_id} classified as STAFF (movement-based: {recent_movement:.1f} pixels over 3s)")
                    return 'staff'
                
                # Customers typically stay more stationary (seated/standing at counter)
                elif recent_movement < 50:  # Decreased from 65 - customers don't move much
                    track['classification'] = 'customer'
                    logger.info(f"Track {track_id} classified as CUSTOMER (low movement: {recent_movement:.1f} pixels over 3s)")
                    return 'customer'
        
        # DEFAULT: After 5 seconds, classify based on movement with stricter thresholds
        if time_since_first_seen > 5.0 and track['classification'] == 'unknown':
            # Use movement threshold to decide - be more conservative
            if recent_movement > 90:  # Increased from 70
                track['classification'] = 'staff'
                logger.info(f"Track {track_id} DEFAULT classified as STAFF (timeout, movement: {recent_movement:.1f})")
            else:
                track['classification'] = 'customer'
                logger.info(f"Track {track_id} DEFAULT classified as CUSTOMER (timeout, low movement: {recent_movement:.1f})")
            return track['classification']
        
        return track['classification']

    def detect_staff_customer_interactions(self, identities, bbox_xyxy):
        """Detect interactions between staff and customers"""
        staff_positions = {}
        customer_positions = {}
        
        # Categorize positions
        for i, box in enumerate(bbox_xyxy):
            track_id = int(identities[i])
            classification = self.object_classifications.get(track_id, 'unknown')
            
            x1, y1, x2, y2 = [int(i) for i in box]
            bottom_center = (int((x1+x2)/2), int(y2))
            
            if classification == 'staff':
                staff_positions[track_id] = bottom_center
            elif classification == 'customer':
                customer_positions[track_id] = bottom_center
        
        # Detect interactions
        interaction_count = 0
        for staff_id, staff_pos in staff_positions.items():
            for customer_id, customer_pos in customer_positions.items():
                distance = np.sqrt(
                    (staff_pos[0] - customer_pos[0])**2 +
                    (staff_pos[1] - customer_pos[1])**2
                )
                
                if distance < self.interaction_distance:
                    # Mark both as interacting
                    self.object_states[staff_id] = 'interaction'
                    self.object_states[customer_id] = 'interaction'
                    interaction_count += 1
                    
                    # Log interaction (only first time)
                    if not hasattr(self, '_logged_interactions'):
                        self._logged_interactions = set()
                    
                    interaction_key = (staff_id, customer_id)
                    if interaction_key not in self._logged_interactions:
                        logger.info(f"🤝 Interaction detected: Staff {staff_id} ↔ Customer {customer_id} (distance: {distance:.1f} pixels)")
                        self._logged_interactions.add(interaction_key)
        
        # Reset interaction state for non-interacting people
        for staff_id in staff_positions.keys():
            if staff_id not in [sid for sid, _ in getattr(self, '_logged_interactions', set())]:
                if self.object_states.get(staff_id) == 'interaction':
                    self.object_states[staff_id] = 'active'
        
        return interaction_count

    def track_zone_times(self, identities, bbox_xyxy, frame_time):
        for i, box in enumerate(bbox_xyxy):
            id = int(identities[i])
            x1, y1, x2, y2 = [int(i) for i in box]
            center = (int((x1+x2)/2), int((y1+y2)/2))
            
            current_zone_found = None
            for idx, roi in enumerate(self.rois):
                if self.is_point_in_roi(center, roi['points']):
                    current_zone_found = idx
                    break
            
            if id not in self.current_zone:
                self.current_zone[id] = current_zone_found
                if current_zone_found is not None:
                    self.zone_times[id][current_zone_found].append([frame_time, None])
            else:
                if self.current_zone[id] != current_zone_found:
                    if self.current_zone[id] is not None:
                        for interval in reversed(self.zone_times[id][self.current_zone[id]]):
                            if interval[1] is None:
                                interval[1] = frame_time
                                break
                    
                    self.current_zone[id] = current_zone_found
                    if current_zone_found is not None:
                        self.zone_times[id][current_zone_found].append([frame_time, None])

    def track_interactions(self, identities, bbox_xyxy, frame_time):
        staff_bottom_positions = {}
        customer_bottom_positions = {}
        
        for i, box in enumerate(bbox_xyxy):
            id = int(identities[i])
            classification = self.object_classifications.get(id, "unknown")
            x1, y1, x2, y2 = [int(i) for i in box]
            bottom_center = (int((x1+x2)/2), int(y2))
            
            if classification == "staff":
                staff_bottom_positions[id] = bottom_center
            elif classification == "customer":
                customer_bottom_positions[id] = bottom_center
        
        for sid, spos in staff_bottom_positions.items():
            for cid, cpos in customer_bottom_positions.items():
                dist = self.calculate_distance(spos, cpos)
                if dist < INTERACTION_DISTANCE:
                    key = (sid, cid)
                    if key not in self.ongoing_interactions:
                        self.ongoing_interactions[key] = frame_time
        
        ended_interactions = []
        for key, start_time in self.ongoing_interactions.items():
            sid, cid = key
            if sid not in staff_bottom_positions or cid not in customer_bottom_positions:
                ended_interactions.append(key)
                continue
                
            spos = staff_bottom_positions[sid]
            cpos = customer_bottom_positions[cid]
            dist = self.calculate_distance(spos, cpos)
            
            if dist >= INTERACTION_DISTANCE:
                ended_interactions.append(key)
                duration = frame_time - start_time
                if duration >= INTERACTION_DURATION_THRESHOLD:
                    self.interactions[sid][cid].append((start_time, frame_time))
                    self.staff_time_data[sid]['interaction_count'] += 1
                    self.staff_time_data[sid]['interaction_duration'] += duration
        
        for key in ended_interactions:
            del self.ongoing_interactions[key]

    def update_hourly_activity(self):
        """Update hourly activity tracking"""
        current_hour = datetime.now().hour
        
        # If hour changed, reset for new hour
        if current_hour != self.current_hour:
            self.current_hour = current_hour
        
        # Update current hour stats
        staff_count = len([id for id, cls in self.object_classifications.items() if cls == "staff"])
        customer_count = len([id for id, cls in self.object_classifications.items() if cls == "customer"])
        interaction_count = sum(data['interaction_count'] for data in self.staff_time_data.values())
        active_time = sum(data['active_time'] for data in self.staff_time_data.values())
        
        self.hourly_activity[current_hour]['staff_count'] = max(
            self.hourly_activity[current_hour]['staff_count'], staff_count
        )
        self.hourly_activity[current_hour]['customer_count'] = max(
            self.hourly_activity[current_hour]['customer_count'], customer_count
        )
        self.hourly_activity[current_hour]['interaction_count'] = max(
            self.hourly_activity[current_hour]['interaction_count'], interaction_count
        )
        self.hourly_activity[current_hour]['active_time'] = max(
            self.hourly_activity[current_hour]['active_time'], active_time
        )

    def get_performance_data(self):
        """Get performance data without writing files - for real-time updates"""
        performance_data = []
        current_time = time.time()
        
        for staff_id, data in self.staff_time_data.items():
            # Calculate time since last update for real-time display
            elapsed_real_time = current_time - data['last_update']
            active_time = data['active_time']
            idle_time = data['idle_time']
            interaction_time = data['interaction_time']
            
            # Add current state time if needed
            if data['last_state'] == "active":
                active_time += elapsed_real_time
            elif data['last_state'] == "idle":
                idle_time += elapsed_real_time
            elif data['last_state'] == "interaction":
                interaction_time += elapsed_real_time
            
            total_time = active_time + idle_time + interaction_time
            session_duration = current_time - data['first_seen']
            
            if total_time > 0:
                active_pct = (active_time / total_time) * 100
                idle_pct = (idle_time / total_time) * 100
                interaction_pct = (interaction_time / total_time) * 100
            else:
                active_pct = idle_pct = interaction_pct = 0.0
            
            performance_data.append({
                'staff_id': staff_id,
                'first_seen': datetime.fromtimestamp(data['first_seen']).strftime('%H:%M:%S'),
                'last_seen': datetime.fromtimestamp(data['last_seen']).strftime('%H:%M:%S'),
                'session_duration': round(session_duration / 3600, 2),  # in hours
                'active_pct': round(active_pct, 1),
                'idle_pct': round(idle_pct, 1),
                'interaction_pct': round(interaction_pct, 1),
                'active_time': round(active_time, 1),
                'idle_time': round(idle_time, 1),
                'interaction_time': round(interaction_time, 1),
                'total_time': round(total_time, 1),
                'interaction_count': data['interaction_count'],
                'interaction_duration': round(data['interaction_duration'], 1)
            })
        
        # Sort by staff ID
        performance_data.sort(key=lambda x: x['staff_id'])
        return performance_data

    def get_chart_data(self):
        """Get data for charts to be generated in the main thread"""
        chart_data = {
            'timeline_data': [],
            'pie_data': {},
            'peak_hours_data': dict(self.hourly_activity)
        }
        
        # Prepare timeline data
        current_time = time.time()
        for staff_id, data in self.staff_time_data.items():
            chart_data['timeline_data'].append({
                'staff_id': staff_id,
                'first_seen': datetime.fromtimestamp(data['first_seen']),
                'last_seen': datetime.fromtimestamp(data['last_seen']),
                'active_time': data['active_time'],
                'idle_time': data['idle_time'],
                'interaction_time': data['interaction_time']
            })
        
        # Sort by staff_id
        chart_data['timeline_data'].sort(key=lambda x: x['staff_id'])
        
        # Prepare pie chart data
        if self.staff_time_data:
            total_active = sum((data.get('active_time') or 0) for data in self.staff_time_data.values())
            total_idle = sum((data.get('idle_time') or 0) for data in self.staff_time_data.values())
            total_interaction = sum((data.get('interaction_time') or 0) for data in self.staff_time_data.values())
            
            chart_data['pie_data'] = {
                'labels': ['Active', 'Idle', 'Interaction'],
                'sizes': [total_active, total_idle, total_interaction],
                'colors': ['#4CAF50', '#F44336', '#2196F3']
            }
        
        return chart_data

    def generate_summaries(self, output_dir, is_final=False):
        """Generate comprehensive staff performance reports with timeline visualization"""
        current_date = datetime.now().strftime("%Y-%m-%d")
        
        # Create output directory if needed
        os.makedirs(output_dir, exist_ok=True)
        
        # Generate activity timeline first
        plot_path = self.generate_activity_timeline(output_dir)
        
        # Prepare dataset
        summary_data = []
        current_time = time.time()
        
        for staff_id, data in self.staff_time_data.items():
            # Calculate time since last update for final report
            if is_final:
                elapsed_final = current_time - data['last_update']
                if data['last_state'] == "active":
                    data['active_time'] += elapsed_final
                elif data['last_state'] == "idle":
                    data['idle_time'] += elapsed_final
                elif data['last_state'] == "interaction":
                    data['interaction_time'] += elapsed_final
                data['last_update'] = current_time  # Update for consistency
            
            # Calculate metrics
            total_time = data['active_time'] + data['idle_time'] + data['interaction_time']
            session_duration = current_time - data['first_seen']
            
            if total_time > 0:
                active_pct = (data['active_time'] / total_time) * 100
                idle_pct = (data['idle_time'] / total_time) * 100
                interaction_pct = (data['interaction_time'] / total_time) * 100
            else:
                active_pct = idle_pct = interaction_pct = 0.0
            
            summary_data.append({
                'staff_id': staff_id,
                'first_seen': datetime.fromtimestamp(data['first_seen']).strftime('%H:%M:%S'),
                'last_seen': datetime.fromtimestamp(data['last_seen']).strftime('%H:%M:%S'),
                'session_duration': round(session_duration / 3600, 2),  # in hours
                'active_pct': round(active_pct, 1),
                'idle_pct': round(idle_pct, 1),
                'interaction_pct': round(interaction_pct, 1),
                'active_time': round(data['active_time'], 1),
                'idle_time': round(data['idle_time'], 1),
                'interaction_time': round(data['interaction_time'], 1),
                'total_time': round(total_time, 1),
                'interaction_count': data['interaction_count'],
                'interaction_duration': round(data['interaction_duration'], 1)
            })
        
        # Sort by staff ID
        summary_data.sort(key=lambda x: x['staff_id'])
        
        # Save to JSON
        json_path = os.path.join(output_dir, f"staff_performance_{current_date}.json")
        with open(json_path, 'w') as f:
            json.dump({
                'generated_at': datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
                'report_type': 'final' if is_final else 'periodic',
                'data': summary_data,
                'timeline_plot': plot_path
            }, f, indent=2)
        
        # Save to CSV
        csv_path = os.path.join(output_dir, f"staff_performance_{current_date}.csv")
        with open(csv_path, 'w', newline='') as f:
            writer = csv.DictWriter(f, fieldnames=[
                'staff_id', 'first_seen', 'last_seen', 'session_duration (hours)',
                'active_pct', 'idle_pct', 'interaction_pct',
                'active_time (s)', 'idle_time (s)', 'interaction_time (s)', 'total_time (s)',
                'interaction_count', 'interaction_duration (s)'
            ])
            
            writer.writeheader()
            for row in summary_data:
                writer.writerow({
                    'staff_id': row['staff_id'],
                    'first_seen': row['first_seen'],
                    'last_seen': row['last_seen'],
                    'session_duration (hours)': row['session_duration'],
                    'active_pct': row['active_pct'],
                    'idle_pct': row['idle_pct'],
                    'interaction_pct': row['interaction_pct'],
                    'active_time (s)': row['active_time'],
                    'idle_time (s)': row['idle_time'],
                    'interaction_time (s)': row['interaction_time'],
                    'total_time (s)': row['total_time'],
                    'interaction_count': row['interaction_count'],
                    'interaction_duration (s)': row['interaction_duration']
                })
        
        # Generate zone time reports
        zone_summary = []
        for track_id, zones in self.zone_times.items():
            for zone_id, intervals in zones.items():
                total_time = 0
                for start, end in intervals:
                    end_time = end if end is not None else current_time
                    total_time += (end_time - start)
                
                zone_type = self.rois[zone_id]['type'] if zone_id < len(self.rois) else "unknown"
                zone_summary.append({
                    'track_id': track_id,
                    'zone_id': zone_id,
                    'zone_type': zone_type,
                    'total_time': round(total_time, 1)
                })
        
        # Save zone times to CSV
        zone_csv_path = os.path.join(output_dir, f"zone_times_{current_date}.csv")
        with open(zone_csv_path, 'w', newline='') as f:
            writer = csv.DictWriter(f, fieldnames=['track_id', 'zone_id', 'zone_type', 'total_time (s)'])
            writer.writeheader()
            for row in zone_summary:
                writer.writerow({
                    'track_id': row['track_id'],
                    'zone_id': row['zone_id'],
                    'zone_type': row['zone_type'],
                    'total_time (s)': row['total_time']
                })
        
        # Save interaction details
        interaction_summary = []
        for staff_id, customers in self.interactions.items():
            for customer_id, intervals in customers.items():
                for start, end in intervals:
                    interaction_summary.append({
                        'staff_id': staff_id,
                        'customer_id': customer_id,
                        'start_time': datetime.fromtimestamp(start).strftime('%H:%M:%S'),
                        'end_time': datetime.fromtimestamp(end).strftime('%H:%M:%S'),
                        'duration': round(end - start, 1)
                    })
        
        # Save interactions to CSV
        interaction_csv_path = os.path.join(output_dir, f"interactions_{current_date}.csv")
        with open(interaction_csv_path, 'w', newline='') as f:
            writer = csv.DictWriter(f, fieldnames=['staff_id', 'customer_id', 'start_time', 'end_time', 'duration (s)'])
            writer.writeheader()
            for row in interaction_summary:
                writer.writerow({
                    'staff_id': row['staff_id'],
                    'customer_id': row['customer_id'],
                    'start_time': row['start_time'],
                    'end_time': row['end_time'],
                    'duration (s)': row['duration']
                })
        
        # Generate peak hours report
        peak_hours_csv_path = os.path.join(output_dir, f"peak_hours_{current_date}.csv")
        with open(peak_hours_csv_path, 'w', newline='') as f:
            writer = csv.DictWriter(f, fieldnames=['hour', 'staff_count', 'customer_count', 'interaction_count', 'active_time'])
            writer.writeheader()
            for hour in range(24):
                writer.writerow({
                    'hour': f"{hour:02d}:00",
                    'staff_count': self.hourly_activity[hour]['staff_count'],
                    'customer_count': self.hourly_activity[hour]['customer_count'],
                    'interaction_count': self.hourly_activity[hour]['interaction_count'],
                    'active_time': self.hourly_activity[hour]['active_time']
                })
        
        # Generate peak hours chart
        peak_plot_path = os.path.join(output_dir, f"peak_hours_{current_date}.png")
        peak_img = self.generate_peak_hours_chart()
        cv2.imwrite(peak_plot_path, cv2.cvtColor(peak_img, cv2.COLOR_RGB2BGR))
        
        return json_path, csv_path, plot_path, peak_plot_path

    def generate_activity_timeline(self, output_dir):
        """Generate a peak activity timeline chart using staff_time_data"""
        # Prepare data
        timeline_data = []
        for staff_id, data in self.staff_time_data.items():
            timeline_data.append({
                'staff_id': staff_id,
                'first_seen': datetime.fromtimestamp(data['first_seen']),
                'last_seen': datetime.fromtimestamp(data['last_seen']),
                'active_time': data['active_time'],
                'idle_time': data['idle_time'],
                'interaction_time': data['interaction_time']
            })
        
        # Sort by staff_id
        timeline_data.sort(key=lambda x: x['staff_id'])
        
        # Create figure
        plt.figure(figsize=(12, 6))
        
        # Plot each staff member's timeline
        for i, data in enumerate(timeline_data):
            # Convert timestamps to datetime objects for plotting
            start = data['first_seen']
            end = data['last_seen']
            total_seconds = (end - start).total_seconds()
            
            # Calculate percentages
            active_pct = (data['active_time'] / total_seconds) * 100 if total_seconds > 0 else 0
            idle_pct = (data['idle_time'] / total_seconds) * 100 if total_seconds > 0 else 0
            interaction_pct = (data['interaction_time'] / total_seconds) * 100 if total_seconds > 0 else 0
            
            # Plot bars
            plt.barh(i, active_pct, left=0, color='green', label='Active' if i == 0 else "")
            plt.barh(i, idle_pct, left=active_pct, color='red', label='Idle' if i == 0 else "")
            plt.barh(i, interaction_pct, left=active_pct+idle_pct, color='blue', label='Interaction' if i == 0 else "")
        
        # Customize the plot
        plt.yticks(range(len(timeline_data)), [f"Staff {data['staff_id']}" for data in timeline_data])
        plt.xlabel('Time Percentage (%)')
        plt.title('Staff Activity Timeline')
        if timeline_data:  # Only add legend if there is data
            plt.legend()
        plt.grid(axis='x', alpha=0.5)
        
        # Save the plot
        current_date = datetime.now().strftime("%Y-%m-%d")
        plot_path = os.path.join(output_dir, f"activity_timeline_{current_date}.png")
        plt.tight_layout()
        plt.savefig(plot_path)
        plt.close()
        
        return plot_path

    def generate_weekly_report(self, start_date, end_date, output_dir):
        """Generate a weekly report by aggregating daily data"""
        # This would typically read from saved daily reports
        # For now, we'll generate a sample report based on current data
        
        os.makedirs(output_dir, exist_ok=True)
        
        # Create a sample weekly summary
        weekly_summary = {
            'start_date': start_date,
            'end_date': end_date,
            'total_staff_hours': sum(data['total_time'] for data in self.staff_time_data.values()) / 3600,
            'total_interactions': sum(data['interaction_count'] for data in self.staff_time_data.values()),
            'avg_staff_utilization': np.mean([data['active_time'] / data['total_time'] * 100 
                                            for data in self.staff_time_data.values() 
                                            if data['total_time'] > 0]) if self.staff_time_data else 0,
            'peak_hours': max(self.hourly_activity.items(), key=lambda x: x[1]['staff_count'] + x[1]['customer_count'])[0]
        }
        
        # Save weekly report
        report_path = os.path.join(output_dir, f"weekly_report_{start_date}_to_{end_date}.json")
        with open(report_path, 'w') as f:
            json.dump(weekly_summary, f, indent=2)
            
        return report_path


class ProcessingThread(QThread):
    update_frame = pyqtSignal(np.ndarray)
    update_stats = pyqtSignal(dict)
    update_chart_data = pyqtSignal(dict)  # Send chart data to main thread
    update_performance_data = pyqtSignal(list)  # New signal for staff performance data
    update_key_metrics = pyqtSignal(dict, dict, dict)  # New signal for key metrics
    processing_finished = pyqtSignal()
    
    def __init__(self, source, config, backend):
        super().__init__()
        self.source = source
        self.config = config
        self.backend = backend
        self.is_running = False
        self.performance_data = []
        
    def run(self):
        self.is_running = True
        self.run_tracking(**self.config)
        
    def stop(self):
        self.is_running = False
        
    @torch.no_grad()
    def run_tracking(
            self,
            source='0',  # Default to webcam
            yolo_weights='yolov8x.pt',
            reid_weights=WEIGHTS / 'lmbn_n_cuhk03_d.pt',
            tracking_method='ocsort',
            tracking_config='trackers/ocsort/configs/ocsort.yaml',
            imgsz=(640, 640),
            conf_thres=0.50,
            iou_thres=0.45,
            max_det=1000,
            device='',
            show_vid=False,
            save_txt=False,
            save_conf=False,
            save_crop=False,
            save_trajectories=True,
            save_vid=False,
            nosave=False,
            classes=[0],
            agnostic_nms=False,
            augment=False,
            visualize=False,
            update=False,
            project=ROOT / 'runs' / 'track',
            name='exp',
            exist_ok=False,
            line_thickness=2,
            hide_labels=False,
            hide_conf=False,
            hide_class=False,
            half=False,
            dnn=False,
            vid_stride=1,
            retina_masks=False,
    ):
        source = str(source)
        save_img = not nosave and not source.endswith('.txt')
        is_file = Path(source).suffix[1:] in (VID_FORMATS)
        is_url = source.lower().startswith(('rtsp://', 'rtmp://', 'http://', 'https://'))
        webcam = source.isnumeric() or source.endswith('.txt') or (is_url and not is_file)
        if is_url and is_file:
            source = check_file(source)

        # Directories
        if not isinstance(yolo_weights, list):
            exp_name = name if name else "exp" + "_" + reid_weights.stem
        elif type(yolo_weights) is list and len(yolo_weights) == 1:
            exp_name = Path(yolo_weights[0]).stem
        else:
            exp_name = 'ensemble'
        exp_name = name if name else exp_name + "_" + reid_weights.stem
        save_dir = increment_path(Path(project) / exp_name, exist_ok=exist_ok)
        (save_dir / 'tracks' if save_txt else save_dir).mkdir(parents=True, exist_ok=True)
        
        # Load model
        device = select_device(device)
        is_seg = '-seg' in str(yolo_weights)
        model = AutoBackend(yolo_weights, device=device, dnn=dnn, fp16=half)
        stride, names, pt = model.stride, model.names, model.pt
        imgsz = check_imgsz(imgsz, stride=stride)

        # Dataloader
        bs = 1
        if webcam:
            show_vid = False
            dataset = LoadStreams(
                source,
                imgsz=imgsz,
                stride=stride,
                auto=pt,
                transforms=getattr(model.model, 'transforms', None),
                vid_stride=vid_stride
            )
            bs = len(dataset)
        else:
            dataset = LoadImages(
                source,
                imgsz=imgsz,
                stride=stride,
                auto=pt,
                transforms=getattr(model.model, 'transforms', None),
                vid_stride=vid_stride
            )
        vid_path, vid_writer, txt_path = [None] * bs, [None] * bs, [None] * bs
        model.warmup(imgsz=(1 if pt or model.triton else bs, 3, *imgsz))

        # Create trackers
        tracker_list = []
        for i in range(bs):
            tracker = create_tracker(tracking_method, tracking_config, reid_weights, device, half)
            tracker_list.append(tracker)
            if hasattr(tracker_list[i], 'model'):
                if hasattr(tracker_list[i].model, 'warmup'):
                    tracker_list[i].model.warmup()
        outputs = [None] * bs

        # Time tracking setup
        last_summary_time = time.time()
        summary_interval = 2  # Generate summary every 2 seconds
        last_charts_time = time.time()
        charts_interval = 2  # Update charts every 2 seconds
        last_performance_update = time.time()
        performance_interval = 2  # Update performance data every 2 seconds
        last_peak_hours_update = time.time()
        peak_hours_interval = 60  # Update peak hours every minute
        last_key_metrics_update = time.time()
        key_metrics_interval = 2  # Update key metrics every 2 seconds

        # Run tracking
        seen, windows, dt = 0, [], (Profile(), Profile(), Profile(), Profile())
        curr_frames, prev_frames = [None] * bs, [None] * bs
        count = 1
        frame_count = 0
        all_frame_count = 0
        
        for frame_idx, batch in enumerate(dataset):
            if not self.is_running:
                break
                
            frame_time = time.time()
            path, im, im0s, vid_cap, s = batch[:5]
                
            visualize = increment_path(save_dir / Path(path[0].stem), mkdir=True) if visualize else False
            with dt[0]:
                im = torch.from_numpy(im).to(device)
                im = im.half() if half else im.float()
                im /= 255.0
                if len(im.shape) == 3:
                    im = im[None]

            # Inference
            with dt[1]:
                preds = model(im, augment=augment, visualize=visualize)

            # Apply NMS
            if is_seg:
                masks = []
                p = non_max_suppression(preds[0], conf_thres, iou_thres, classes, agnostic_nms, max_det=max_det, nm=32)
                proto = preds[1][-1]
            else:
                p = non_max_suppression(preds, conf_thres, iou_thres, classes, agnostic_nms, max_det=max_det)
                
            # Process detections
            for i, det in enumerate(p):
                seen += 1
                if webcam:
                    p, im0, _ = path[i], im0s[i].copy(), dataset.count
                    p = Path(p)
                    s += f'{i}: '
                    txt_file_name = p.name
                    save_path = str(save_dir / p.name)
                else:
                    p, im0, _ = path, im0s.copy(), getattr(dataset, 'frame', 0)
                    p = Path(p)
                    if source.endswith(VID_FORMATS):
                        txt_file_name = p.stem
                        save_path = str(save_dir / p.name)
                    else:
                        txt_file_name = p.parent.name
                        save_path = str(save_dir / p.parent.name)
                curr_frames[i] = im0
                Height, Width, _ = im0.shape
                full_vid_path = p

                txt_path = str(save_dir / 'tracks' / txt_file_name)
                s += '%gx%g ' % im.shape[2:]
                imc = im0.copy() if save_crop else im0
                annotator = Annotator(im0, line_width=line_thickness, example=str(names))
                
                if hasattr(tracker_list[i], 'tracker') and hasattr(tracker_list[i].tracker, 'camera_update'):
                    if prev_frames[i] is not None and curr_frames[i] is not None:
                        tracker_list[i].tracker.camera_update(prev_frames[i], curr_frames[i])

                # Draw ROIs in all states
                if self.backend.drawing_roi and self.backend.roi_points:
                    for point in self.backend.roi_points:
                        cv2.circle(im0, point, 5, (0, 0, 255), -1)
                    if len(self.backend.roi_points) > 1:
                        for j in range(1, len(self.backend.roi_points)):
                            cv2.line(im0, self.backend.roi_points[j-1], self.backend.roi_points[j], (0, 255, 0), 2)
                
                for roi in self.backend.rois:
                    color = (0, 255, 255) if roi['type'] == "staff" else (0, 255, 0)
                    pts = np.array(roi['points'], np.int32)
                    pts = pts.reshape((-1, 1, 2))
                    cv2.polylines(im0, [pts], True, color, 2)
                    if roi['points']:
                        cv2.putText(im0, roi['type'], roi['points'][0], 
                                cv2.FONT_HERSHEY_SIMPLEX, 0.8, color, 2)
                
                if self.backend.current_roi:
                    pts = np.array(self.backend.current_roi, np.int32)
                    pts = pts.reshape((-1, 1, 2))
                    cv2.polylines(im0, [pts], True, (255, 0, 0), 2)
                    
                # Skip processing if in CONFIG_MODE
                if self.backend.program_state == CONFIG_MODE:
                    # Emit frame for display
                    self.update_frame.emit(im0)
                    continue

                if det is not None and len(det):
                    if is_seg:
                        shape = im0.shape
                        if retina_masks:
                            det[:, :4] = scale_boxes(im.shape[2:], det[:, :4], shape).round()
                            masks.append(process_mask_native(proto[i], det[:, 6:], det[:, :4], im0.shape[:2]))
                        else:
                            masks.append(process_mask(proto[i], det[:, 6:], det[:, :4], im.shape[2:], upsample=True))
                            det[:, :4] = scale_boxes(im.shape[2:], det[:, :4], shape).round()
                    else:
                        det[:, :4] = scale_boxes(im.shape[2:], det[:, :4], im0.shape).round()

                    for c in det[:, 5].unique():
                        n = (det[:, 5] == c).sum()
                        s += f"{n} {names[int(c)]}{'s' * (n > 1)}, "

                    with dt[3]:
                        outputs = tracker_list[i].update(det.cpu(), im0)
                    
                    if len(outputs) > 0:
                        bbox_xyxy = outputs[:, :4]
                        identities = outputs[:, 4]
                        object_id = outputs[:, -2]
                        conf = outputs[:,6]

                        # Use bottom center for classification and tracking
                        for j, box in enumerate(bbox_xyxy):
                            id = int(identities[j])
                            x1, y1, x2, y2 = [int(i) for i in box]
                            bottom_center = (int((x1+x2)/2), int(y2))  # Bottom center point
                            
                            # First try ROI-based classification
                            roi_classification = None
                            for roi in self.backend.rois:
                                if self.backend.is_point_in_roi(bottom_center, roi['points']):
                                    roi_classification = roi['type']
                                    break
                            
                            # If ROI classification found, use it directly
                            if roi_classification:
                                self.backend.object_classifications[id] = roi_classification
                            else:
                                # Use behavior-based classification
                                classification = self.backend.classify_person_by_behavior(id, box, frame_time)
                                self.backend.object_classifications[id] = classification
                        
                        # Update object states with bottom center points
                        self.backend.update_object_states(identities, bbox_xyxy)
                        
                        # Detect staff-customer interactions and store count
                        self.backend.current_interaction_count = self.backend.detect_staff_customer_interactions(identities, bbox_xyxy)
                        
                        for j, id in enumerate(identities):
                            id_int = int(id)
                            if self.backend.object_classifications.get(id_int) == "staff":
                                state = self.backend.object_states.get(id_int, "active")
                                self.backend.update_staff_time_data(id_int, state, 1/30)
                        
                        # Track zone times with bottom center points
                        self.backend.track_zone_times(identities, bbox_xyxy, frame_time)
                        
                        # Track interactions with bottom center points
                        self.backend.track_interactions(identities, bbox_xyxy, frame_time)
                        
                        all_frame_count+=1
                        ui_img = self.backend.draw_boxes(im0, full_vid_path, all_frame_count, bbox_xyxy, model.names, count, object_id, identities)
                
                        if is_seg:
                            annotator.masks(
                                masks[i],
                                colors=[colors(x, True) for x in det[:, 5]],
                                im_gpu=torch.as_tensor(im0, dtype=torch.float16).to(device).permute(2, 0, 1).flip(0).contiguous() /
                                255 if retina_masks else im[i]
                            )
                        
                        for j, (output) in enumerate(outputs[i]):
                            bbox = bbox_xyxy
                            id = identities
                            cls = object_id
                            conf = conf
                            
                            if save_txt:
                                bbox_left = output[0]
                                bbox_top = output[1]
                                bbox_w = output[2] - output[0]
                                bbox_h = output[3] - output[1]
                                with open(txt_path + '.txt', 'a') as f:
                                    f.write(('%g ' * 10 + '\n') % (frame_idx + 1, id, bbox_left,
                                                                bbox_top, bbox_w, bbox_h, -1, -1, -1, i))

                            if save_trajectories and tracking_method == 'strongsort':
                                q = output[7]
                                tracker_list[i].trajectory(im0, q, color=YELLOW)
                else:
                    pass
                    
                # Stream results
                im0 = annotator.result()

                # Emit frame for display
                self.update_frame.emit(im0)

                # Generate periodic summaries
                if time.time() - last_summary_time > summary_interval:
                    stats = {
                        'total_people': len(self.backend.object_classifications),
                        'staff_count': len([id for id, cls in self.backend.object_classifications.items() if cls == "staff"]),
                        'customer_count': len([id for id, cls in self.backend.object_classifications.items() if cls == "customer"]),
                        'active_staff': len([id for id, state in self.backend.object_states.items() if state == "active" and self.backend.object_classifications.get(id) == "staff"]),
                        'idle_staff': len([id for id, state in self.backend.object_states.items() if state == "idle" and self.backend.object_classifications.get(id) == "staff"]),
                        'interacting_staff': len([id for id, state in self.backend.object_states.items() if state == "interaction" and self.backend.object_classifications.get(id) == "staff"]),
                        'total_interactions': self.backend.current_interaction_count,
                        'frame_count': frame_idx
                    }
                    self.update_stats.emit(stats)
                    last_summary_time = time.time()

                # Update performance data more frequently
                if time.time() - last_performance_update > performance_interval:
                    performance_data = self.backend.get_performance_data()
                    self.update_performance_data.emit(performance_data)
                    last_performance_update = time.time()

                # Update key metrics
                if time.time() - last_key_metrics_update > key_metrics_interval:
                    key_metrics = self.calculate_key_metrics()
                    # Pass the backend data along with the metrics
                    self.update_key_metrics.emit(key_metrics, self.backend.object_classifications, self.backend.object_states)
                    last_key_metrics_update = time.time()

                # Update peak hours data
                if time.time() - last_peak_hours_update > peak_hours_interval:
                    self.backend.update_hourly_activity()
                    last_peak_hours_update = time.time()

                # Send chart data to main thread periodically
                if time.time() - last_charts_time > charts_interval:
                    chart_data = self.backend.get_chart_data()
                    self.update_chart_data.emit(chart_data)
                    last_charts_time = time.time()

                # Save results (image with detections)
                if save_vid:
                    if vid_path[i] != save_path:
                        vid_path[i] = save_path
                        if isinstance(vid_writer[i], cv2.VideoWriter):
                            vid_writer[i].release()
                        if vid_cap:
                            fps = vid_cap.get(cv2.CAP_PROP_FPS)
                            w = int(vid_cap.get(cv2.CAP_PROP_FRAME_WIDTH))
                            h = int(vid_cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
                        else:
                            fps, w, h = 30, im0.shape[1], im0.shape[0]
                        save_path = str(Path(save_path).with_suffix('.mp4'))
                        os.makedirs(os.path.dirname(save_path), exist_ok=True)
                        vid_writer[i] = cv2.VideoWriter(save_path, cv2.VideoWriter_fourcc(*'mp4v'), fps, (w, h))
                    
                    if vid_writer[i] is not None:
                        vid_writer[i].write(im0)

                prev_frames[i] = curr_frames[i]
            
            LOGGER.info(f"{s}{'' if len(det) else '(no detections), '}{sum([dt.dt for dt in dt if hasattr(dt, 'dt')]) * 1E3:.1f}ms")

        # Generate final summary
        self.backend.generate_summaries(str(save_dir), is_final=True)
        LOGGER.info("Final staff summaries saved")

        self.processing_finished.emit()
    
    def calculate_key_metrics(self):
        """Calculate key metrics for display in the dashboard"""
        current_time = time.time()
        key_metrics = {
            'total_people': 0,
            'total_staff': 0,
            'total_customers': 0,
            'total_persons': 0,  # Add count for unknown persons
            'avg_active_pct': 0,
            'avg_idle_pct': 0,
            'avg_interaction_pct': 0,
            'total_interaction_time': 0,
            'total_interaction_count': 0,
            'avg_session_duration': 0
        }
        
        # Get current counts from real-time tracking
        key_metrics['total_people'] = len(self.backend.object_classifications)
        key_metrics['total_staff'] = len([id for id, cls in self.backend.object_classifications.items() if cls == "staff"])
        key_metrics['total_customers'] = len([id for id, cls in self.backend.object_classifications.items() if cls == "customer"])
        key_metrics['total_persons'] = len([id for id, cls in self.backend.object_classifications.items() if cls == "unknown"])
        key_metrics['total_interaction_count'] = self.backend.current_interaction_count
        
        if not self.backend.staff_time_data:
            return key_metrics
            
        # Calculate metrics from staff data
        total_active = 0
        total_idle = 0
        total_interaction = 0
        total_time = 0
        staff_count = len(self.backend.staff_time_data)
        
        for data in self.backend.staff_time_data.values():
            # Calculate real-time values
            elapsed_real_time = current_time - data['last_update']
            active_time = data['active_time']
            idle_time = data['idle_time']
            interaction_time = data['interaction_time']
            
            # Add current state time if needed
            if data['last_state'] == "active":
                active_time += elapsed_real_time
            elif data['last_state'] == "idle":
                idle_time += elapsed_real_time
            elif data['last_state'] == "interaction":
                interaction_time += elapsed_real_time
            
            total_active += active_time
            total_idle += idle_time
            total_interaction += interaction_time
            total_time += (active_time + idle_time + interaction_time)
            
            key_metrics['total_interaction_time'] += data['interaction_duration']
            key_metrics['total_interaction_count'] += data['interaction_count']
            key_metrics['avg_session_duration'] += (current_time - data['first_seen'])
        
        # Calculate percentages from time data
        if total_time > 0:
            key_metrics['avg_active_pct'] = (total_active / total_time) * 100
            key_metrics['avg_idle_pct'] = (total_idle / total_time) * 100
            key_metrics['avg_interaction_pct'] = (total_interaction / total_time) * 100
        else:
            # Fallback: Calculate percentages from current state counts
            staff_count_total = key_metrics['total_staff']
            if staff_count_total > 0:
                active_count = len([id for id, state in self.backend.object_states.items() 
                                   if state == "active" and self.backend.object_classifications.get(id) == "staff"])
                idle_count = len([id for id, state in self.backend.object_states.items() 
                                 if state == "idle" and self.backend.object_classifications.get(id) == "staff"])
                interacting_count = len([id for id, state in self.backend.object_states.items() 
                                        if state == "interaction" and self.backend.object_classifications.get(id) == "staff"])
                
                key_metrics['avg_active_pct'] = (active_count / staff_count_total) * 100
                key_metrics['avg_idle_pct'] = (idle_count / staff_count_total) * 100
                key_metrics['avg_interaction_pct'] = (interacting_count / staff_count_total) * 100
        
        # Calculate averages
        if staff_count > 0:
            key_metrics['avg_session_duration'] /= staff_count
            key_metrics['avg_session_duration'] /= 3600  # Convert to hours
        
        return key_metrics


class WeeklyReportDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Generate Weekly Report")
        self.setModal(True)
        self.setFixedSize(400, 200)
        
        layout = QFormLayout(self)
        
        self.start_date = QDateEdit()
        self.start_date.setDate(QDate.currentDate().addDays(-7))
        self.start_date.setCalendarPopup(True)
        layout.addRow("Start Date:", self.start_date)
        
        self.end_date = QDateEdit()
        self.end_date.setDate(QDate.currentDate())
        self.end_date.setCalendarPopup(True)
        layout.addRow("End Date:", self.end_date)
        
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addRow(buttons)
    
    def get_dates(self):
        return self.start_date.date().toString("yyyy-MM-dd"), self.end_date.date().toString("yyyy-MM-dd")


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Staff Monitoring System")
        # Start with a reasonable size that fits most screens
        screen_geometry = QApplication.primaryScreen().availableGeometry()
        self.setGeometry(
        100, 
        100, 
        int(screen_geometry.width() * 0.9), 
        int(screen_geometry.height() * 0.9)
        )
        self.current_frame = None
        self.nest_bridge = None
        self.performance_data = []
        self.backend = TrackingBackend()
        self.dark_mode = False

        self.frame_queue = Queue(maxsize=2)  # Buffer for frames to be processed
        self._processing_thread = None
        self._stop_processing_event = threading.Event()
        
        # Thread-safe storage for latest detection results
        self._detection_lock = threading.Lock()
        self._latest_detections = None  # Stores detection box data (not pre-rendered frame)
        self._latest_detection_time = 0.0
        self._detection_interval = 0.5  # seconds between YOLO runs (~2 FPS detection rate)
        self._last_detection_process = 0.0

        self.frame_timer = QTimer(self)
        self.frame_timer.timeout.connect(self.update_video_frame)
        self.frame_timer.setInterval(33)  # ~30 FPS

        # Set up menu bar
        self.setup_menu()

        # Apply modern style
        self.apply_light_theme()
        
        # Central widget and layout
        central_widget = QWidget()
        self.setCentralWidget(central_widget)
        main_layout = QHBoxLayout(central_widget)
        main_layout.setContentsMargins(5, 5, 5, 5)
        main_layout.setSpacing(5)
        
        # Create splitter for resizable panels
        splitter = QSplitter(Qt.Horizontal)
        main_layout.addWidget(splitter)

        # ===== Left panel with scroll area =====
        left_scroll = QScrollArea()
        left_scroll.setWidgetResizable(True)
        left_scroll.setFrameShape(QFrame.NoFrame)
        
        left_widget = QWidget()
        left_layout = QVBoxLayout(left_widget)
        left_layout.setContentsMargins(5, 5, 5, 5)
        left_layout.setSpacing(10)

        # Video display
        video_group = QGroupBox("Live Video Feed")
        video_layout = QVBoxLayout(video_group)
        self.video_label = QLabel()
        self.video_label.setAlignment(Qt.AlignCenter)
        self.video_label.setMinimumSize(640, 480)  # Reasonable minimum size
        self.video_label.setText("Video feed will appear here")
        self.video_label.setStyleSheet("border: 1px solid #cccccc; background-color: #2c3e50; color: white;")
        self.video_label.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        video_layout.addWidget(self.video_label)
        left_layout.addWidget(video_group, 2)

        # Key metrics display
        metrics_group = QGroupBox("Key Metrics")
        metrics_layout = QGridLayout(metrics_group)
        metrics_layout.setContentsMargins(10, 15, 10, 10)

        self.metric_labels = {}
        metrics = [
            ("Total People", "total_people"),
            ("Staff Count", "total_staff"),
            ("Customer Count", "total_customers"),
            ("Active Time", "avg_active_pct"),
            ("Idle Time", "avg_idle_pct"),
            ("Interaction Time", "avg_interaction_pct"),
            ("Total Interactions", "total_interaction_count"),
            ("Avg Session", "avg_session_duration")
        ]

        row, col = 0, 0
        for name, key in metrics:
            metric_frame = QFrame()
            metric_frame.setFrameStyle(QFrame.Box)
            metric_frame.setLineWidth(1)
            metric_layout = QVBoxLayout(metric_frame)
            
            title_label = QLabel(name)
            title_label.setAlignment(Qt.AlignCenter)
            title_label.setStyleSheet("font-weight: bold; color: #2c3e50; font-size: 14px;")
            
            value_label = QLabel("0")
            value_label.setAlignment(Qt.AlignCenter)
            value_label.setStyleSheet("font-size: 24px; font-weight: bold; color: #3498db;")
            
            metric_layout.addWidget(title_label)
            metric_layout.addWidget(value_label)
            
            metrics_layout.addWidget(metric_frame, row, col)
            self.metric_labels[key] = value_label
            
            col += 1
            if col > 3:
                col = 0
                row += 1

        left_layout.addWidget(metrics_group)

        # Charts display
        charts_group = QGroupBox("Analytics Dashboard")
        charts_layout = QHBoxLayout(charts_group)
        
        # Timeline chart
        timeline_widget = QWidget()
        timeline_layout = QVBoxLayout(timeline_widget)
        timeline_layout.setContentsMargins(0, 0, 0, 0)
        
        timeline_chart_label = QLabel("Staff Activity Timeline")
        timeline_chart_label.setAlignment(Qt.AlignCenter)
        timeline_chart_label.setStyleSheet("font-weight: bold; color: #2c3e50;")
        timeline_layout.addWidget(timeline_chart_label)
        
        self.timeline_label = QLabel()
        self.timeline_label.setAlignment(Qt.AlignCenter)
        self.timeline_label.setMinimumHeight(200)
        self.timeline_label.setText("Timeline will appear here")
        self.timeline_label.setStyleSheet("border: 1px solid #cccccc; background-color: white;")
        timeline_layout.addWidget(self.timeline_label)
        
        charts_layout.addWidget(timeline_widget, 2)
        
        # Pie chart
        pie_widget = QWidget()
        pie_layout = QVBoxLayout(pie_widget)
        pie_layout.setContentsMargins(0, 0, 0, 0)
        
        pie_chart_label = QLabel("Activity Distribution")
        pie_chart_label.setAlignment(Qt.AlignCenter)
        pie_chart_label.setStyleSheet("font-weight: bold; color: #2c3e50;")
        pie_layout.addWidget(pie_chart_label)
        
        self.pie_chart_label = QLabel()
        self.pie_chart_label.setAlignment(Qt.AlignCenter)
        self.pie_chart_label.setMinimumHeight(200)
        self.pie_chart_label.setText("Pie chart will appear here")
        self.pie_chart_label.setStyleSheet("border: 1px solid #cccccc; background-color: white;")
        pie_layout.addWidget(self.pie_chart_label)
        
        charts_layout.addWidget(pie_widget, 1)
        
        # Peak hours chart
        peak_widget = QWidget()
        peak_layout = QVBoxLayout(peak_widget)
        peak_layout.setContentsMargins(0, 0, 0, 0)
        
        peak_chart_label = QLabel("Peak Hours Analysis")
        peak_chart_label.setAlignment(Qt.AlignCenter)
        peak_chart_label.setStyleSheet("font-weight: bold; color: #2c3e50;")
        peak_layout.addWidget(peak_chart_label)
        
        self.peak_hours_label = QLabel()
        self.peak_hours_label.setAlignment(Qt.AlignCenter)
        self.peak_hours_label.setMinimumHeight(200)
        self.peak_hours_label.setText("Peak hours chart will appear here")
        self.peak_hours_label.setStyleSheet("border: 1px solid #cccccc; background-color: white;")
        peak_layout.addWidget(self.peak_hours_label)
        
        charts_layout.addWidget(peak_widget, 2)  # Higher stretch factor
        
        left_layout.addWidget(charts_group, 1)
        
        # Status label
        self.status_label = QLabel("Ready")
        self.status_label.setStyleSheet("padding: 5px; background-color: #34495e; color: white; border-radius: 4px;")
        self.status_label.setAlignment(Qt.AlignCenter)
        left_layout.addWidget(self.status_label)
        
        left_scroll.setWidget(left_widget)
        
        # ===== Right panel with scroll area =====
        right_scroll = QScrollArea()
        right_scroll.setWidgetResizable(True)
        right_scroll.setFrameShape(QFrame.NoFrame)
        
        right_widget = QWidget()
        right_layout = QVBoxLayout(right_widget)
        right_layout.setContentsMargins(5, 5, 5, 5)
        right_layout.setSpacing(10)
        
        # Right tabs (Controls, Performance Data, Peak Hours)
        self.right_tabs = QTabWidget()
        right_layout.addWidget(self.right_tabs)
        
        # Controls tab
        controls_tab = QWidget()
        controls_layout = QVBoxLayout(controls_tab)
        controls_layout.setContentsMargins(5, 5, 5, 5)
        controls_layout.setSpacing(10)
        
        # Mode selection
        mode_group = QGroupBox("Operation Mode")
        mode_layout = QHBoxLayout(mode_group)
        mode_layout.setContentsMargins(10, 15, 10, 10)
        
        self.config_mode_btn = QPushButton("Configuration Mode")
        self.config_mode_btn.setCheckable(True)
        self.config_mode_btn.setChecked(True)
        self.config_mode_btn.clicked.connect(self.set_config_mode)
        mode_layout.addWidget(self.config_mode_btn)
        
        self.tracking_mode_btn = QPushButton("Tracking Mode")
        self.tracking_mode_btn.setCheckable(True)
        self.tracking_mode_btn.clicked.connect(self.set_tracking_mode)
        mode_layout.addWidget(self.tracking_mode_btn)
        
        controls_layout.addWidget(mode_group)
        
        # ROI configuration
        roi_group = QGroupBox("ROI Configuration")
        roi_layout = QGridLayout(roi_group)
        roi_layout.setContentsMargins(10, 15, 10, 10)
        
        self.add_staff_btn = QPushButton("Add Staff ROI")
        self.add_staff_btn.clicked.connect(self.add_staff_roi)
        roi_layout.addWidget(self.add_staff_btn, 0, 0)
        
        self.add_customer_btn = QPushButton("Add Customer ROI")
        self.add_customer_btn.clicked.connect(self.add_customer_roi)
        roi_layout.addWidget(self.add_customer_btn, 0, 1)
        
        self.reset_rois_btn = QPushButton("Reset ROIs")
        self.reset_rois_btn.clicked.connect(self.reset_rois)
        roi_layout.addWidget(self.reset_rois_btn, 1, 0, 1, 2)
        
        controls_layout.addWidget(roi_group)
        
        # Video source selection
        source_group = QGroupBox("Video Source")
        source_layout = QGridLayout(source_group)
        source_layout.setContentsMargins(10, 15, 10, 10)
        
        source_layout.addWidget(QLabel("Select Source:"), 0, 0)
        
        self.source_combo = QComboBox()
        self.source_combo.addItems(["Webcam", "Video File", "RTSP Stream", "Nest Camera"])
        self.source_combo.currentTextChanged.connect(self.on_source_changed)
        source_layout.addWidget(self.source_combo, 0, 1)

        # Add Nest camera selector (initially hidden)
        source_layout.addWidget(QLabel("Select Camera:"), 4, 0)
        self.nest_camera_combo = QComboBox()
        self.nest_camera_combo.setVisible(False)
        self.nest_camera_combo.currentIndexChanged.connect(self.on_nest_camera_selected)
        source_layout.addWidget(self.nest_camera_combo, 4, 1)
        
        self.browse_btn = QPushButton("Browse Video File")
        self.browse_btn.clicked.connect(self.browse_video_file)
        source_layout.addWidget(self.browse_btn, 1, 0, 1, 2)
        
        # RTSP URL input
        source_layout.addWidget(QLabel("RTSP URL:"), 2, 0)
        self.rtsp_url = QLineEdit()
        self.rtsp_url.setPlaceholderText("rtsp://username:password/stream")
        self.rtsp_url.setText("rtsp://admin:admin1/stream1")
        source_layout.addWidget(self.rtsp_url, 2, 1)
        self.rtsp_url.setVisible(False)
        
        self.source_label = QLabel(f"Current: {os.path.basename(self.backend.video_source)}")
        source_layout.addWidget(self.source_label, 3, 0, 1, 2)
        
        controls_layout.addWidget(source_group)
        
        # Processing controls
        process_group = QGroupBox("Processing")
        process_layout = QGridLayout(process_group)
        process_layout.setContentsMargins(10, 15, 10, 10)
        
        self.start_btn = QPushButton("Start Processing")
        self.start_btn.clicked.connect(self.start_processing)
        process_layout.addWidget(self.start_btn, 0, 0)
        
        self.stop_btn = QPushButton("Stop Processing")
        self.stop_btn.clicked.connect(self.stop_processing)
        self.stop_btn.setEnabled(False)
        process_layout.addWidget(self.stop_btn, 0, 1)
        
        self.export_btn = QPushButton("Export Data")
        self.export_btn.clicked.connect(self.export_data)
        process_layout.addWidget(self.export_btn, 1, 0, 1, 2)
        
        controls_layout.addWidget(process_group)
        
        # Stats display
        stats_group = QGroupBox("Real-time Statistics")
        stats_layout = QVBoxLayout(stats_group)
        stats_layout.setContentsMargins(10, 15, 10, 10)
        
        self.stats_table = QTableWidget()
        self.stats_table.setColumnCount(2)
        self.stats_table.setHorizontalHeaderLabels(["Metric", "Value"])
        self.stats_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.stats_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        self.stats_table.setAlternatingRowColors(True)
        stats_layout.addWidget(self.stats_table)
        
        controls_layout.addWidget(stats_group)
        
        # Add controls tab to right tabs
        self.right_tabs.addTab(controls_tab, "Controls")
        
        # Performance data tab
        performance_tab = QWidget()
        performance_layout = QVBoxLayout(performance_tab)
        performance_layout.setContentsMargins(5, 5, 5, 5)
        performance_layout.setSpacing(10)
        
        # Performance table
        performance_table_group = QGroupBox("Staff Performance Data")
        performance_table_layout = QVBoxLayout(performance_table_group)
        
        self.performance_table = QTableWidget()
        self.performance_table.setColumnCount(13)
        self.performance_table.setHorizontalHeaderLabels([
            'Staff ID', 'First Seen', 'Last Seen', 'Session Duration (hrs)',
            'Active %', 'Idle %', 'Interaction %',
            'Active Time (s)', 'Idle Time (s)', 'Interaction Time (s)', 'Total Time (s)',
            'Interaction Count', 'Interaction Duration (s)'
        ])
        self.performance_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
        self.performance_table.setAlternatingRowColors(True)
        performance_table_layout.addWidget(self.performance_table)
        
        performance_layout.addWidget(performance_table_group)
        
        # Add performance tab to right tabs
        self.right_tabs.addTab(performance_tab, "Performance Data")
        
        # Peak hours tab
        peak_hours_tab = QWidget()
        peak_hours_layout = QVBoxLayout(peak_hours_tab)
        peak_hours_layout.setContentsMargins(5, 5, 5, 5)
        
        peak_hours_group = QGroupBox("Peak Hours Analysis")
        peak_hours_inner_layout = QVBoxLayout(peak_hours_group)
        
        self.peak_hours_table = QTableWidget()
        self.peak_hours_table.setColumnCount(5)
        self.peak_hours_table.setHorizontalHeaderLabels([
            'Hour', 'Staff Count', 'Customer Count', 'Interactions', 'Active Time (s)'
        ])
        self.peak_hours_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
        self.peak_hours_table.setAlternatingRowColors(True)
        peak_hours_inner_layout.addWidget(self.peak_hours_table)
        
        peak_hours_layout.addWidget(peak_hours_group)
        self.right_tabs.addTab(peak_hours_tab, "Peak Hours")
        
        right_scroll.setWidget(right_widget)
        
        # Add widgets to splitter
        splitter.addWidget(left_scroll)
        splitter.addWidget(right_scroll)
        splitter.setSizes([
            int(screen_geometry.width() * 0.7), 
            int(screen_geometry.width() * 0.3)
        ])
        
        # Processing thread
        self.processing_thread = None
        
        # Mouse events for ROI drawing
        self.video_label.mousePressEvent = self.mouse_press_event
        self.video_label.mouseMoveEvent = self.mouse_move_event
        self.video_label.mouseReleaseEvent = self.mouse_release_event
        
        # Update ROI list
        self.update_roi_list()
        
        # Initialize stats
        self.update_stats({
            'staff_count': 0,
            'customer_count': 0,
            'active_staff': 0,
            'idle_staff': 0,
            'interacting_staff': 0,
            'frame_count': 0
        })
        
        # Initialize peak hours table
        self.update_peak_hours_table()
        
        # Initialize key metrics
        self.update_key_metrics({
            'total_people': 0,
            'total_staff': 0,
            'total_customers': 0,
            'avg_active_pct': 0,
            'avg_idle_pct': 0,
            'avg_interaction_pct': 0,
            'total_interaction_time': 0,
            'total_interaction_count': 0,
            'avg_session_duration': 0
        }, {}, {})
        
        # Show maximized
        self.showMaximized()
        
    def setup_menu(self):
        """Set up the menu bar"""
        menubar = self.menuBar()
        
        # File menu
        file_menu = menubar.addMenu("File")
        
        new_action = QAction("New", self)
        new_action.setShortcut(QKeySequence.New)
        file_menu.addAction(new_action)
        
        open_action = QAction("Open", self)
        open_action.setShortcut(QKeySequence.Open)
        file_menu.addAction(open_action)
        
        save_action = QAction("Save", self)
        save_action.setShortcut(QKeySequence.Save)
        file_menu.addAction(save_action)
        
        export_action = QAction("Export Data", self)
        export_action.setShortcut("Ctrl+E")
        export_action.triggered.connect(self.export_data)
        file_menu.addAction(export_action)
        
        file_menu.addSeparator()
        
        exit_action = QAction("Exit", self)
        exit_action.setShortcut(QKeySequence.Quit)
        exit_action.triggered.connect(self.close)
        file_menu.addAction(exit_action)
        
        # View menu
        view_menu = menubar.addMenu("View")
        
        self.dark_mode_action = QAction("Dark Mode", self, checkable=True)
        self.dark_mode_action.triggered.connect(self.toggle_dark_mode)
        view_menu.addAction(self.dark_mode_action)
        
        # Reports menu
        reports_menu = menubar.addMenu("Reports")
        
        weekly_report_action = QAction("Generate Weekly Report", self)
        weekly_report_action.triggered.connect(self.generate_weekly_report)
        reports_menu.addAction(weekly_report_action)
        
        daily_report_action = QAction("Generate Daily Report", self)
        daily_report_action.triggered.connect(lambda: self.backend.generate_summaries("reports"))
        reports_menu.addAction(daily_report_action)
        
        # Help menu
        help_menu = menubar.addMenu("Help")
        
        about_action = QAction("About", self)
        about_action.triggered.connect(self.show_about)
        help_menu.addAction(about_action)
    
    def apply_light_theme(self):
        """Apply light theme stylesheet"""
        self.setStyleSheet("""
            QMainWindow {
                background-color: #f0f0f0;
            }
            QGroupBox {
                font-weight: bold;
                border: 2px solid #cccccc;
                border-radius: 8px;
                margin-top: 1ex;
                padding-top: 10px;
                background-color: white;
                color: #2c3e50; /* Added text color for light mode */
            }
            QGroupBox::title {
                subcontrol-origin: margin;
                left: 10px;
                padding: 0 5px 0 5px;
                color: #2c3e50;
            }
            QPushButton {
                background-color: #3498db;
                border: none;
                color: white;
                padding: 8px 16px;
                border-radius: 4px;
                font-weight: bold;
                min-height: 30px;
                min-width: 120px;
            }
            QPushButton:hover {
                background-color: #2980b9;
            }
            QPushButton:pressed {
                background-color: #21618c;
            }
            QPushButton:checked {
                background-color: #2c3e50;
            }
            QPushButton:disabled {
                background-color: #bdc3c7;
                color: #7f8c8d;
            }
            QComboBox {
                padding: 5px;
                border: 1px solid #bdc3c7;
                border-radius: 4px;
                background-color: white;
                min-height: 30px;
                color: #2c3e50; /* Added text color for light mode */
            }
            QLabel {
                color: #2c3e50;
            }
            QTableWidget {
                gridline-color: #d0d0d0;
                border: 1px solid #d0d0d0;
                background-color: white;
                alternate-background-color: #f7f7f7;
                color: #2c3e50; /* Added text color for light mode */
            }
            QHeaderView::section {
                background-color: #3498db;
                color: white;
                padding: 4px;
                border: 1px solid #2980b9;
            }
            QTextEdit {
                border: 1px solid #d0d0d0;
                border-radius: 4px;
                background-color: white;
                color: #2c3e50; /* Added text color for light mode */
            }
            QTabWidget::pane {
                border: 1px solid #d0d0d0;
                border-radius: 4px;
                background-color: white;
            }
            QTabBar::tab {
                background-color: #ecf0f1;
                color: #2c3e50;
                padding: 8px 16px;
                border-top-left-radius: 4px;
                border-top-right-radius: 4px;
            }
            QTabBar::tab:selected {
                background-color: #3498db;
                color: white;
            }
            QMenuBar {
                background-color: #ecf0f1;
                color: #2c3e50;
            }
            QMenuBar::item:selected {
                background-color: #3498db;
                color: white;
            }
            QMenu {
                background-color: white;
                border: 1px solid #d0d0d0;
                color: #2c3e50; /* Added text color for light mode */
            }
            QMenu::item:selected {
                background-color: #3498db;
                color: white;
            }
            QFrame {
                background-color: white;
                border-radius: 4px;
                color: #2c3e50; /* Added text color for light mode */
            }
        """)
        self.dark_mode = False

    def apply_dark_theme(self):
        """Apply dark theme stylesheet"""
        self.setStyleSheet("""
            QMainWindow {
                background-color: #2c3e50;
            }
            QGroupBox {
                font-weight: bold;
                border: 2px solid #34495e;
                border-radius: 8px;
                margin-top: 1ex;
                padding-top: 10px;
                background-color: #34495e;
                color: #ecf0f1; /* Changed to light text color */
            }
            QGroupBox::title {
                subcontrol-origin: margin;
                left: 10px;
                padding: 0 5px 0 5px;
                color: #ecf0f1;
            }
            QPushButton {
                background-color: #3498db;
                border: none;
                color: white;
                padding: 8px 16px;
                border-radius: 4px;
                font-weight: bold;
                min-height: 30px;
                min-width: 120px;
            }
            QPushButton:hover {
                background-color: #2980b9;
            }
            QPushButton:pressed {
                background-color: #21618c;
            }
            QPushButton:checked {
                background-color: #2c3e50;
            }
            QPushButton:disabled {
                background-color: #7f8c8d;
                color: #bdc3c7;
            }
            QComboBox {
                padding: 5px;
                border: 1px solid #34495e;
                border-radius: 4px;
                background-color: #2c3e50;
                color: #ecf0f1; /* Changed to light text color */
                min-height: 30px;
            }
            QLabel {
                color: #ecf0f1; /* Changed to light text color */
            }
            QTableWidget {
                gridline-color: #34495e;
                border: 1px solid #34495e;
                background-color: #2c3e50;
                color: #ecf0f1; /* Changed to light text color */
                alternate-background-color: #34495e;
            }
            QHeaderView::section {
                background-color: #3498db;
                color: white;
                padding: 4px;
                border: 1px solid #2980b9;
            }
            QTextEdit {
                border: 1px solid #34495e;
                border-radius: 4px;
                background-color: #2c3e50;
                color: #ecf0f1; /* Changed to light text color */
            }
            QTabWidget::pane {
                border: 1px solid #34495e;
                border-radius: 4px;
                background-color: #2c3e50;
            }
            QTabBar::tab {
                background-color: #34495e;
                color: #ecf0f1; /* Changed to light text color */
                padding: 8px 16px;
                border-top-left-radius: 4px;
                border-top-right-radius: 4px;
            }
            QTabBar::tab:selected {
                background-color: #3498db;
                color: white;
            }
            QMenuBar {
                background-color: #34495e;
                color: #ecf0f1; /* Changed to light text color */
            }
            QMenuBar::item:selected {
                background-color: #3498db;
                color: white;
            }
            QMenu {
                background-color: #2c3e50;
                border: 1px solid #34495e;
                color: #ecf0f1; /* Changed to light text color */
            }
            QMenu::item:selected {
                background-color: #3498db;
                color: white;
            }
            QFrame {
                background-color: #34495e;
                border-radius: 4px;
                color: #ecf0f1; /* Changed to light text color */
            }
        """)
        self.dark_mode = True
    
    def toggle_dark_mode(self):
        """Toggle between light and dark mode"""
        if self.dark_mode:
            self.apply_light_theme()
        else:
            self.apply_dark_theme()
    
    def show_about(self):
        """Show about dialog"""
        QMessageBox.about(self, "About Staff Monitoring System",
                         "Staff Monitoring System\n\n"
                         "A comprehensive solution for tracking staff performance, "
                         "customer interactions, and peak hours analysis.\n\n"
                         "Features:\n"
                         "- Real-time staff tracking and classification\n"
                         "- Activity timeline and distribution charts\n"
                         "- Peak hours analysis\n"
                         "- Detailed performance reports\n"
                         "- Support for multiple video sources (webcam, video files, RTSP)\n\n"
                         "Built with Python, OpenCV, YOLOv8, and PyQt5.")
    
    def generate_weekly_report(self):
        """Generate a weekly report"""
        dialog = WeeklyReportDialog(self)
        if dialog.exec_() == QDialog.Accepted:
            start_date, end_date = dialog.get_dates()
            directory = QFileDialog.getExistingDirectory(self, "Select Export Directory")
            if directory:
                report_path = self.backend.generate_weekly_report(start_date, end_date, directory)
                QMessageBox.information(self, "Weekly Report Generated", 
                                      f"Weekly report has been saved to:\n{report_path}")
    
    def on_source_changed(self, source_type):
        """Handle source type change"""
        if source_type == "RTSP Stream":
            self.browse_btn.setVisible(False)
            self.rtsp_url.setVisible(True)
            self.nest_camera_combo.setVisible(False)
            self.source_label.setText("Current: RTSP Stream")
        elif source_type == "Video File":
            self.browse_btn.setVisible(True)
            self.rtsp_url.setVisible(False)
            self.nest_camera_combo.setVisible(False)
            self.source_label.setText(f"Current: {os.path.basename(self.backend.video_source)}")
        elif source_type == "Nest Camera":
            self.browse_btn.setVisible(False)
            self.rtsp_url.setVisible(False)
            self.nest_camera_combo.setVisible(True)
            self.source_label.setText("Fetching Nest cameras...")
            self.discover_nest_cameras()
        else:  # Webcam
            self.browse_btn.setVisible(False)
            self.rtsp_url.setVisible(False)
            self.nest_camera_combo.setVisible(False)
            self.source_label.setText("Current: Webcam")
            
    def discover_nest_cameras(self):
        """Discover Nest cameras in a background thread."""
        self.status_label.setText("📡 Discovering Nest cameras...")
        self.discovery_thread = DiscoveryThread(self)
        self.discovery_thread.devices_discovered.connect(self.on_nest_cameras_discovered)
        self.discovery_thread.discovery_failed.connect(self.on_nest_discovery_failed)
        self.discovery_thread.start()
        
    def on_nest_cameras_discovered(self, devices):
        self.nest_camera_combo.clear()
        if not devices:
            self.nest_camera_combo.addItem("No cameras found")
            self.source_label.setText("No Nest cameras found")
        else:
            for dev in devices:
                self.nest_camera_combo.addItem(dev['name'], userData=dev['id'])
            self.source_label.setText("Select a Nest camera")
        self.status_label.setText("✅ Nest cameras loaded")
        
    def on_nest_discovery_failed(self, error_msg):
        QMessageBox.critical(self, "Nest Error", f"Failed to discover cameras:\n{error_msg}")
        self.status_label.setText("❌ Nest discovery failed")
        self.nest_camera_combo.addItem("Discovery failed")
            
    def on_nest_camera_selected(self, index):
        """Handle nest camera selection - automatically switch to new camera if streaming"""
        if index >= 0:  # Valid selection
            camera_id = self.nest_camera_combo.itemData(index)
            camera_name = self.nest_camera_combo.currentText()
            
            if camera_id:
                # Update UI to show selection
                self.source_label.setText(f"Selected: {camera_name}")
                logger.info(f"Nest camera selected: {camera_name} ({camera_id[:50]}...)")
                
                # If currently streaming, automatically switch to the new camera
                if (hasattr(self, 'webrtc_streamer') and self.webrtc_streamer and 
                    hasattr(self, 'stop_btn') and self.stop_btn.isEnabled()):
                    logger.info(f"🔄 Auto-switching from current camera to: {camera_name}")
                    self.status_label.setText(f"🔄 Switching to {camera_name}...")
                    
                    # Stop current stream
                    self.stop_nest_streaming()
                    
                    # Wait a moment for cleanup
                    QTimer.singleShot(1000, lambda: self.start_nest_streaming(camera_id))
            else:
                self.source_label.setText("No camera selected")
    
    def stop_nest_streaming(self):
        """Stop the Nest camera stream cleanly"""
        # Stop timers
        if hasattr(self, 'nest_frame_timer'):
            self.nest_frame_timer.stop()
        if hasattr(self, 'nest_keepalive_timer'):
            self.nest_keepalive_timer.stop()
        if hasattr(self, 'nest_health_timer'):
            self.nest_health_timer.stop()
            
        # Stop Nest streamer if active
        if hasattr(self, 'webrtc_streamer') and self.webrtc_streamer:
            try:
                self.webrtc_streamer.stop()
            except Exception as e:
                logger.error(f"Error stopping WebRTC: {e}")
            finally:
                self.webrtc_streamer = None
        
        # Clear processor
        if hasattr(self, 'nest_processor'):
            self.nest_processor = None
        
        logger.info("✅ Nest streaming stopped")


    
    def set_config_mode(self):
        self.backend.program_state = CONFIG_MODE
        self.config_mode_btn.setChecked(True)
        self.tracking_mode_btn.setChecked(False)
        self.status_label.setText("Configuration Mode - Draw ROIs for staff and customer areas")
        
    def set_tracking_mode(self):
        self.backend.program_state = TRACKING_MODE
        self.tracking_mode_btn.setChecked(True)
        self.config_mode_btn.setChecked(False)
        self.status_label.setText("Tracking Mode - Processing video and tracking staff")
        
        # If Nest stream is active, initialize processor
        if hasattr(self, 'webrtc_streamer') and self.webrtc_streamer and self.webrtc_streamer.is_ready():
            if not hasattr(self, 'nest_processor') or not self.nest_processor:
                logger.info("🔄 Initializing YOLO processor for existing Nest stream...")
                self.init_nest_processor()
        
    def add_staff_roi(self):
        if self.backend.current_roi and len(self.backend.current_roi) > 2:
            self.backend.rois.append({'points': self.backend.current_roi, 'type': 'staff'})
            self.backend.current_roi = []
            self.update_roi_list()
            self.status_label.setText("Staff ROI added")
        
    def add_customer_roi(self):
        if self.backend.current_roi and len(self.backend.current_roi) > 2:
            self.backend.rois.append({'points': self.backend.current_roi, 'type': 'customer'})
            self.backend.current_roi = []
            self.update_roi_list()
            self.status_label.setText("Customer ROI added")
        
    def reset_rois(self):
        self.backend.rois = []
        self.backend.current_roi = []
        self.backend.roi_points = []
        self.backend.drawing_roi = False
        self.backend.object_classifications = {}
        self.update_roi_list()
        self.status_label.setText("ROIs reset")
        
    def update_roi_list(self):
        text = ""
        for i, roi in enumerate(self.backend.rois):
            text += f"ROI {i+1}: {roi['type']} ({len(roi['points'])} points)\n"
        
    def browse_video_file(self):
        file_path, _ = QFileDialog.getOpenFileName(
            self, "Open Video File", "", "Video Files (*.mp4 *.avi *.mov *.mkv)"
        )
        if file_path:
            self.backend.video_source = file_path
            self.source_label.setText(f"Current: {os.path.basename(file_path)}")
            
    def start_nest_streaming(self, device_id):
        """Start streaming from a Nest camera with enhanced error handling and retry logic."""
        max_retries = 3
        retry_delay = 2  # seconds
        
        for attempt in range(max_retries):
            try:
                logger.info(f"🔄 Attempting to connect to Nest camera (attempt {attempt + 1}/{max_retries})...")
                self.status_label.setText(f"🔄 Connecting to camera (attempt {attempt + 1}/{max_retries})...")
                
                # Clean up any existing connection first
                if hasattr(self, 'webrtc_streamer') and self.webrtc_streamer:
                    logger.info("Cleaning up existing connection...")
                    try:
                        self.webrtc_streamer.stop()
                        time.sleep(1)  # Wait for cleanup
                    except:
                        pass
                    self.webrtc_streamer = None
                
                # Initialize Nest bridge if needed
                if self.nest_bridge is None:
                    self.nest_bridge = NestBridge()

                if not hasattr(self.nest_bridge, 'sdm_api'):
                    from nest_bridge.sdm_api import SmartDeviceManagementAPI
                    self.nest_bridge.sdm_api = SmartDeviceManagementAPI()

                # Store device_id for reconnection
                self.current_device_id = device_id

                # Create WebRTC streamer with fresh connection
                logger.info("Creating WebRTC streamer...")
                self.webrtc_streamer = WebRtcStreamer(self.nest_bridge.sdm_api, device_id)
                
                # Configure reconnection handlers (if supported by WebRTC client)
                if hasattr(self.webrtc_streamer, 'on_connection_lost'):
                    self.webrtc_streamer.on_connection_lost = self.handle_nest_connection_lost
                
                # Start negotiation
                logger.info("Starting WebRTC negotiation...")
                self.webrtc_streamer.start_negotiation()

                # Wait for connection with extended timeout
                connection_timeout = 15  # Increased to 15 seconds
                start_time = time.time()
                connected = False
                
                while time.time() - start_time < connection_timeout:
                    if self.webrtc_streamer.is_ready():
                        connected = True
                        logger.info("✅ WebRTC connection established!")
                        break
                    time.sleep(0.5)
                    # Show progress
                    elapsed = int(time.time() - start_time)
                    self.status_label.setText(f"⏳ Connecting... {elapsed}s/{connection_timeout}s")

                if not connected:
                    raise Exception(f"Connection timeout after {connection_timeout}s - camera did not respond")

                # Wait for video track to become active
                logger.info("⏳ Waiting for video frames...")
                self.status_label.setText("⏳ Waiting for video frames...")
                time.sleep(3)  # Give more time for frames to start flowing
                
                # Check if we're receiving frames with multiple attempts
                test_frame = None
                for i in range(5):
                    test_frame = self.webrtc_streamer.read_frame()
                    if test_frame is not None:
                        logger.info(f"✅ Test frame received! Shape: {test_frame.shape}")
                        break
                    time.sleep(0.5)
                
                if test_frame is None:
                    logger.warning("⚠️ No frames received yet, but will continue polling...")
                
                # Initialize YOLO processor BEFORE starting the frame timer
                if self.backend.program_state == TRACKING_MODE:
                    logger.info("🔄 Initializing YOLO processor for tracking mode...")
                    self.init_nest_processor()
                
                # Set up frame polling timer (WebRTC client uses read_frame(), not callbacks)
                if not hasattr(self, 'nest_frame_timer'):
                    self.nest_frame_timer = QTimer()
                self.nest_frame_timer.timeout.connect(self.poll_nest_frames)
                self.nest_frame_timer.start(33)  # Poll at ~30 FPS (33ms)
                
                # Reset frame counter for diagnostics
                self._no_frame_counter = 0

                # Stop the general frame_timer since we have a dedicated Nest timer
                if hasattr(self, 'frame_timer'):
                    self.frame_timer.stop()

                # Set up automatic reconnection timer (5 minutes - just before Nest timeout)
                if not hasattr(self, 'nest_keepalive_timer'):
                    self.nest_keepalive_timer = QTimer()
                self.nest_keepalive_timer.timeout.connect(self.refresh_nest_connection)
                self.nest_keepalive_timer.start(270000)  # 4.5 minutes (270 seconds)
                
                # Track last frame time for health monitoring
                self.last_nest_frame_time = time.time()
                
                # Set up health check timer
                if not hasattr(self, 'nest_health_timer'):
                    self.nest_health_timer = QTimer()
                self.nest_health_timer.timeout.connect(self.check_nest_health)
                self.nest_health_timer.start(5000)  # Check every 5 seconds

                self.stop_btn.setEnabled(True)
                self.start_btn.setEnabled(False)
                
                if self.backend.program_state == TRACKING_MODE:
                    self.status_label.setText("🟢 Nest stream active - Tracking enabled")
                else:
                    self.status_label.setText("🟢 Nest stream active")
                
                logger.info("✅ Nest camera streaming started successfully")
                return  # Success! Exit the retry loop
                
            except Exception as e:
                logger.error(f"❌ Connection attempt {attempt + 1} failed: {e}")
                import traceback
                traceback.print_exc()
                
                # Clean up failed connection
                if hasattr(self, 'webrtc_streamer') and self.webrtc_streamer:
                    try:
                        self.webrtc_streamer.stop()
                    except:
                        pass
                    self.webrtc_streamer = None
                
                # If this was the last attempt, show error and give up
                if attempt == max_retries - 1:
                    error_msg = f"Failed to connect after {max_retries} attempts:\n{str(e)}"
                    QMessageBox.critical(self, "Nest Connection Error", error_msg)
                    self.status_label.setText("❌ Nest connection failed")
                    return
                
                # Wait before retrying
                logger.info(f"⏳ Waiting {retry_delay} seconds before retry...")
                self.status_label.setText(f"⏳ Retry in {retry_delay}s...")
                time.sleep(retry_delay)
                retry_delay *= 1.5  # Exponential backoff

    def init_nest_processor(self):
        """Initialize YOLO model and tracker for Nest stream processing"""
        try:
            # Test filterpy import first
            try:
                import filterpy
                logger.info(f"✅ filterpy version: {filterpy.__version__}")
            except ImportError as e:
                logger.error(f"❌ filterpy import failed: {e}")
                # Try to import it from the tracker's perspective
                import sys
                logger.info(f"Python path: {sys.path}")
                raise
            
            from yolov8.ultralytics.nn.autobackend import AutoBackend
            from yolov8.ultralytics.yolo.utils.torch_utils import select_device
            from yolov8.ultralytics.yolo.utils.checks import check_imgsz
            from trackers.multi_tracker_zoo import create_tracker
            
            # Load YOLO model
            device = select_device('')
            model = AutoBackend('yolov8x.pt', device=device, dnn=False, fp16=False)
            stride, names, pt = model.stride, model.names, model.pt
            imgsz = check_imgsz((736, 736), stride=stride)
            
            # Create tracker with proper error handling
            logger.info("Creating OCSORT tracker...")
            try:
                tracker = create_tracker(
                    'ocsort',
                    'trackers/ocsort/configs/ocsort.yaml',
                    WEIGHTS / 'lmbn_n_cuhk03_d.pt',
                    device,
                    False
                )
                logger.info("✅ Tracker created successfully")
            except Exception as e:
                logger.error(f"❌ Tracker creation failed: {e}")
                import traceback
                traceback.print_exc()
                raise
            
            # Create processor object to hold model and tracker
            self.nest_processor = type('NestProcessor', (), {
                'model': model,
                'tracker': tracker,
                'device': device,
                'imgsz': imgsz,
                'stride': stride,
                'names': names,
                'conf_thres': 0.50,
                'iou_thres': 0.45,
                'classes': [0],  # person class only
                'process_frame': self.process_nest_frame
            })()
            
            logger.info("✅ YOLO processor initialized for Nest stream")
            
        except Exception as e:
            logger.error(f"❌ Failed to initialize Nest processor: {e}")
            import traceback
            traceback.print_exc()
            self.nest_processor = None
    
    def process_nest_frame(self, frame):
        """Process a single frame with YOLO detection and tracking - runs in background thread"""
        try:
            if not hasattr(self, 'nest_processor') or not self.nest_processor:
                return None
            
            import torch
            from yolov8.ultralytics.yolo.utils.ops import non_max_suppression, scale_boxes
            from yolov8.ultralytics.yolo.data.augment import LetterBox
            
            processor = self.nest_processor
            
            # Preprocess frame
            img = LetterBox(processor.imgsz, stride=processor.stride)(image=frame)
            img = img.transpose((2, 0, 1))[::-1]  # HWC to CHW, BGR to RGB
            img = np.ascontiguousarray(img)
            img = torch.from_numpy(img).to(processor.device)
            img = img.half() if processor.device.type != 'cpu' else img.float()
            img /= 255.0
            if len(img.shape) == 3:
                img = img[None]
            
            # Run inference
            with torch.no_grad():
                pred = processor.model(img, augment=False, visualize=False)
            
            # NMS
            pred = non_max_suppression(
                pred,
                processor.conf_thres,
                processor.iou_thres,
                processor.classes,
                agnostic=False,
                max_det=50
            )
            
            # Process detections
            detection_timestamp = time.time()
            detections_for_render = []

            for i, det in enumerate(pred):
                if len(det):
                    # Rescale boxes from img_size to im0 size
                    det[:, :4] = scale_boxes(img.shape[2:], det[:, :4], frame.shape).round()
                    
                    # Update tracker
                    try:
                        outputs = processor.tracker.update(det.cpu(), frame)
                    except Exception as tracker_error:
                        logger.error(f"Tracker update failed: {tracker_error}")
                        # Fall back to storing detections without tracking IDs
                        for *bbox, conf, cls in det:
                            x1, y1, x2, y2 = map(int, bbox)
                            detections_for_render.append({
                                'bbox': (x1, y1, x2, y2),
                                'track_id': None,
                                'classification': 'unknown',
                                'confidence': float(conf)
                            })
                        return {
                            'timestamp': detection_timestamp,
                            'detections': detections_for_render
                        }
                    
                    # Draw tracked detections
                    if len(outputs) > 0:
                        # Extract tracking data
                        bbox_xyxy = outputs[:, :4]
                        identities = outputs[:, 4]
                        object_id = outputs[:, -2]
                        confidences = outputs[:, 6]
                        
                        # Classify objects based on ROI
                        for j, box in enumerate(bbox_xyxy):
                            track_id = int(identities[j])
                            x1, y1, x2, y2 = [int(i) for i in box]
                            bottom_center = (int((x1+x2)/2), int(y2))  # Bottom center point
                            
                            # First try ROI-based classification
                            roi_classification = None
                            for roi in self.backend.rois:
                                if self.backend.is_point_in_roi(bottom_center, roi['points']):
                                    roi_classification = roi['type']
                                    break
                            
                            # If ROI classification found, use it directly
                            if roi_classification:
                                self.backend.object_classifications[track_id] = roi_classification
                            else:
                                # Use behavior-based classification as fallback
                                classification = self.backend.classify_person_by_behavior(track_id, box, time.time())
                                self.backend.object_classifications[track_id] = classification
                        
                        # Update object states
                        if hasattr(self.backend, 'update_object_states'):
                            self.backend.update_object_states(identities, bbox_xyxy)
                        
                        # Update staff time tracking
                        for j, track_id_val in enumerate(identities):
                            track_id = int(track_id_val)
                            if self.backend.object_classifications.get(track_id) == "staff":
                                state = self.backend.object_states.get(track_id, "active")
                                if hasattr(self.backend, 'update_staff_time_data'):
                                    self.backend.update_staff_time_data(track_id, state, 1/30)
                        
                        # Track zone times
                        if hasattr(self.backend, 'track_zone_times'):
                            self.backend.track_zone_times(identities, bbox_xyxy, time.time())
                        
                        # Track interactions
                        if hasattr(self.backend, 'track_interactions'):
                            self.backend.track_interactions(identities, bbox_xyxy, time.time())
                        
                        # Draw bounding boxes and labels
                        for j, output in enumerate(outputs):
                            bbox = output[0:4]
                            track_id = int(output[4])
                            cls = int(output[5])
                            conf = output[6]
                            
                            # Get classification and color
                            classification = self.backend.object_classifications.get(track_id, "unknown")
                            x1, y1, x2, y2 = map(int, bbox)
                            detections_for_render.append({
                                'bbox': (x1, y1, x2, y2),
                                'track_id': track_id,
                                'classification': classification,
                                'confidence': float(conf)
                            })
                        
                        # Update metrics periodically
                        if not hasattr(self, '_last_metrics_update'):
                            self._last_metrics_update = time.time()
                            self._nest_frame_count = 0
                        
                        self._nest_frame_count += 1
                        
                        # Update metrics every 2 seconds
                        if time.time() - self._last_metrics_update > 2.0:
                            self.update_nest_metrics()
                            self._last_metrics_update = time.time()
            
            return {
                'timestamp': detection_timestamp,
                'detections': detections_for_render
            }
            
        except Exception as e:
            logger.error(f"Error processing frame: {e}")
            import traceback
            traceback.print_exc()
            return None
    
    def update_nest_metrics(self):
        """Update UI metrics from backend tracking data"""
        try:
            # Calculate metrics from backend
            staff_count = len([id for id, cls in self.backend.object_classifications.items() if cls == "staff"])
            customer_count = len([id for id, cls in self.backend.object_classifications.items() if cls == "customer"])
            active_staff = len([id for id, state in self.backend.object_states.items() 
                              if state == "active" and self.backend.object_classifications.get(id) == "staff"])
            idle_staff = len([id for id, state in self.backend.object_states.items() 
                            if state == "idle" and self.backend.object_classifications.get(id) == "staff"])
            interacting_staff = len([id for id, state in self.backend.object_states.items() 
                                   if state == "interaction" and self.backend.object_classifications.get(id) == "staff"])
            
            logger.info(f"📊 METRICS UPDATE: Staff={staff_count}, Customer={customer_count}, Active={active_staff}, Idle={idle_staff}, Interact={interacting_staff}, Frame={self._nest_frame_count}")
            logger.info(f"📊 Backend State: Classifications={dict(self.backend.object_classifications)}, States={dict(self.backend.object_states)}")
            
            # Create stats dictionary
            stats = {
                'staff_count': staff_count,
                'customer_count': customer_count,
                'active_staff': active_staff,
                'idle_staff': idle_staff,
                'interacting_staff': interacting_staff,
                'frame_count': self._nest_frame_count
            }
            
            # Update UI directly
            self.update_stats(stats)
            
            # Also update key metrics
            total_people = staff_count + customer_count
            active_time_pct = (active_staff / staff_count * 100) if staff_count > 0 else 0
            interaction_time_pct = (interacting_staff / staff_count * 100) if staff_count > 0 else 0
            
            key_metrics = {
                'total_people': total_people,
                'total_staff': staff_count,
                'total_customers': customer_count,
                'avg_active_pct': active_time_pct,
                'avg_idle_pct': 100 - active_time_pct - interaction_time_pct,
                'avg_interaction_pct': interaction_time_pct,
                'total_interaction_count': len(self.backend.interactions),
                'total_interaction_time': 0,
                'avg_session_duration': 0  # TODO: Calculate properly
            }
            
            # Pass all three required arguments
            self.update_key_metrics(key_metrics, self.backend.object_classifications, self.backend.object_states)
            
        except Exception as e:
            logger.error(f"Error updating nest metrics: {e}")

    def poll_nest_frames(self):
        """Poll frames from WebRTC streamer - display immediately and queue for processing"""
        try:
            if not hasattr(self, 'webrtc_streamer') or not self.webrtc_streamer:
                return
            
            # Check if streamer is ready
            if not self.webrtc_streamer.is_ready():
                return
                
            current_time = time.time()
            
            # Read frame from the WebRTC stream
            frame = self.webrtc_streamer.read_frame()
            
            if frame is not None:
                # Update last frame time for health monitoring
                self.last_nest_frame_time = current_time

                if self.backend.program_state == TRACKING_MODE:
                    # In tracking mode, overlay latest detections on the CURRENT frame
                    # Use non-blocking lock to avoid micro-pauses
                    detections_to_draw = None
                    
                    # Non-blocking lock attempt - skip drawing if locked to avoid stutter
                    lock_acquired = self._detection_lock.acquire(blocking=False)
                    if lock_acquired:
                        try:
                            if self._latest_detections is not None:
                                detection_time = self._latest_detection_time
                                # Only use detections if fresh (< 1.0 seconds old)
                                if (current_time - detection_time) < 1.0:
                                    detections_list = self._latest_detections.get('detections', [])
                                    # Create shallow copy for thread safety
                                    detections_to_draw = [det.copy() for det in detections_list]
                        finally:
                            self._detection_lock.release()

                    # Draw detections if available (fast in-place drawing)
                    if detections_to_draw:
                        self._overlay_detections_fast(frame, detections_to_draw)

                    self.update_video_frame(frame)
                else:
                    # Config mode: just display raw frame
                    self.update_video_frame(frame)

                # Add frame to queue for background YOLO processing (non-blocking)
                # Drop oldest frame if queue is full to prevent backup
                if self.frame_queue.full():
                    try:
                        self.frame_queue.get_nowait()  # Remove oldest frame
                    except:
                        pass
                
                try:
                    self.frame_queue.put_nowait(frame.copy())
                except:
                    pass
                    
        except Exception as e:
            logger.error(f"Error polling Nest frame: {e}")
    
    def _frame_processor_thread(self):
        """Background thread that processes frames with YOLO and stores detection results"""
        logger.info("🎬 Frame processor thread started")
        
        while not self._stop_processing_event.is_set():
            try:
                # Get the LATEST frame from queue, discarding old ones
                frame = None
                
                # Drain the queue to get the most recent frame only
                while not self.frame_queue.empty():
                    try:
                        frame = self.frame_queue.get_nowait()
                    except:
                        break
                
                if frame is None:
                    # No frame available, wait a bit
                    time.sleep(0.05)  # Increased from 0.01 to reduce CPU usage
                    continue
                
                # Only process if in Tracking Mode
                if self.backend.program_state == TRACKING_MODE and hasattr(self, 'nest_processor') and self.nest_processor:
                    now = time.time()
                    if (now - self._last_detection_process) < self._detection_interval:
                        # Skip processing to maintain desired detection FPS
                        continue

                    # Process frame with YOLO to get detection results
                    detection_payload = self.process_nest_frame(frame)
                    
                    if detection_payload is not None:
                        # Pre-create the copy outside the lock to minimize lock time
                        detection_copy = {
                            'timestamp': detection_payload.get('timestamp', now),
                            'detections': [det.copy() for det in detection_payload.get('detections', [])]
                        }
                        
                        # Quick lock/unlock to store detection data
                        with self._detection_lock:
                            self._latest_detections = detection_copy
                            self._latest_detection_time = detection_copy['timestamp']
                    
                    self._last_detection_process = now
                    
            except Exception as e:
                if not self._stop_processing_event.is_set():
                    # Only log if not shutting down and not a queue empty error
                    if "Empty" not in str(e):
                        import traceback
                        logger.error(f"Error in frame processor thread: {e}")
                        logger.error(f"Traceback: {traceback.format_exc()}")
                continue
        
        logger.info("🛑 Frame processor thread stopped")

    def handle_nest_connection_lost(self):
        """Handle WebRTC connection loss with automatic reconnection"""
        logger.warning("⚠️ Nest connection lost, attempting reconnection...")
        self.status_label.setText("⚠️ Connection lost - reconnecting...")
        
        # Stop timers
        if hasattr(self, 'nest_frame_timer'):
            self.nest_frame_timer.stop()
        if hasattr(self, 'nest_keepalive_timer'):
            self.nest_keepalive_timer.stop()
        if hasattr(self, 'nest_health_timer'):
            self.nest_health_timer.stop()
        
        # Clear buffers
        frame_buffer.clear()
        frame_quality_checker.consecutive_errors = 0
        
        try:
            # Stop existing stream
            if hasattr(self, 'webrtc_streamer') and self.webrtc_streamer:
                try:
                    self.webrtc_streamer.stop()
                except:
                    pass
                self.webrtc_streamer = None
                
            # Get current device ID
            if hasattr(self, 'current_device_id') and self.current_device_id:
                # Wait briefly before reconnecting
                QTimer.singleShot(3000, lambda: self.start_nest_streaming(self.current_device_id))
            else:
                self.status_label.setText("❌ Cannot reconnect - no camera selected")
                
        except Exception as e:
            logger.error(f"Reconnection failed: {e}")
            self.status_label.setText(f"❌ Reconnection failed: {str(e)}")

    def refresh_nest_connection(self):
        """Proactively refresh Nest connection before 5-minute timeout"""
        logger.info("🔄 Refreshing Nest connection (preventive reconnect)...")
        self.status_label.setText("🔄 Refreshing connection...")
        
        # This prevents the 5-minute timeout by re-establishing the connection
        if hasattr(self, 'current_device_id') and self.current_device_id:
            self.handle_nest_connection_lost()
        
    def check_nest_health(self):
        """Monitor Nest stream health and detect stale connections"""
        if not hasattr(self, 'last_nest_frame_time'):
            return
            
        # Check if we've received frames recently
        time_since_last_frame = time.time() - self.last_nest_frame_time
        
        if time_since_last_frame > 10:  # No frames for 10 seconds
            logger.warning(f"⚠️ No frames received for {time_since_last_frame:.1f} seconds")
            self.status_label.setText(f"⚠️ Stream stalled ({int(time_since_last_frame)}s)")
            
            # If stalled for too long, force reconnect
            if time_since_last_frame > 30:  # 30 seconds without frames
                logger.error("❌ Stream appears dead, forcing reconnection...")
                self.handle_nest_connection_lost()

    def handle_nest_connection_lost(self):
        """Handle WebRTC connection loss with automatic reconnection"""
        logger.warning("⚠️ Nest connection lost, attempting reconnection...")
        self.status_label.setText("⚠️ Connection lost - reconnecting...")
        
        # Clear buffers
        frame_buffer.clear()
        frame_quality_checker.consecutive_errors = 0
        
        try:
            # Stop existing stream
            if hasattr(self, 'webrtc_streamer') and self.webrtc_streamer:
                try:
                    self.webrtc_streamer.stop()
                except:
                    pass
                self.webrtc_streamer = None
                
            # Get current device ID
            if hasattr(self, 'current_device_id') and self.current_device_id:
                # Wait briefly before reconnecting
                QTimer.singleShot(3000, lambda: self.start_nest_streaming(self.current_device_id))
            else:
                self.status_label.setText("❌ Cannot reconnect - no camera selected")
                
        except Exception as e:
            logger.error(f"Reconnection failed: {e}")
            self.status_label.setText(f"❌ Reconnection failed: {str(e)}")

    def _handle_nest_frame_with_recovery(self, frame):
        """Handle incoming frames with error checking and recovery."""
        try:
            # Update last frame time for health monitoring
            self.last_nest_frame_time = time.time()
            
            if frame is None:
                return
                
            # Basic frame validation
            if not hasattr(frame, 'to_ndarray'):
                logger.warning("Invalid frame: missing to_ndarray method")
                frame_quality_checker.consecutive_errors += 1
                if frame_quality_checker.should_reset_decoder():
                    logger.error("Too many consecutive errors, requesting reconnection")
                    self.handle_nest_connection_lost()
                return
                
            # Convert frame with error handling
            try:
                frame_data = frame.to_ndarray(format="bgr24")
            except Exception as e:
                logger.error(f"Frame conversion error: {e}")
                frame_quality_checker.consecutive_errors += 1
                if frame_quality_checker.should_reset_decoder():
                    self.handle_nest_connection_lost()
                return
                
            # Check frame quality
            is_good, processed_frame = frame_quality_checker.check_frame(frame_data)
            
            if not is_good:
                logger.warning("Poor quality frame detected, using last good frame")
                if processed_frame is not None:
                    frame_data = processed_frame
                else:
                    return
                    
            # Add to buffer for smoothing
            frame_buffer.add_frame(frame_data, time.time())
            
            # Get frame from buffer (this smooths out jitter)
            buffered_frame = frame_buffer.get_frame()
            if buffered_frame is not None:
                self.update_video_frame(buffered_frame)
                
        except Exception as e:
            logger.error(f"Error in frame handling: {e}")
            import traceback
            traceback.print_exc()
            frame_quality_checker.consecutive_errors += 1
            if frame_quality_checker.should_reset_decoder():
                self.handle_nest_connection_lost()

    def fetch_and_update_nest_frame(self):
        """Legacy method - Nest frames are now handled via callback."""
        # This method is no longer needed as frames are handled via _handle_nest_frame_with_recovery
        # Keep it for backward compatibility but do nothing
        pass
    
    def start_processing(self):
        # Get the selected source
        source_type = self.source_combo.currentText()

        if source_type == "Nest Camera":
            if self.nest_camera_combo.count() == 0 or self.nest_camera_combo.currentText() == "No cameras found":
                QMessageBox.warning(self, "Error", "No Nest camera available")
                return
            device_id = self.nest_camera_combo.currentData()
            if not device_id:
                QMessageBox.warning(self, "Error", "Invalid Nest camera selected")
                return
            self.start_nest_streaming(device_id)

            # Start the background processing thread
            if self._processing_thread is None or not self._processing_thread.is_alive():
                self._stop_processing_event.clear()
                self._processing_thread = threading.Thread(target=self._frame_processor_thread, daemon=True)
                self._processing_thread.start()
                logger.info("🚀 Started background frame processing thread.")
            return
            
        # Handle other source types
        if source_type == "Webcam":
            source = 0
        elif source_type == "Video File":
            source = self.backend.video_source
        elif source_type == "RTSP Stream":
            source = self.rtsp_url.text()
            
        # Configuration for the tracking
        config = {
            'source': source,
            'yolo_weights': 'yolov8x.pt',
            'reid_weights': WEIGHTS / 'lmbn_n_cuhk03_d.pt',
            'tracking_method': 'ocsort',
            'tracking_config': 'trackers/ocsort/configs/ocsort.yaml',
            'imgsz': (736, 736),
            'conf_thres': 0.50,
            'iou_thres': 0.45,
            'max_det': 1000,
            'device': '',
            'show_vid': True,
            'save_txt': False,
            'save_conf': False,
            'save_crop': False,
            'save_trajectories': True,
            'save_vid': False,
            'nosave': False,
            'classes': [0],
            'agnostic_nms': False,
            'augment': False,
            'visualize': False,
            'update': False,
            'project': ROOT / 'runs' / 'track',
            'name': 'exp',
            'exist_ok': False,
            'line_thickness': 2,
            'hide_labels': False,
            'hide_conf': False,
            'hide_class': False,
            'half': False,
            'dnn': False,
            'vid_stride': 1,
            'retina_masks': False,
        }
        
        # Create and start processing thread
        self.processing_thread = ProcessingThread(source, config, self.backend)
        self.processing_thread.update_frame.connect(self.update_video_frame)
        self.processing_thread.update_stats.connect(self.update_stats)
        self.processing_thread.update_chart_data.connect(self.generate_charts)
        self.processing_thread.update_performance_data.connect(self.update_performance_table)
        self.processing_thread.update_key_metrics.connect(self.update_key_metrics)
        self.processing_thread.processing_finished.connect(self.processing_finished)
        self.processing_thread.start()
        
        # Update UI
        self.start_btn.setEnabled(False)
        self.stop_btn.setEnabled(True)
        self.status_label.setText("Processing started")
        
    def stop_processing(self):
        logger.info("🛑 Stopping processing...")
        
        # Signal the processing thread to stop
        self._stop_processing_event.set()
        
        # Stop Nest streaming if active
        if hasattr(self, 'webrtc_streamer') and self.webrtc_streamer:
            self.stop_nest_streaming()

        # Wait for the processing thread to finish
        if self._processing_thread and self._processing_thread.is_alive():
            logger.info("⏳ Waiting for processing thread to finish...")
            self._processing_thread.join(timeout=3.0)
            if self._processing_thread.is_alive():
                logger.warning("⚠️ Processing thread did not stop in time.")
            else:
                logger.info("✅ Processing thread stopped.")
        self._processing_thread = None
        
        # Clear the frame queue
        while not self.frame_queue.empty():
            try:
                self.frame_queue.get_nowait()
            except:
                break

        # Stop the frame timer
        if hasattr(self, 'frame_timer'):
            self.frame_timer.stop()
            # Reconnect to the original handler for regular video processing
            try:
                self.frame_timer.timeout.disconnect()
            except:
                pass

        # Stop regular processing thread if active
        if self.processing_thread:
            self.processing_thread.stop()
            self.processing_thread.wait()
            self.processing_thread = None

        self.start_btn.setEnabled(True)
        self.stop_btn.setEnabled(False)
        self.status_label.setText("⏹️ Processing stopped")
        
    def processing_finished(self):
        self.start_btn.setEnabled(True)
        self.stop_btn.setEnabled(False)
        self.status_label.setText("Processing finished")
        
    def export_data(self):
        # Let user select directory
        directory = QFileDialog.getExistingDirectory(self, "Select Export Directory")
        if directory:
            # Generate summaries
            if self.processing_thread:
                json_path, csv_path, plot_path, peak_plot_path = self.backend.generate_summaries(directory, is_final=True)
                self.status_label.setText(f"Data exported to {directory}")
                QMessageBox.information(self, "Export Complete", 
                                      f"Data has been exported to:\n{json_path}\n{csv_path}\n{plot_path}\n{peak_plot_path}")
            else:
                QMessageBox.warning(self, "Export Error", "No processing data available to export")
            
    def _handle_nest_frame(self, frame):
        """Handle incoming frames from the Nest camera with error checking."""
        try:
            if frame is None:
                return
                
            # Basic frame validation
            if not hasattr(frame, 'to_ndarray'):
                logger.warning("Invalid frame received: missing to_ndarray method")
                return
                
            # Convert frame to numpy array with error handling
            try:
                frame_data = frame.to_ndarray(format="bgr24")
            except Exception as e:
                logger.error(f"Error converting frame: {e}")
                return
                
            if frame_data is None or frame_data.size == 0:
                return
                
            # Check frame dimensions and channels
            if len(frame_data.shape) != 3 or frame_data.shape[2] != 3:
                logger.warning(f"Invalid frame shape: {frame_data.shape}")
                return
                
            # Update the video frame
            self.update_video_frame(frame_data)
            
        except Exception as e:
            logger.error(f"Error in frame handling: {e}")
            import traceback
            traceback.print_exc()
            
    def update_video_frame(self, frame):
        """Update video display with optimized rendering for smooth playback"""
        try:
            if frame is None or not hasattr(frame, 'size') or frame.size == 0:
                return
                
            self.current_frame = frame  # store frame
            h, w, ch = frame.shape
            if h <= 0 or w <= 0:
                return
            
            # Create QImage directly from numpy array data (faster)
            bytes_per_line = ch * w
            qt_image = QImage(frame.data, w, h, bytes_per_line, QImage.Format_RGB888).rgbSwapped()
            
            if not qt_image.isNull():
                # Use FastTransformation for better performance (smoother playback)
                scaled_pixmap = QPixmap.fromImage(qt_image).scaled(
                    self.video_label.width(), 
                    self.video_label.height(), 
                    Qt.KeepAspectRatio, 
                    Qt.FastTransformation  # Changed from SmoothTransformation for speed
                )
                self.video_label.setPixmap(scaled_pixmap)
                    
        except Exception as e:
            # Silently handle errors to prevent flooding console
            if not hasattr(self, '_frame_error_count'):
                self._frame_error_count = 0
            self._frame_error_count += 1
            if self._frame_error_count % 100 == 1:  # Log only first and every 100th error
                logger.error(f"Error in update_video_frame (#{self._frame_error_count}): {e}")
    
    def _overlay_detections(self, frame, detections):
        """Draw detection annotations onto the provided frame (returns new frame)."""
        if not detections:
            return frame

        import cv2

        for det in detections:
            bbox = det.get('bbox')
            if not bbox or len(bbox) != 4:
                continue

            x1, y1, x2, y2 = [int(v) for v in bbox]
            classification = det.get('classification', 'unknown')
            confidence = det.get('confidence', 0.0)
            track_id = det.get('track_id')

            if classification == "staff":
                color = (0, 255, 0)
            elif classification == "customer":
                color = (255, 0, 0)
            else:
                color = (128, 128, 128)

            cv2.rectangle(frame, (x1, y1), (x2, y2), color, 2)

            label_parts = []
            if track_id is not None:
                label_parts.append(f"ID:{track_id}")
            if classification:
                label_parts.append(classification)
            if confidence is not None:
                label_parts.append(f"{confidence:.2f}")

            if label_parts:
                label = " ".join(label_parts)
                cv2.putText(frame, label, (x1, y1 - 10), cv2.FONT_HERSHEY_SIMPLEX, 0.5, color, 2)

        return frame

    def _overlay_detections_fast(self, frame, detections):
        """Draw detection annotations directly onto frame (in-place, optimized for speed)."""
        if not detections:
            return

        import cv2

        for det in detections:
            bbox = det.get('bbox')
            if not bbox or len(bbox) != 4:
                continue

            x1, y1, x2, y2 = bbox[0], bbox[1], bbox[2], bbox[3]
            classification = det.get('classification')
            track_id = det.get('track_id')

            # Fast color lookup
            if classification == "staff":
                color = (0, 255, 0)
            elif classification == "customer":
                color = (255, 0, 0)
            else:
                color = (128, 128, 128)

            # Draw rectangle (optimized - no copying)
            cv2.rectangle(frame, (x1, y1), (x2, y2), color, 2)

            # Draw label (only if track_id exists)
            if track_id is not None:
                label = f"ID:{track_id} {classification}"
                cv2.putText(frame, label, (x1, y1 - 10), cv2.FONT_HERSHEY_SIMPLEX, 0.5, color, 2)

    def generate_charts(self, chart_data):
        """Generate charts from data in the main thread"""
        # Generate timeline chart
        timeline_img = self.generate_timeline_chart(chart_data['timeline_data'])
        if timeline_img is not None:
            h, w, ch = timeline_img.shape
            bytes_per_line = ch * w
            qt_timeline = QImage(timeline_img.data, w, h, bytes_per_line, QImage.Format_RGB888)
            self.timeline_label.setPixmap(QPixmap.fromImage(qt_timeline).scaled(
                self.timeline_label.width(), self.timeline_label.height(), 
                Qt.KeepAspectRatio, Qt.SmoothTransformation))
        
        # Generate pie chart
        pie_img = self.generate_pie_chart(chart_data['pie_data'])
        if pie_img is not None:
            h, w, ch = pie_img.shape
            bytes_per_line = ch * w
            qt_pie = QImage(pie_img.data, w, h, bytes_per_line, QImage.Format_RGB888)
            self.pie_chart_label.setPixmap(QPixmap.fromImage(qt_pie).scaled(
                self.pie_chart_label.width(), self.pie_chart_label.height(), 
                Qt.KeepAspectRatio, Qt.SmoothTransformation))
        
        # Generate peak hours chart
        peak_img = self.generate_peak_hours_chart(chart_data['peak_hours_data'])
        if peak_img is not None:
            h, w, ch = peak_img.shape
            bytes_per_line = ch * w
            qt_peak = QImage(peak_img.data, w, h, bytes_per_line, QImage.Format_RGB888)
            self.peak_hours_label.setPixmap(QPixmap.fromImage(qt_peak).scaled(
                self.peak_hours_label.width(), self.peak_hours_label.height(), 
                Qt.KeepAspectRatio, Qt.SmoothTransformation))
        
        # Also update the peak hours table
        self.update_peak_hours_table()
    
    def generate_timeline_chart(self, timeline_data):
        """Generate timeline chart in the main thread"""
        if not timeline_data:
            # Return empty image if no data
            empty_img = np.ones((300, 600, 3), dtype=np.uint8) * 255
            cv2.putText(empty_img, "No staff data available", (50, 150), 
                       cv2.FONT_HERSHEY_SIMPLEX, 1, (0, 0, 0), 2)
            return empty_img
        
        # Create figure
        plt.figure(figsize=(8, 4))
        
        # Plot each staff member's timeline
        for i, data in enumerate(timeline_data):
            # Convert timestamps to datetime objects for plotting
            start = data['first_seen']
            end = data['last_seen']
            total_seconds = (end - start).total_seconds()
            
            # Calculate percentages
            active_pct = (data['active_time'] / total_seconds) * 100 if total_seconds > 0 else 0
            idle_pct = (data['idle_time'] / total_seconds) * 100 if total_seconds > 0 else 0
            interaction_pct = (data['interaction_time'] / total_seconds) * 100 if total_seconds > 0 else 0
            
            # Plot bars
            plt.barh(i, active_pct, left=0, color='green', label='Active' if i == 0 else "")
            plt.barh(i, idle_pct, left=active_pct, color='red', label='Idle' if i == 0 else "")
            plt.barh(i, interaction_pct, left=active_pct+idle_pct, color='blue', label='Interaction' if i == 0 else "")
        
        # Customize the plot
        plt.yticks(range(len(timeline_data)), [f"Staff {data['staff_id']}" for data in timeline_data])
        plt.xlabel('Time Percentage (%)')
        plt.title('Staff Activity Timeline')
        if timeline_data:  # Only add legend if there is data
            plt.legend()
        plt.grid(axis='x', alpha=0.5)
        plt.tight_layout()
        
        # Convert plot to numpy array
        plt.savefig('temp_timeline.png', dpi=100, bbox_inches='tight')
        plt.close()
        
        # Read the image and convert to RGB
        img = cv2.imread('temp_timeline.png')
        if img is not None:
            img = cv2.cvtColor(img, cv2.COLOR_BGR2RGB)
            os.remove('temp_timeline.png')
            return img
        else:
            # Return empty image if something went wrong
            empty_img = np.ones((300, 600, 3), dtype=np.uint8) * 255
            cv2.putText(empty_img, "Error generating timeline", (50, 150), 
                       cv2.FONT_HERSHEY_SIMPLEX, 1, (0, 0, 0), 2)
            return empty_img
    
    def generate_pie_chart(self, pie_data):
        """Generate pie chart in the main thread"""
        if not pie_data or sum(pie_data.get('sizes', [])) == 0:
            # Return empty white image if no data
            empty_img = np.ones((300, 300, 3), dtype=np.uint8) * 255
            cv2.putText(empty_img, "No data available", (50, 150),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 0, 0), 2)
            return empty_img

        # Agar sab 0 hain to dummy values daal do
        sizes = pie_data['sizes']
        if sum(sizes) == 0:
            sizes = [1, 1, 1]   # so pie chart ban jaye
            labels = ['Active (0)', 'Idle (0)', 'Interaction (0)']
        else:
            labels = pie_data['labels']

        # Create pie chart
        plt.figure(figsize=(6, 6))
        plt.pie(sizes, labels=labels, colors=pie_data.get('colors', ['#4CAF50', '#F44336', '#2196F3']),
                autopct=lambda p: f'{p:.1f}%' if sum(sizes) > 0 else '0%',
                startangle=90)
        plt.axis('equal')
        plt.title('Overall Activity Distribution')

        # Save & convert to numpy
        plt.savefig('temp_pie.png', dpi=100, bbox_inches='tight')
        plt.close()

        img = cv2.imread('temp_pie.png')
        if img is not None:
            img = cv2.cvtColor(img, cv2.COLOR_BGR2RGB)
            os.remove('temp_pie.png')
            return img
        else:
            empty_img = np.ones((300, 300, 3), dtype=np.uint8) * 255
            cv2.putText(empty_img, "Error generating chart", (50, 150),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 0, 0), 2)
            return empty_img
    
    def generate_peak_hours_chart(self, peak_hours_data):
        """Generate peak hours chart in the main thread"""
        if not peak_hours_data:
            empty_img = np.ones((300, 600, 3), dtype=np.uint8) * 255
            cv2.putText(empty_img, "No peak hours data available", (50, 150),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 0, 0), 2)
            return empty_img

        # Prepare data for plotting
        hours = list(range(24))
        staff_counts = [peak_hours_data[h]['staff_count'] for h in hours]
        customer_counts = [peak_hours_data[h]['customer_count'] for h in hours]

        # Create figure
        plt.figure(figsize=(10, 6))
        bar_width = 0.35
        x_pos = np.arange(len(hours))

        plt.bar(x_pos - bar_width/2, staff_counts, bar_width, label='Staff', color='#3498db')
        plt.bar(x_pos + bar_width/2, customer_counts, bar_width, label='Customers', color='#e74c3c')

        plt.xlabel('Hour of Day')
        plt.ylabel('Count')
        plt.title('Peak Hours - Staff and Customer Counts')
        plt.xticks(x_pos, [f'{h:02d}:00' for h in hours], rotation=45)
        plt.legend()
        plt.grid(axis='y', alpha=0.3)
        plt.tight_layout()

        # Save & convert to numpy
        plt.savefig('temp_peak.png', dpi=100, bbox_inches='tight')
        plt.close()

        img = cv2.imread('temp_peak.png')
        if img is not None:
            img = cv2.cvtColor(img, cv2.COLOR_BGR2RGB)
            os.remove('temp_peak.png')
            return img
        else:
            empty_img = np.ones((300, 600, 3), dtype=np.uint8) * 255
            cv2.putText(empty_img, "Error generating peak hours chart", (50, 150),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 0, 0), 2)
            return empty_img
        
    def update_peak_hours_table(self):
        """Update the peak hours table with hourly data"""
        self.peak_hours_table.setRowCount(24)
        
        for hour in range(24):
            data = self.backend.hourly_activity[hour]
            self.peak_hours_table.setItem(hour, 0, QTableWidgetItem(f"{hour:02d}:00"))
            self.peak_hours_table.setItem(hour, 1, QTableWidgetItem(str(data['staff_count'])))
            self.peak_hours_table.setItem(hour, 2, QTableWidgetItem(str(data['customer_count'])))
            self.peak_hours_table.setItem(hour, 3, QTableWidgetItem(str(data['interaction_count'])))
            self.peak_hours_table.setItem(hour, 4, QTableWidgetItem(str(round(data['active_time'], 1))))
            
    def update_stats(self, stats):
        self.stats_table.setRowCount(8)
        
        metrics = [
            ("Total People", stats.get('total_people', 0)),
            ("Staff Count", stats.get('staff_count', 0)),
            ("Customer Count", stats.get('customer_count', 0)),
            ("Active Staff", stats.get('active_staff', 0)),
            ("Idle Staff", stats.get('idle_staff', 0)),
            ("Interacting Staff", stats.get('interacting_staff', 0)),
            ("Total Interactions", stats.get('total_interactions', 0)),
            ("Frames Processed", stats.get('frame_count', 0))
        ]
        
        for i, (metric, value) in enumerate(metrics):
            self.stats_table.setItem(i, 0, QTableWidgetItem(metric))
            self.stats_table.setItem(i, 1, QTableWidgetItem(str(value)))
            
    def update_key_metrics(self, metrics, object_classifications, object_states):
        """Update the key metrics display"""
        # Use the passed data instead of the backend's
        total_staff = len([id for id, cls in object_classifications.items() if cls == "staff"])
        total_customers = len([id for id, cls in object_classifications.items() if cls == "customer"])
        total_people = len(object_classifications)

        active_count = len([id for id, state in object_states.items() 
                           if state == "active" and object_classifications.get(id) == "staff"])
        idle_count = len([id for id, state in object_states.items() 
                         if state == "idle" and object_classifications.get(id) == "staff"])
        interacting_count = len([id for id, state in object_states.items() 
                                if state == "interaction" and object_classifications.get(id) == "staff"])

        if total_staff > 0:
            active_pct = (active_count / total_staff) * 100
            idle_pct = (idle_count / total_staff) * 100
            interaction_pct = (interacting_count / total_staff) * 100
        else:
            active_pct = idle_pct = interaction_pct = 0.0

        metrics['total_people'] = total_people
        metrics['total_staff'] = total_staff
        metrics['total_customers'] = total_customers
        metrics['avg_active_pct'] = active_pct
        metrics['avg_idle_pct'] = idle_pct
        metrics['avg_interaction_pct'] = interaction_pct
        
        for key, label in self.metric_labels.items():
            value = metrics.get(key, 0)
            if 'pct' in key:
                label.setText(f"{value:.1f}%")
            elif key == 'avg_session_duration':
                label.setText(f"{value:.2f}")
            else:
                label.setText(f"{int(value)}")
            
    def update_performance_table(self, performance_data):
        """Update the performance table with staff data"""
        self.performance_data = performance_data
        self.performance_table.setRowCount(len(performance_data))
        
        for row, data in enumerate(performance_data):
            self.performance_table.setItem(row, 0, QTableWidgetItem(str(data['staff_id'])))
            self.performance_table.setItem(row, 1, QTableWidgetItem(str(data['first_seen'])))
            self.performance_table.setItem(row, 2, QTableWidgetItem(str(data['last_seen'])))
            self.performance_table.setItem(row, 3, QTableWidgetItem(str(data['session_duration'])))
            self.performance_table.setItem(row, 4, QTableWidgetItem(str(data['active_pct'])))
            self.performance_table.setItem(row, 5, QTableWidgetItem(str(data['idle_pct'])))
            self.performance_table.setItem(row, 6, QTableWidgetItem(str(data['interaction_pct'])))
            self.performance_table.setItem(row, 7, QTableWidgetItem(str(data['active_time'])))
            self.performance_table.setItem(row, 8, QTableWidgetItem(str(data['idle_time'])))
            self.performance_table.setItem(row, 9, QTableWidgetItem(str(data['interaction_time'])))
            self.performance_table.setItem(row, 10, QTableWidgetItem(str(data['total_time'])))
            self.performance_table.setItem(row, 11, QTableWidgetItem(str(data['interaction_count'])))
            self.performance_table.setItem(row, 12, QTableWidgetItem(str(data['interaction_duration'])))

    def mouse_press_event(self, event):
        try:
            if (self.backend.program_state == CONFIG_MODE and 
                event.button() == Qt.LeftButton and 
                self.current_frame is not None):
                
                # Get frame dimensions
                frame_h, frame_w, _ = self.current_frame.shape
                label_w, label_h = self.video_label.width(), self.video_label.height()
                
                # Skip if frame or label dimensions are invalid
                if frame_w <= 0 or frame_h <= 0 or label_w <= 0 or label_h <= 0:
                    return
                
                # Calculate scale factor and offsets for keeping aspect ratio
                scale = min(label_w / frame_w, label_h / frame_h)
                if scale <= 0:  # Prevent division by zero
                    return
                    
                x_offset = (label_w - frame_w * scale) / 2
                y_offset = (label_h - frame_h * scale) / 2

                # Map mouse pos to frame coordinates
                x = int((event.pos().x() - x_offset) / scale)
                y = int((event.pos().y() - y_offset) / scale)

                # Clamp to frame boundaries
                x = max(0, min(frame_w - 1, x))
                y = max(0, min(frame_h - 1, y))

                if not self.backend.drawing_roi:
                    self.backend.roi_points = []
                    self.backend.drawing_roi = True

                self.backend.roi_points.append((x, y))
                
        except Exception as e:
            print(f"Error in mouse_press_event: {e}")
            import traceback
            traceback.print_exc()

    def mouse_move_event(self, event):
        try:
            if (self.backend.program_state == CONFIG_MODE and 
                self.backend.drawing_roi and 
                self.current_frame is not None):
                
                # Get frame dimensions
                frame_h, frame_w, _ = self.current_frame.shape
                label_w, label_h = self.video_label.width(), self.video_label.height()
                
                # Skip if frame or label dimensions are invalid
                if frame_w <= 0 or frame_h <= 0 or label_w <= 0 or label_h <= 0:
                    return
                
                scale = min(label_w / frame_w, label_h / frame_h)
                if scale <= 0:  # Prevent division by zero
                    return
                    
                x_offset = (label_w - frame_w * scale) / 2
                y_offset = (label_h - frame_h * scale) / 2

                # Create a copy of the current frame for drawing
                display_frame = self.current_frame.copy()
                
                # Draw all points and lines
                if len(self.backend.roi_points) > 0:
                    # Draw points
                    for point in self.backend.roi_points:
                        cv2.circle(display_frame, point, 5, (0, 0, 255), -1)
                    
                    # Draw lines between points
                    if len(self.backend.roi_points) > 1:
                        for j in range(1, len(self.backend.roi_points)):
                            cv2.line(display_frame, self.backend.roi_points[j-1], 
                                    self.backend.roi_points[j], (0, 255, 0), 2)
                
                # Convert to QImage and display
                h, w, ch = display_frame.shape
                bytes_per_line = ch * w
                qt_image = QImage(display_frame.data, w, h, bytes_per_line, 
                                QImage.Format_RGB888).rgbSwapped()
                self.video_label.setPixmap(QPixmap.fromImage(qt_image).scaled(
                    label_w, label_h, Qt.KeepAspectRatio, Qt.SmoothTransformation))
                
        except Exception as e:
            print(f"Error in mouse_move_event: {e}")
            import traceback
            traceback.print_exc()

    def mouse_release_event(self, event):
        try:
            if (self.backend.program_state == CONFIG_MODE and 
                event.button() == Qt.RightButton):
                
                if self.backend.drawing_roi and len(self.backend.roi_points) > 2:
                    self.backend.drawing_roi = False
                    self.backend.current_roi = self.backend.roi_points.copy()
                    self.backend.roi_points = []
                    self.status_label.setText(
                        f"ROI created with {len(self.backend.current_roi)} points. "
                        f"Click 'Add Staff ROI' or 'Add Customer ROI' to confirm."
                    )
                    
                    # Refresh the display to show the completed ROI
                    if self.current_frame is not None:
                        self.update_video_frame(self.current_frame)
                        
        except Exception as e:
            print(f"Error in mouse_release_event: {e}")
            import traceback
            traceback.print_exc()

# Global bridge server instance
bridge_server = None
bridge_thread = None

def start_bridge_server():
    """Start the Nest-to-RTSP bridge server in background"""
    global bridge_server, bridge_thread
    
    try:
        logger.info("="*60)
        logger.info("Starting Nest-to-RTSP Bridge Server...")
        logger.info("="*60)
        
        # Create bridge server instance
        bridge_server = BridgeServer()
        
        # Start bridge in background thread
        bridge_thread = threading.Thread(
            target=bridge_server.run_forever,
            daemon=True,
            name="NestBridgeServer"
        )
        bridge_thread.start()
        
        logger.info("✅ Bridge server started in background")
        logger.info("⏳ Waiting 30 seconds for cameras to connect...")
        
        # Wait for streams to become available
        time.sleep(30)
        
        # Check if any bridges are running
        if bridge_server and bridge_server.bridges:
            running_count = sum(1 for b in bridge_server.bridges.values() if b.is_running)
            logger.info(f"✅ Bridge server ready! {running_count}/{len(bridge_server.bridges)} cameras streaming")
            
            # Print RTSP URLs
            logger.info("\n📺 Available RTSP Streams:")
            for bridge in bridge_server.bridges.values():
                status = "🟢" if bridge.is_running else "🔴"
                logger.info(f"  {status} {bridge.custom_name}: {bridge.rtsp_url}")
            logger.info("")
            
            return True
        else:
            logger.warning("⚠️ Bridge server started but no cameras connected yet")
            return False
            
    except Exception as e:
        logger.error(f"❌ Error starting bridge server: {e}")
        import traceback
        traceback.print_exc()
        return False

def stop_bridge_server():
    """Stop the bridge server"""
    global bridge_server, bridge_thread
    
    if bridge_server:
        logger.info("Stopping bridge server...")
        bridge_server.stop()
        bridge_server = None
    
    if bridge_thread and bridge_thread.is_alive():
        bridge_thread.join(timeout=5)
        bridge_thread = None

if __name__ == "__main__":
    # Start the Nest-to-RTSP bridge server first
    bridge_started = start_bridge_server()
    
    if not bridge_started:
        logger.warning("⚠️ Bridge server did not start successfully")
        logger.warning("Continuing anyway - you can use WebRTC directly or RTSP if available")
    
    # Start the main GUI application
    app = QApplication(sys.argv)
    window = MainWindow()
    window.show()
    
    # Cleanup bridge on exit
    try:
        exit_code = app.exec_()
    finally:
        stop_bridge_server()
    
    sys.exit(exit_code)