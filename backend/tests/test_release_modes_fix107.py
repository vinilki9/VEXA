from unittest import TestCase
from unittest.mock import patch
from fastapi import FastAPI
from fastapi.testclient import TestClient
from app.config import settings
from app.passenger_auth import router
from app.wallet_service import require_mock_mode
from fastapi import HTTPException

class TestReleaseModes(TestCase):
    def test_sms_router_is_disabled_in_both_modes(self):
        app = FastAPI()
        app.include_router(router)
        with TestClient(app) as client, patch.object(settings, "sms_auth_enabled", False):
            for method, url, kwargs in [
                ("post", "/api/v1/auth/passenger/request", {"json": {"phone": "+79990000000"}}),
                ("post", "/api/v1/auth/passenger/verify", {"json": {"session_id": "00000000-0000-0000-0000-000000000001", "code": "0000"}}),
                ("get", "/api/v1/auth/passenger/sessions/00000000-0000-0000-0000-000000000001", {}),
                ("post", "/api/v1/auth/passenger/callback/test/sms-aero", {"json": {}}),
            ]:
                self.assertEqual(getattr(client, method)(url, **kwargs).status_code, 503)
    def test_production_cannot_use_mock(self):
        with patch.object(settings, "environment", "production"), patch.object(settings, "wallet_provider", "mock"):
            with self.assertRaises(HTTPException):
                require_mock_mode()
