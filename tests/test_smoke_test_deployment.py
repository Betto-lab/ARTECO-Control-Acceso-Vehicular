
import importlib.util
import sys
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path


MODULE_PATH = Path(__file__).parents[1] / "scripts" / "smoke_test_deployment.py"
SPEC = importlib.util.spec_from_file_location(
    "smoke_test_deployment", MODULE_PATH
)

smoke = importlib.util.module_from_spec(SPEC)

assert SPEC.loader
sys.modules[SPEC.name] = smoke
SPEC.loader.exec_module(smoke)


class StubHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        routes = {
            "/frontend": (
                200,
                "text/html; charset=utf-8",
                "<h1>ARTECO</h1>"
                "<h2>Registrar vehículo autorizado</h2>"
                "<button>Iniciar sesión</button>"
            ),
            "/vehicle-access": (
                401,
                "application/json",
                '{"message": "Unauthorized"}'
            ),
            "/demo/vehicle-access": (
                404,
                "application/json",
                '{"message": "Not Found"}'
            ),
            "/public-api": (
                200,
                "application/json",
                '{"events": []}'
            )
        }

        status, content_type, body = routes.get(
            self.path,
            (404, "application/json", '{"message": "Not Found"}')
        )

        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.end_headers()
        self.wfile.write(body.encode("utf-8"))

    def log_message(self, *_args):
        pass


class SmokeTestDeploymentTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(
            ("127.0.0.1", 0), StubHandler
        )
        cls.thread = threading.Thread(
            target=cls.server.serve_forever,
            daemon=True
        )
        cls.thread.start()

        cls.base_url = (
            f"http://127.0.0.1:{cls.server.server_port}"
        )

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join()

    def test_frontend_and_api_pass(self):
        results = smoke.run(
            f"{self.base_url}/frontend",
            f"{self.base_url}/vehicle-access"
        )

        self.assertEqual(len(results), 3)
        self.assertTrue(all(result.ok for result in results))

    def test_frontend_rejects_missing_identity_marker(self):
        self.assertFalse(
            smoke.check_frontend(
                f"{self.base_url}/public-api"
            ).ok
        )

    def test_api_rejects_non_json_response(self):
        self.assertFalse(
            smoke.check_protected_api(
                f"{self.base_url}/frontend"
            ).ok
        )

    def test_api_rejects_public_access(self):
        self.assertFalse(
            smoke.check_protected_api(
                f"{self.base_url}/public-api"
            ).ok
        )

    def test_api_requires_authentication(self):
        self.assertTrue(
            smoke.check_protected_api(
                f"{self.base_url}/vehicle-access"
            ).ok
        )

    def test_demo_route_removed(self):
        self.assertTrue(
            smoke.check_removed_demo(
                f"{self.base_url}/vehicle-access"
            ).ok
        )


if __name__ == "__main__":
    unittest.main()
