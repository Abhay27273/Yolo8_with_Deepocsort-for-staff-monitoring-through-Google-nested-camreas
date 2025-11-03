"""
Cloud Run entry point for Staff Monitoring System
Provides HTTP server for Cloud Run deployment
"""

import os
import sys
import logging
from flask import Flask, jsonify, render_template, request
from flask_cors import CORS
import threading
import signal

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

# Create Flask app
app = Flask(__name__)
CORS(app)

# Global monitoring system instance
monitoring_system = None
system_lock = threading.Lock()

@app.route('/health', methods=['GET'])
def health_check():
    """Health check endpoint for Cloud Run"""
    try:
        status = {
            'status': 'healthy',
            'service': 'staff-monitoring',
            'version': '1.0.0'
        }
        
        with system_lock:
            if monitoring_system:
                status['monitoring'] = 'active'
                status['cameras'] = monitoring_system.get_camera_count()
            else:
                status['monitoring'] = 'initializing'
                
        return jsonify(status), 200
    except Exception as e:
        logger.error(f"Health check failed: {e}")
        return jsonify({'status': 'unhealthy', 'error': str(e)}), 503

@app.route('/', methods=['GET'])
def index():
    """Main dashboard"""
    return jsonify({
        'service': 'Staff Monitoring System',
        'version': '1.0.0',
        'endpoints': {
            'health': '/health',
            'api': '/api',
            'metrics': '/api/metrics',
            'cameras': '/api/cameras'
        }
    })

@app.route('/api/metrics', methods=['GET'])
def get_metrics():
    """Get current monitoring metrics"""
    try:
        with system_lock:
            if not monitoring_system:
                return jsonify({'error': 'System not initialized'}), 503
                
            metrics = monitoring_system.get_current_metrics()
            return jsonify(metrics), 200
    except Exception as e:
        logger.error(f"Error getting metrics: {e}")
        return jsonify({'error': str(e)}), 500

@app.route('/api/cameras', methods=['GET'])
def get_cameras():
    """Get list of available cameras"""
    try:
        with system_lock:
            if not monitoring_system:
                return jsonify({'error': 'System not initialized'}), 503
                
            cameras = monitoring_system.get_available_cameras()
            return jsonify({'cameras': cameras}), 200
    except Exception as e:
        logger.error(f"Error getting cameras: {e}")
        return jsonify({'error': str(e)}), 500

@app.route('/api/start', methods=['POST'])
def start_monitoring():
    """Start monitoring on specified camera"""
    try:
        data = request.get_json()
        camera_id = data.get('camera_id')
        
        if not camera_id:
            return jsonify({'error': 'camera_id required'}), 400
            
        with system_lock:
            if not monitoring_system:
                return jsonify({'error': 'System not initialized'}), 503
                
            result = monitoring_system.start_monitoring(camera_id)
            return jsonify(result), 200
    except Exception as e:
        logger.error(f"Error starting monitoring: {e}")
        return jsonify({'error': str(e)}), 500

@app.route('/api/stop', methods=['POST'])
def stop_monitoring():
    """Stop monitoring"""
    try:
        with system_lock:
            if not monitoring_system:
                return jsonify({'error': 'System not initialized'}), 503
                
            result = monitoring_system.stop_monitoring()
            return jsonify(result), 200
    except Exception as e:
        logger.error(f"Error stopping monitoring: {e}")
        return jsonify({'error': str(e)}), 500

def shutdown_handler(signum, frame):
    """Handle graceful shutdown"""
    logger.info("Received shutdown signal, cleaning up...")
    with system_lock:
        if monitoring_system:
            monitoring_system.cleanup()
    sys.exit(0)

def init_monitoring_system():
    """Initialize the monitoring system"""
    global monitoring_system
    
    try:
        # Import here to avoid GUI dependencies
        from main_test import MonitoringSystem
        
        with system_lock:
            monitoring_system = MonitoringSystem(headless=True)
            logger.info("Monitoring system initialized successfully")
    except Exception as e:
        logger.error(f"Failed to initialize monitoring system: {e}")
        # Don't fail startup - system can still serve status endpoints

if __name__ == '__main__':
    # Register shutdown handlers
    signal.signal(signal.SIGTERM, shutdown_handler)
    signal.signal(signal.SIGINT, shutdown_handler)
    
    # Initialize monitoring system in background
    init_thread = threading.Thread(target=init_monitoring_system, daemon=True)
    init_thread.start()
    
    # Get port from environment (Cloud Run requirement)
    port = int(os.environ.get('PORT', 8080))
    host = os.environ.get('HOST', '0.0.0.0')
    
    logger.info(f"Starting Staff Monitoring System on {host}:{port}")
    
    # Run Flask app
    app.run(
        host=host,
        port=port,
        debug=False,
        threaded=True
    )
