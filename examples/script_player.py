"""
Script player example for The Handy Controller
"""

import os
import sys
sys.path.insert(0, '.')

from thehandy import HandyController
from thehandy.exceptions import HandyException
import time


def main():
    """Script player example"""
    try:
        controller = HandyController()

        print("\n=== The Handy Controller - Script Player Example ===")
        print()

        # Connect to device
        print("[1] Connecting to device...")
        controller.connect()
        print("✓ Connected successfully!\n")

        # Load a script. API v2 has no script library: the script must be
        # a funscript or CSV file at a public URL that the device downloads.
        script_url = os.getenv("HANDY_SCRIPT_URL", "")
        if not script_url:
            print("Set HANDY_SCRIPT_URL to the public URL of a .funscript file.")
            controller.disconnect()
            sys.exit(1)

        print(f"[2] Loading script from {script_url}...")
        try:
            controller.setup_script(script_url)
            print("✓ Script loaded!\n")

            print("[3] Syncing server time...")
            offset = controller.sync_server_time()
            print(f"✓ Server clock offset: {offset} ms\n")

            print("[4] Playing script for 5 seconds...")
            controller.play_script()
            time.sleep(5)

            print("\n[5] Pausing script...")
            controller.pause_script()
            print(f"✓ Script paused at {controller.get_script_position()} ms\n")
            time.sleep(2)

            print("[6] Resuming script...")
            controller.resume_script()
            print("✓ Script resumed!\n")
            time.sleep(3)

            print("\n[7] Stopping script...")
            controller.stop_script()
            print("✓ Script stopped!\n")

        except HandyException as e:
            print(f"Script playback error: {e}")
            print()

        # Disconnect
        print("[8] Disconnecting...")
        controller.disconnect()
        print("✓ Disconnected successfully!\n")

        print("=== Example completed ===")

    except HandyException as e:
        print(f"❌ Error: {e}")
        sys.exit(1)
    except Exception as e:
        print(f"❌ Unexpected error: {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()
