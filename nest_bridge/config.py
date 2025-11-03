import os
from pathlib import Path
from dotenv import load_dotenv

# Load environment variables
load_dotenv()

class Config:
    """Configuration management for Google Nest Bridge"""
    
    # Google OAuth Settings
    GOOGLE_CLIENT_ID = os.getenv('GOOGLE_CLIENT_ID')
    GOOGLE_CLIENT_SECRET = os.getenv('GOOGLE_CLIENT_SECRET')
    GOOGLE_PROJECT_ID = os.getenv('GOOGLE_PROJECT_ID')
    
    # Device Access Settings
    raw_sdm_project_id = os.getenv('SDM_PROJECT_ID')

    # Ensure SDM_PROJECT_ID is always just the UUID (not a full resource path)
    if raw_sdm_project_id:
        if raw_sdm_project_id.startswith("projects/"):
            # Extract the last segment (UUID) if a full resource path was pasted
            SDM_PROJECT_ID = raw_sdm_project_id.split("/")[-1]
        else:
            SDM_PROJECT_ID = raw_sdm_project_id.strip()
    else:
        SDM_PROJECT_ID = None

    # Base URL for Smart Device Management API
    SDM_API_BASE = "https://smartdevicemanagement.googleapis.com/v1"
    
    # OAuth Settings
    REDIRECT_URI = os.getenv('REDIRECT_URI', 'http://localhost:8080')
    TOKEN_FILE = os.getenv('TOKEN_FILE', 'token.json')
    
    # OAuth Scopes
    SCOPES = [
        'https://www.googleapis.com/auth/sdm.service',
        'https://www.googleapis.com/auth/pubsub'
    ]
    
    # RTSP Server Settings
    RTSP_HOST = os.getenv('RTSP_HOST', '0.0.0.0')
    RTSP_PORT = int(os.getenv('RTSP_PORT', 8554))
    
    # Token Refresh Interval (in seconds)
    TOKEN_REFRESH_INTERVAL = 3000  # 50 minutes
    
    # Paths
    BASE_DIR = Path(__file__).parent
    TOKEN_PATH = BASE_DIR / TOKEN_FILE
    
    @classmethod
    def validate(cls):
        """Validate required configuration"""
        required = [
            'GOOGLE_CLIENT_ID',
            'GOOGLE_CLIENT_SECRET', 
            'SDM_PROJECT_ID'
        ]
        
        missing = [key for key in required if not getattr(cls, key)]
        if missing:
            raise ValueError(f"Missing required config: {', '.join(missing)}")
        
        return True
    
    @classmethod
    def get_devices_endpoint(cls):
        """Return the correct devices API endpoint"""
        return f"{cls.SDM_API_BASE}/enterprises/{cls.SDM_PROJECT_ID}/devices"
