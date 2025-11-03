"""
Test Suite for Nest Bridge
Tests all components before connecting to real cameras
"""

import asyncio
import subprocess
import sys
from pathlib import Path

class Colors:
    """Terminal colors for output"""
    GREEN = '\033[92m'
    RED = '\033[91m'
    YELLOW = '\033[93m'
    BLUE = '\033[94m'
    END = '\033[0m'
    BOLD = '\033[1m'

def print_header(text):
    print(f"\n{Colors.BOLD}{Colors.BLUE}{'='*70}")
    print(f"{text}")
    print(f"{'='*70}{Colors.END}\n")

def print_success(text):
    print(f"{Colors.GREEN}✅ {text}{Colors.END}")

def print_error(text):
    print(f"{Colors.RED}❌ {text}{Colors.END}")

def print_warning(text):
    print(f"{Colors.YELLOW}⚠️  {text}{Colors.END}")

def print_info(text):
    print(f"{Colors.BLUE}ℹ️  {text}{Colors.END}")

class BridgeTestSuite:
    """Complete test suite for the bridge"""
    
    def __init__(self):
        self.tests_passed = 0
        self.tests_failed = 0
        self.warnings = 0
    
    def test_python_version(self):
        """Test Python version"""
        print_info("Checking Python version...")
        version = sys.version_info
        
        if version.major == 3 and version.minor >= 9:
            print_success(f"Python {version.major}.{version.minor}.{version.micro}")
            self.tests_passed += 1
            return True
        else:
            print_error(f"Python 3.9+ required, found {version.major}.{version.minor}")
            self.tests_failed += 1
            return False
    
    def test_ffmpeg(self):
        """Test FFmpeg installation"""
        print_info("Checking FFmpeg...")
        
        try:
            result = subprocess.run(
                ['ffmpeg', '-version'],
                capture_output=True,
                text=True
            )
            
            if result.returncode == 0:
                version_line = result.stdout.split('\n')[0]
                print_success(f"FFmpeg installed: {version_line}")
                self.tests_passed += 1
                return True
            else:
                print_error("FFmpeg found but error occurred")
                self.tests_failed += 1
                return False
                
        except FileNotFoundError:
            print_error("FFmpeg not found")
            print_info("Install with: sudo apt install ffmpeg (Ubuntu) or brew install ffmpeg (macOS)")
            self.tests_failed += 1
            return False
    
    def test_docker(self):
        """Test Docker installation (optional)"""
        print_info("Checking Docker (optional)...")
        
        try:
            result = subprocess.run(
                ['docker', '--version'],
                capture_output=True,
                text=True
            )
            
            if result.returncode == 0:
                print_success(f"Docker installed: {result.stdout.strip()}")
                self.tests_passed += 1
                return True
            else:
                print_warning("Docker not found (optional)")
                self.warnings += 1
                return False
                
        except FileNotFoundError:
            print_warning("Docker not found (you can use MediaMTX binary instead)")
            self.warnings += 1
            return False
    
    def test_python_packages(self):
        """Test Python package installation"""
        print_info("Checking Python packages...")
        
        required_packages = [
            'google.auth',
            'google_auth_oauthlib',
            'requests',
            'aiortc',
            'av',
            'dotenv',
            'cv2'
        ]
        
        missing = []
        for package in required_packages:
            try:
                __import__(package.replace('-', '_'))
            except ImportError:
                missing.append(package)
        
        if not missing:
            print_success("All required packages installed")
            self.tests_passed += 1
            return True
        else:
            print_error(f"Missing packages: {', '.join(missing)}")
            print_info("Install with: pip install -r requirements.txt")
            self.tests_failed += 1
            return False
    
    def test_env_file(self):
        """Test .env file existence"""
        print_info("Checking .env configuration...")
        
        env_file = Path('.env')
        env_example = Path('.env.example')
        
        if env_file.exists():
            print_success(".env file found")
            
            # Check if it has required values
            with open(env_file, 'r') as f:
                content = f.read()
                
            required_vars = [
                'GOOGLE_CLIENT_ID',
                'GOOGLE_CLIENT_SECRET',
                'SDM_PROJECT_ID'
            ]
            
            missing_vars = []
            for var in required_vars:
                if var not in content or f"{var}=your_" in content:
                    missing_vars.append(var)
            
            if not missing_vars:
                print_success("All required variables configured")
                self.tests_passed += 1
                return True
            else:
                print_warning(f"Variables need configuration: {', '.join(missing_vars)}")
                print_info("Edit .env file with your Google credentials")
                self.warnings += 1
                return False
        else:
            print_error(".env file not found")
            if env_example.exists():
                print_info("Create it with: cp .env.example .env")
            self.tests_failed += 1
            return False
    
    def test_file_structure(self):
        """Test if all required files exist"""
        print_info("Checking file structure...")
        
        required_files = [
            'config.py',
            'google_auth.py',
            'sdm_api.py',
            'webrtc_client.py',
            'stream_manager.py',
            'rtsp_transcoder.py',
            'bridge.py',
            'requirements.txt'
        ]
        
        missing = []
        for file in required_files:
            if not Path(file).exists():
                missing.append(file)
        
        if not missing:
            print_success("All required files present")
            self.tests_passed += 1
            return True
        else:
            print_error(f"Missing files: {', '.join(missing)}")
            self.tests_failed += 1
            return False
    
    def test_port_availability(self):
        """Test if RTSP port is available"""
        print_info("Checking port 8554 availability...")
        
        try:
            import socket
            sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            result = sock.connect_ex(('localhost', 8554))
            sock.close()
            
            if result != 0:
                print_success("Port 8554 is available")
                self.tests_passed += 1
                return True
            else:
                print_warning("Port 8554 is already in use (MediaMTX may be running)")
                self.warnings += 1
                return False
        except Exception as e:
            print_error(f"Error checking port: {e}")
            self.tests_failed += 1
            return False
    
    async def test_webrtc_sdp_generation(self):
        """Test WebRTC SDP offer generation"""
        print_info("Testing WebRTC SDP generation...")
        
        try:
            
            from webrtc_client import NestWebRTCClient
            
            # Define camera_name and camera_id for testing
            camera_name = "TestCamera"  # or get from your test device
            camera_id = "TestID"        # or get from your test device
            
            client = NestWebRTCClient(camera_name, camera_id)
            sdp = await client.create_offer()
            
            if sdp and len(sdp) > 100:
                print_success(f"SDP offer generated ({len(sdp)} characters)")
                self.tests_passed += 1
                return True
            else:
                print_error("SDP generation failed")
                self.tests_failed += 1
                return False
                
        except Exception as e:
            print_error(f"Error generating SDP: {e}")
            self.tests_failed += 1
            return False
    
    async def test_config_import(self):
        """Test config module"""
        print_info("Testing configuration module...")
        
        try:
            from config import Config
            
            # Test basic attributes
            assert hasattr(Config, 'SDM_PROJECT_ID')
            assert hasattr(Config, 'RTSP_PORT')
            
            print_success("Configuration module loaded")
            self.tests_passed += 1
            return True
            
        except Exception as e:
            print_error(f"Config error: {e}")
            self.tests_failed += 1
            return False
    
    async def test_auth_module(self):
        """Test authentication module (without actually authenticating)"""
        print_info("Testing authentication module...")
        
        try:
            from google_auth import get_credentials

            creds = get_credentials()
            # Check for expected attributes of Credentials object
            assert hasattr(creds, "token")
            assert hasattr(creds, "refresh_token")
            assert hasattr(creds, "expired")

            print_success("Authentication module loaded")
            self.tests_passed += 1
            return True

        except Exception as e:
            print_error(f"Auth module error: {e}")
            self.tests_failed += 1
            return False
    
    async def test_sdm_api_module(self):
        """Test SDM API module"""
        print_info("Testing SDM API module...")
        
        try:
            from sdm_api import SmartDeviceManagementAPI
            from google_auth import get_credentials
            
            # Test class structure
            auth_manager = get_credentials()
            api = SmartDeviceManagementAPI()
            
            assert hasattr(api, 'list_devices')
            assert hasattr(api, 'generate_webrtc_stream')
            
            print_success("SDM API module loaded")
            self.tests_passed += 1
            return True
            
        except Exception as e:
            print_error(f"SDM API error: {e}")
            self.tests_failed += 1
            return False
    
    def print_summary(self):
        """Print test summary"""
        print_header("TEST SUMMARY")
        
        total_tests = self.tests_passed + self.tests_failed
        
        print(f"Total Tests: {total_tests}")
        print_success(f"Passed: {self.tests_passed}")
        
        if self.tests_failed > 0:
            print_error(f"Failed: {self.tests_failed}")
        
        if self.warnings > 0:
            print_warning(f"Warnings: {self.warnings}")
        
        print("\n" + "="*70 + "\n")
        
        if self.tests_failed == 0:
            print_success("🎉 All critical tests passed!")
            print_info("\nNext steps:")
            print("  1. Configure .env with your Google credentials")
            print("  2. Run: python google_auth.py")
            print("  3. Run: python sdm_api.py")
            print("  4. Run: python bridge.py")
            return True
        else:
            print_error("❌ Some tests failed. Please fix the issues above.")
            return False
    
    async def run_all_tests(self):
        """Run all tests"""
        print_header("NEST BRIDGE TEST SUITE")
        
        # System tests
        print_header("1. SYSTEM REQUIREMENTS")
        self.test_python_version()
        self.test_ffmpeg()
        self.test_docker()
        
        # Python environment
        print_header("2. PYTHON ENVIRONMENT")
        self.test_python_packages()
        
        # File structure
        print_header("3. PROJECT FILES")
        self.test_file_structure()
        self.test_env_file()
        
        # Network
        print_header("4. NETWORK")
        self.test_port_availability()
        
        # Module tests
        print_header("5. MODULE TESTS")
        await self.test_config_import()
        await self.test_auth_module()
        await self.test_sdm_api_module()
        await self.test_webrtc_sdp_generation()
        
        # Summary
        return self.print_summary()


async def main():
    """Main test runner"""
    suite = BridgeTestSuite()
    success = await suite.run_all_tests()
    
    sys.exit(0 if success else 1)


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("\n\n⏹️  Tests interrupted by user")
        sys.exit(1)
    except Exception as e:
        print(f"\n\n❌ Fatal error: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)