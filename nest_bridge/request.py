import requests
import json

# --- YOUR CREDENTIALS ---
CLIENT_ID = "155242893853-ngu461bgfeqavb1ia14n1c29cv5m7rq3.apps.googleusercontent.com"
CLIENT_SECRET = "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"
REDIRECT_URI = "http://localhost:8080"
AUTHORIZATION_CODE = "4/0AVGzR1DQY3mJGRyANaCiUMBqQt9CX30bJbFWBUeTVAcpRLuitTBDd_TD9giMrb4HVskskQ"
# ------------------------

TOKEN_ENDPOINT = "https://oauth2.googleapis.com/token"

payload = {
    "client_id": CLIENT_ID,
    "client_secret": CLIENT_SECRET,
    "code": AUTHORIZATION_CODE,
    "redirect_uri": REDIRECT_URI,
    "grant_type": "authorization_code"
}

print("Attempting to exchange authorization code for refresh token...")

try:
    response = requests.post(TOKEN_ENDPOINT, data=payload)
    response.raise_for_status()  # Raise an exception for bad status codes (4xx or 5xx)

    tokens = response.json()
    
    # === FIX: ADD CLIENT INFO FOR REFRESHING ===
    # The sdm_api script requires the client info to be stored with the tokens 
    # to handle automatic token refreshing later.
    tokens["client_id"] = CLIENT_ID
    tokens["client_secret"] = CLIENT_SECRET
    # ===========================================
    
    # CRITICAL STEP: Save the tokens to your token.json file
    with open("token.json", "w") as f:
        json.dump(tokens, f, indent=4)

    print("\n--- TOKEN EXCHANGE SUCCESSFUL ---")
    print(f"Tokens saved to token.json. (Check for 'refresh_token')")
    
    if "refresh_token" not in tokens:
        print("\nWARNING: 'refresh_token' was NOT returned. This token may not grant long-term access.")
    else:
        print(f"Refresh Token obtained: {tokens['refresh_token'][:10]}...")

except requests.exceptions.HTTPError as e:
    print(f"\n--- ERROR DURING TOKEN EXCHANGE ---")
    print(f"HTTP Error: {e.response.status_code} - {e.response.text}")
    print("Please ensure your Client ID, Secret, and Code are correct and the code hasn't expired.")
except Exception as e:
    print(f"\nAn unexpected error occurred: {e}")
