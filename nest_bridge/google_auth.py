
import os
import google.oauth2.credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from nest_bridge.config import Config

def authenticate():
    """
    Performs OAuth 2.0 for an installed application.
    
    This function will open a browser window for the user to authenticate
    and grant permissions. The resulting credentials will be saved to a file.
    """
    
    # Ensure the config is valid before proceeding
    try:
        Config.validate()
    except ValueError as e:
        print(f"Configuration error: {e}")
        print("Please ensure you have a .env file with GOOGLE_CLIENT_ID, GOOGLE_CLIENT_SECRET, and SDM_PROJECT_ID set.")
        return None

    # Create a flow for the installed application
    flow = InstalledAppFlow.from_client_config(
        {
            "installed": {
                "client_id": Config.GOOGLE_CLIENT_ID,
                "client_secret": Config.GOOGLE_CLIENT_SECRET,
                "project_id": Config.GOOGLE_PROJECT_ID,
                "auth_uri": "https://accounts.google.com/o/oauth2/auth",
                "token_uri": "https://oauth2.googleapis.com/token",
                "auth_provider_x509_cert_url": "https://www.googleapis.com/oauth2/v1/certs",
            }
        },
        scopes=Config.SCOPES
    )

    # Run the local server to handle the redirect
    # The user will be directed to a URL on localhost.
    # The run_local_server method will automatically open the browser.
    print("Starting authentication flow. Your browser should open shortly.")
    print("Please follow the instructions to authorize access.")
    
    try:
        creds = flow.run_local_server(
            port=8080,
            authorization_prompt_message="Please visit this URL to authorize this application: {url}",
            success_message="The authentication flow has completed. You may close this window.",
            open_browser=True
        )
    except Exception as e:
        print(f"An error occurred during the authentication flow: {e}")
        return None

    # Save the credentials for the next run
    with open(Config.TOKEN_PATH, 'w') as token_file:
        token_file.write(creds.to_json())
    
    print(f"Credentials saved to {Config.TOKEN_PATH}")
    return creds

def get_credentials():
    """
    Gets credentials from the token file if it exists, otherwise
    runs the authentication flow.
    """
    if os.path.exists(Config.TOKEN_PATH):
        print("Found existing credentials.")
        creds = google.oauth2.credentials.Credentials.from_authorized_user_file(Config.TOKEN_PATH, Config.SCOPES)
        
        # Check if the credentials are still valid and refresh if necessary
        if creds and creds.expired and creds.refresh_token:
            print("Credentials have expired. Refreshing...")
            try:
                creds.refresh(google.auth.transport.requests.Request())
                # Save the refreshed credentials
                with open(Config.TOKEN_PATH, 'w') as token_file:
                    token_file.write(creds.to_json())
                print("Credentials refreshed and saved.")
            except Exception as e:
                print(f"Error refreshing credentials: {e}")
                print("Please try re-authenticating.")
                return authenticate()
        return creds
    else:
        print("No existing credentials found.")
        return authenticate()

if __name__ == '__main__':
    print("Running Google Authentication...")
    credentials = get_credentials()
    if credentials:
        print("Authentication successful!")
    else:
        print("Authentication failed. Please check your configuration and try again.")
