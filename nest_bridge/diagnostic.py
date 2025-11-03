import requests
import json
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
import os

# Load your existing token
TOKEN_FILE = 'token.json'
SDM_PROJECT_ID = '7a62353f-6684-49d6-905e-8ba9c6af861b'

def load_credentials():
    if os.path.exists(TOKEN_FILE):
        creds = Credentials.from_authorized_user_file(TOKEN_FILE)
        if creds.expired and creds.refresh_token:
            print("Refreshing expired token...")
            creds.refresh(Request())
            with open(TOKEN_FILE, 'w') as token:
                token.write(creds.to_json())
        return creds
    else:
        print("No token.json found!")
        return None

def diagnostic_check():
    creds = load_credentials()
    if not creds:
        return
    
    print("=" * 60)
    print("NEST API DIAGNOSTIC REPORT")
    print("=" * 60)
    
    # Check token validity
    print(f"\n1. TOKEN INFO:")
    print(f"   Token exists: ✓")
    print(f"   Token valid: {'✓' if creds.valid else '✗'}")
    print(f"   Has refresh token: {'✓' if creds.refresh_token else '✗'}")
    
    # Check API access
    print(f"\n2. API ACCESS TEST:")
    url = f"https://smartdevicemanagement.googleapis.com/v1/enterprises/{SDM_PROJECT_ID}/devices"
    headers = {
        'Authorization': f'Bearer {creds.token}',
        'Content-Type': 'application/json'
    }
    
    print(f"   Calling: {url}")
    response = requests.get(url, headers=headers)
    
    print(f"   Status Code: {response.status_code}")
    
    if response.status_code == 200:
        data = response.json()
        print(f"   Response: {json.dumps(data, indent=2)}")
        
        if 'devices' in data and len(data['devices']) > 0:
            print(f"\n   ✓ Found {len(data['devices'])} device(s)!")
            for idx, device in enumerate(data['devices'], 1):
                print(f"\n   Device {idx}:")
                print(f"      Name: {device.get('name', 'N/A')}")
                print(f"      Type: {device.get('type', 'N/A')}")
        else:
            print(f"\n   ✗ No devices found in response")
            print(f"\n   POSSIBLE CAUSES:")
            print(f"   • Devices not linked to Device Access project")
            print(f"   • Wrong Google account authenticated")
            print(f"   • Need to wait 24-48 hours after project creation")
            print(f"   • Need to re-link devices in Google Home app")
    else:
        print(f"   ✗ API Error!")
        print(f"   Response: {response.text}")
        
        if response.status_code == 403:
            print(f"\n   PERMISSION ISSUE:")
            print(f"   • Check OAuth consent screen settings")
            print(f"   • Verify API is enabled in Google Cloud Console")
        elif response.status_code == 404:
            print(f"\n   PROJECT NOT FOUND:")
            print(f"   • Verify SDM_PROJECT_ID is correct")
    
    # Check Google Cloud Project
    print(f"\n3. PROJECT INFO:")
    print(f"   SDM Project ID: {SDM_PROJECT_ID}")
    print(f"   Token file location: {os.path.abspath(TOKEN_FILE)}")
    
    print("\n" + "=" * 60)
    print("NEXT STEPS:")
    print("=" * 60)
    print("""
1. If no devices found, try these in order:
   
   a) Delete token.json and re-authenticate:
      - Delete the token.json file
      - Run your script again
      - Make sure you login with the EXACT account that owns the cameras
   
   b) Check Device Access project age:
      - If created in last 24 hours, wait and try again tomorrow
   
   c) Re-link devices (nuclear option):
      - In Google Home app: Remove all cameras
      - Wait 5 minutes
      - Add cameras back
      - Wait 1 hour, then try API again
   
   d) Verify in Device Access Console:
      - Go to: console.nest.google.com/device-access
      - Click your project
      - Under "Users", make sure your email is listed

2. Check Google Cloud Console:
   - console.cloud.google.com
   - Search "Smart Device Management API"
   - Make sure it's ENABLED
    """)

if __name__ == "__main__":
    diagnostic_check()