import google.auth.transport.requests
from google.oauth2.credentials import Credentials
import requests
from config import Config
from google_auth import get_credentials
import json
import os

TOKEN_FILE = 'token.json'
SDM_PROJECT_ID = '7a62353f-6684-49d6-905e-8ba9c6af861b'

def list_structures(creds: Credentials):
    """Lists all structures available to the Device Access project."""
    if not creds or not creds.valid:
        print("Invalid or missing credentials.")
        return

    headers = {
        'Authorization': f'Bearer {creds.token}',
        'Content-Type': 'application/json'
    }
    
    # The endpoint for listing structures
    structures_endpoint = f"{Config.SDM_API_BASE}/enterprises/{Config.SDM_PROJECT_ID}/structures"
    
    print(f"Fetching structures from: {structures_endpoint}")

    try:
        response = requests.get(structures_endpoint, headers=headers)
        response.raise_for_status()  # Raise an exception for bad status codes
        
        structures = response.json().get('structures', [])
        
        if not structures:
            print("\nNo structures found for this project.")
            print("This is the most common reason for not seeing devices.")
            print("Please check the following:")
            print("1. In the Google Home app, go to 'Settings' > 'Works with Google'.")
            print("2. Find your project name (you may have named it something like 'My App').")
            print("3. Make sure it is linked and has access to your home.")
            print("4. If it's not there, you may need to re-run the authentication and follow the linking steps carefully.")

        else:
            print("\nSuccessfully found structures:")
            for structure in structures:
                print(f"  - Name: {structure.get('name')}")
                print(f"    Traits: {structure.get('traits', {}).keys()}")

        return structures

    except requests.exceptions.HTTPError as http_err:
        print(f"\nHTTP error while fetching structures: {http_err}")
        print(f"Response: {http_err.response.text}")
    except Exception as err:
        print(f"\nAn error occurred: {err}")

def check_everything():
    if not os.path.exists(TOKEN_FILE):
        print("❌ No token.json found!")
        return
    
    creds = Credentials.from_authorized_user_file(TOKEN_FILE)
    
    print("=" * 70)
    print("COMPREHENSIVE NEST API PERMISSIONS CHECK")
    print("=" * 70)
    
    headers = {
        'Authorization': f'Bearer {creds.token}',
        'Content-Type': 'application/json'
    }
    
    # 1. Check token scopes
    print("\n1. TOKEN SCOPES:")
    print(f"   Scopes in token: {creds.scopes}")
    required_scopes = [
        'https://www.googleapis.com/auth/sdm.service',
        'https://www.googleapis.com/auth/pubsub'
    ]
    for scope in required_scopes:
        has_scope = scope in (creds.scopes or [])
        print(f"   {'✓' if has_scope else '✗'} {scope}")
    
    # 2. Check structures (homes)
    print("\n2. STRUCTURES (HOMES):")
    structures_url = f"https://smartdevicemanagement.googleapis.com/v1/enterprises/{SDM_PROJECT_ID}/structures"
    print(f"   Calling: {structures_url}")
    
    resp = requests.get(structures_url, headers=headers)
    print(f"   Status: {resp.status_code}")
    
    if resp.status_code == 200:
        structures_data = resp.json()
        print(f"   Response: {json.dumps(structures_data, indent=2)}")
        
        if 'structures' in structures_data and len(structures_data['structures']) > 0:
            print(f"\n   ✓ Found {len(structures_data['structures'])} structure(s)")
            for struct in structures_data['structures']:
                print(f"      - {struct.get('name', 'Unnamed')}")
                print(f"        Traits: {list(struct.get('traits', {}).keys())}")
        else:
            print("\n   ✗ NO STRUCTURES FOUND!")
            print("\n   🔴 THIS IS THE PROBLEM!")
            print("\n   What this means:")
            print("   - Your OAuth token is valid")
            print("   - But your Google Home/Structure is NOT linked to the Device Access project")
            print("\n   How to fix:")
            print("   - The Google Home that contains your cameras must be explicitly")
            print("     shared with or managed by the Device Access project")
            print("   - Check if you need to use a 'Home' or 'Family' account")
            print("   - Verify the authenticated account is the HOME OWNER (not just a member)")
    else:
        print(f"   ✗ Error: {resp.text}")
    
    # 3. Check devices again
    print("\n3. DEVICES:")
    devices_url = f"https://smartdevicemanagement.googleapis.com/v1/enterprises/{SDM_PROJECT_ID}/devices"
    print(f"   Calling: {devices_url}")
    
    resp = requests.get(devices_url, headers=headers)
    print(f"   Status: {resp.status_code}")
    
    if resp.status_code == 200:
        devices_data = resp.json()
        print(f"   Response: {json.dumps(devices_data, indent=2)}")
        
        if 'devices' in devices_data and len(devices_data['devices']) > 0:
            print(f"\n   ✓ Found {len(devices_data['devices'])} device(s)")
        else:
            print("\n   ✗ No devices found")
    
    # 4. Token info
    print("\n4. TOKEN DETAILS:")
    print(f"   Token file: {os.path.abspath(TOKEN_FILE)}")
    print(f"   Valid: {creds.valid}")
    print(f"   Expired: {creds.expired}")
    print(f"   Has refresh token: {creds.refresh_token is not None}")
    
    print("\n" + "=" * 70)
    print("DIAGNOSIS:")
    print("=" * 70)
    print("""
If STRUCTURES is empty but TOKEN is valid:
→ The authenticated Google account doesn't own/manage the Home with cameras
→ OR the Device Access project isn't linked to any Home

Solutions:
1. Check Google Home app:
   - Which email owns the Home with the 5 cameras?
   - Is it the SAME email you used for OAuth?
   - Are you the HOME OWNER or just a member?

2. Device Access Console:
   - Go to: console.nest.google.com/device-access/project-list
   - Click your project
   - Look for any "Link Home" or "Authorize Home" option
   
3. Re-authenticate with the correct account:
   - Delete token.json
   - Run sdm_api.py --list-devices again
   - Use the EXACT account that OWNS the Google Home

4. Verify OAuth Client Setup:
   - Go to: console.cloud.google.com/apis/credentials
   - Click your OAuth client
   - Authorized redirect URIs must include: http://localhost:8080
   - Test users must include your email

If none of this works, there may be a fundamental issue with how
the Device Access project was created or the account permissions.
    """)

if __name__ == "__main__":
    print("Checking for Nest Structures...")
    credentials = get_credentials()
    if credentials:
        list_structures(credentials)
    else:
        print("Authentication failed. Cannot check for structures.")
    check_everything()