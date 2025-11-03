import streamlit as st
import hashlib
import json
from pathlib import Path

class Authenticator:
    """Simple authentication for Streamlit"""
    
    def __init__(self, users_file="users.json"):
        self.users_file = Path(users_file)
        self.users = self._load_users()
    
    def _load_users(self):
        """Load users from JSON file"""
        if self.users_file.exists():
            with open(self.users_file, 'r') as f:
                return json.load(f)
        else:
            # Default admin user
            default_users = {
                "admin": {
                    "password": self._hash_password("admin123"),
                    "name": "Administrator",
                    "role": "admin"
                }
            }
            self._save_users(default_users)
            return default_users
    
    def _save_users(self, users):
        """Save users to JSON file"""
        with open(self.users_file, 'w') as f:
            json.dump(users, f, indent=2)
    
    @staticmethod
    def _hash_password(password):
        """Hash password using SHA256"""
        return hashlib.sha256(password.encode()).hexdigest()
    
    def login(self, username, password):
        """Verify login credentials"""
        if username in self.users:
            hashed_password = self._hash_password(password)
            if self.users[username]['password'] == hashed_password:
                return True, self.users[username]
        return False, None
    
    def add_user(self, username, password, name, role="user"):
        """Add a new user"""
        if username not in self.users:
            self.users[username] = {
                "password": self._hash_password(password),
                "name": name,
                "role": role
            }
            self._save_users(self.users)
            return True
        return False
    
    def change_password(self, username, old_password, new_password):
        """Change user password"""
        if username in self.users:
            if self.users[username]['password'] == self._hash_password(old_password):
                self.users[username]['password'] = self._hash_password(new_password)
                self._save_users(self.users)
                return True
        return False


def check_authentication():
    """Check if user is authenticated, show login if not"""
    
    # Initialize session state
    if 'authenticated' not in st.session_state:
        st.session_state.authenticated = False
    if 'user' not in st.session_state:
        st.session_state.user = None
    
    # If already authenticated, return True
    if st.session_state.authenticated:
        return True
    
    # Show login page
    st.title("🔐 AI Staff Monitoring System")
    st.markdown("### Please log in to continue")
    
    auth = Authenticator()
    
    with st.form("login_form"):
        username = st.text_input("Username")
        password = st.text_input("Password", type="password")
        submit = st.form_submit_button("Login")
        
        if submit:
            success, user_data = auth.login(username, password)
            if success:
                st.session_state.authenticated = True
                st.session_state.user = {
                    'username': username,
                    'name': user_data['name'],
                    'role': user_data['role']
                }
                st.success(f"Welcome, {user_data['name']}!")
                st.rerun()
            else:
                st.error("Invalid username or password")
    
    st.markdown("---")
    st.caption("Default credentials: admin / admin123")
    st.caption("⚠️ Please change password after first login")
    
    return False


def logout():
    """Logout current user"""
    st.session_state.authenticated = False
    st.session_state.user = None
    st.rerun()


def get_current_user():
    """Get current logged-in user"""
    return st.session_state.get('user', None)