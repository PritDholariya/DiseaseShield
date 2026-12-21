import io
from contextlib import redirect_stdout
from unittest.mock import patch

from django.test import SimpleTestCase, override_settings
from rest_framework.test import force_authenticate, APIRequestFactory

from .models import UserDetails
from .views import get_user_profile


@override_settings(CORS_ALLOWED_ORIGINS=["https://app.example.org"])
class HttpPolicyTests(SimpleTestCase):
    @patch("predict.views.UserDetails.objects.get", side_effect=UserDetails.DoesNotExist)
    def test_profile_does_not_print_authorization(self, lookup):
        request = APIRequestFactory().get("/api/profile/", HTTP_AUTHORIZATION="Bearer synthetic-marker")
        force_authenticate(request, user=UserDetails(username="sample"))
        with redirect_stdout(io.StringIO()) as output:
            response = get_user_profile(request)
        self.assertEqual(response.status_code, 404)
        self.assertEqual(output.getvalue(), "")
        lookup.assert_called_once_with(username="sample")

    def test_preflight(self):
        for origin in ("https://app.example.org", "https://unlisted.example", "null"):
            with self.subTest(origin=origin):
                response = self.client.options(
                    "/api/login/", secure=True, HTTP_ORIGIN=origin,
                    HTTP_ACCESS_CONTROL_REQUEST_METHOD="POST",
                    HTTP_ACCESS_CONTROL_REQUEST_HEADERS="authorization,content-type",
                )
                if origin == "https://app.example.org":
                    self.assertEqual(response["Access-Control-Allow-Origin"], origin)
                    self.assertIn("authorization", response["Access-Control-Allow-Headers"])
                else:
                    self.assertNotIn("Access-Control-Allow-Origin", response)
                self.assertNotIn("Access-Control-Allow-Credentials", response)

    def test_api_only(self):
        response = self.client.get("/admin/login/", secure=True, HTTP_ORIGIN="https://app.example.org")
        self.assertNotIn("Access-Control-Allow-Origin", response)

    @patch("predict.views.UserHistory.objects.filter", return_value=[])
    def test_empty_history_and_request_privacy(self, history):
        for origin in ("https://app.example.org", "https://app.example.org.other"):
            with self.subTest(origin=origin):
                output = io.StringIO()
                with redirect_stdout(output), self.assertLogs("predict.http") as logs:
                    response = self.client.post(
                        "/api/history?key=query-marker",
                        {"curruser": {"username": "body-marker"}},
                        content_type="application/json", secure=True, HTTP_ORIGIN=origin,
                        HTTP_AUTHORIZATION="Synthetic header-marker", HTTP_COOKIE="sample=cookie-marker",
                    )
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.json()["history_data"], [])
                self.assertEqual(output.getvalue(), "")
                self.assertEqual(logs.output, ["INFO:predict.http:api route=disease_history status=200"])
                self.assertEqual(response.get("Access-Control-Allow-Origin"),
                                 origin if origin == "https://app.example.org" else None)
                self.assertNotIn("Access-Control-Allow-Credentials", response)
        self.assertEqual(history.call_count, 2)
