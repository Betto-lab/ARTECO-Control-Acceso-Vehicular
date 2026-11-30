import importlib.util
import sys
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path


MODULE_PATH = Path(__file__).parents[1] / "scripts" / "smoke_test_deployment.py"
SPEC = importlib.util.spec_from_file_location("smoke_test_deployment", MODULE_PATH)
smoke = importlib.util.module_from_spec(SPEC)
assert SPEC.loader
sys.modules[SPEC.name] = smoke
SPEC.loader.exec_module(smoke)


class StubHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path.startswith("/frontend"):
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(
                "<h1>ARTECO</h1><h2>Registrar vehículo autorizado</h2>".encode("utf-8")
            )
            return
        if self.path.startswith("/api"):
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(b'{"events": []}')
            return
        self.send_response(404)
        self.end_headers()

    def log_message(self, *_args):
        pass


class SmokeTestDeploymentTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), StubHandler)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.base_url = f"http://127.0.0.1:{cls.server.server_port}"

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def test_frontend_and_api_pass(self):
        results = smoke.run(f"{self.base_url}/frontend", f"{self.base_url}/api")
        self.assertTrue(all(result.ok for result in results))

    def test_frontend_rejects_missing_identity_marker(self):
        self.assertFalse(smoke.check_frontend(f"{self.base_url}/api").ok)

    def test_api_rejects_non_json_response(self):
        self.assertFalse(smoke.check_demo_api(f"{self.base_url}/frontend").ok)


if __name__ == "__main__":
    unittest.main()
