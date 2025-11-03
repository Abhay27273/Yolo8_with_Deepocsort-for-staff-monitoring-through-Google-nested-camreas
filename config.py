import os
from pathlib import Path
from dotenv import load_dotenv

# Load environment variables from .env file
env_path = Path(__file__).parent.parent / '.env'
load_dotenv(dotenv_path=env_path)

class Config:
    """Configuration for Google Nest Camera integration"""
    
    # Google OAuth 2.0 credentials
    CLIENT_ID = os.getenv('GOOGLE_CLIENT_ID', '')
    CLIENT_SECRET = os.getenv('GOOGLE_CLIENT_SECRET', '')
    REDIRECT_URI = os.getenv('REDIRECT_URI', 'http://localhost:8080')
    
    # Google Smart Device Management API settings
    PROJECT_ID = os.getenv('SDM_PROJECT_ID', '')
    SUBSCRIPTION_ID = os.getenv('SDM_SUBSCRIPTION_ID', '')
    
    # OAuth 2.0 scopes needed for camera access
    SCOPES = [
        'https://www.googleapis.com/auth/sdm.service',
        'https://www.googleapis.com/auth/pubsub'
    ]
    
    # Path to save OAuth token
    TOKEN_PATH = os.getenv('TOKEN_PATH', 'token.json')
    
    # WebRTC settings
    ICE_SERVERS = [
        {"urls": ["stun:stun.l.google.com:19302"]}
    ]

    @classmethod
    def validate(cls):
        """Validate required configuration values are set"""
        required = {
            'CLIENT_ID': cls.CLIENT_ID,
            'CLIENT_SECRET': cls.CLIENT_SECRET,
            'PROJECT_ID': cls.PROJECT_ID
        }
        
        missing = [k for k, v in required.items() if not v]
        if missing:
            raise ValueError(
                f"Missing required configuration values: {', '.join(missing)}. "
                "Please ensure these are set in your .env file"
            )