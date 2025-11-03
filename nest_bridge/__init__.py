"""
Nest Bridge package for integrating Google Nest cameras with the Staff Monitoring System.
This package handles authentication, camera discovery, and RTSP streaming.
"""

from .config import Config
from .sdm_api import SmartDeviceManagementAPI
from .google_auth import get_credentials
import asyncio

__version__ = '1.0.0'
