import subprocess
import sys
import textwrap
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

CHILD = textwrap.dedent("""
    import sys
    import threading
    import time
    sys.path.insert(0, "rpi_sim_client")
    from rpi_sim_client.bridge import Bridge, ConsoleInput

    bridge = Bridge(lambda size: (time.sleep(10), b"")[1], lambda data: None, console=ConsoleInput())

    def stop():
        time.sleep(0.2)
        bridge._receive({"type": "stop"})

    threading.Thread(target=stop, daemon=True).start()
    started = time.monotonic()
    try:
        time.sleep(10)
        print("NOT_INTERRUPTED", flush=True)
    except KeyboardInterrupt:
        print(f"CAUGHT {time.monotonic() - started:.2f}", flush=True)
""")


class StopSignalTests(unittest.TestCase):
    def test_stop_interrupts_main_thread_sleep(self):
        try:
            result = subprocess.run(
                [sys.executable, "-c", CHILD], cwd=ROOT, capture_output=True,
                text=True, timeout=2,
            )
        except subprocess.TimeoutExpired:
            self.fail("Stop did not interrupt time.sleep(); the main thread stayed blocked")
        self.assertEqual(result.returncode, 0, result.stderr)
        lines = result.stdout.split()
        self.assertEqual(lines[0], "CAUGHT", result.stdout)
        self.assertLess(float(lines[1]), 1.5, result.stdout)


if __name__ == "__main__":
    unittest.main()
