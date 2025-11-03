"""
Bridge Service Module
Simple wrapper to expose BridgeServer for compatibility
"""

from nest_bridge.bridge_server import BridgeServer, CameraBridge, main

__all__ = ['BridgeServer', 'CameraBridge', 'main']

# Allow running as module
if __name__ == '__main__':
    main()
