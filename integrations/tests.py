import hashlib
import hmac
import json
from datetime import datetime, timezone as dt_timezone

from django.contrib.auth import get_user_model
from django.contrib.auth.hashers import check_password, make_password
from django.test import Client, TestCase, override_settings

from web.models import CentreUserAccount


@override_settings(
    SSCEGOV_INTEGRATION_API_KEY="test-api-key",
    SSCEGOV_INTEGRATION_HMAC_SECRET="test-hmac-secret",
    SECURE_PROXY_SSL_HEADER=("HTTP_X_FORWARDED_PROTO", "https"),
)
class ExamQualifiedUserApiTests(TestCase):
    endpoint = "/api/integrations/sscentrepreneur/exam-qualified-user/"

    def payload(self, **changes):
        data = {
            "schema_version": 1,
            "source_system": "sscentrepreneur",
            "source_user_id": 10,
            "source_candidate_id": 20,
            "username": "123456789012",
            "email": "candidate@example.com",
            "mobile": "9876543210",
            "full_name": "Qualified Candidate",
            "address": "Candidate address",
            "aadhaar_number": "123456789012",
            "exam_status": "Passed",
            "exam_completed_at": "2026-11-16T10:00:00+00:00",
            "centre": {
                "owner_name": "Qualified Candidate",
                "name": "Test Panchayat",
                "state": "Kerala",
                "district": "Kollam",
                "local_body": "Panchayath",
                "ward_number": "4",
                "centre_email": "candidate@example.com",
                "centre_phone_number": "9876543210",
                "location": "8.5,76.9",
            },
            "password_hash": make_password("9876543210"),
        }
        data.update(changes)
        return data

    def exemption_payload(self, **changes):
        data = self.payload()
        data.pop("exam_completed_at")
        data.update(
            {
                "qualification_type": "main_exam_exemption",
                "approved_at": "2026-11-20T10:00:00+00:00",
                "exemption_metadata": {
                    "reason": "Previously qualified through an approved route",
                    "reference": "EXEMPT-20",
                    "approved_by": "SS Centrepreneur",
                },
            }
        )
        data.update(changes)
        return data

    def request(self, payload, api_key="test-api-key", secure=True):
        body = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
        timestamp = str(int(datetime.now(dt_timezone.utc).timestamp()))
        signature = hmac.new(
            b"test-hmac-secret",
            timestamp.encode("utf-8") + b"." + body,
            hashlib.sha256,
        ).hexdigest()
        headers = {
            "HTTP_X_SSCEGOV_API_KEY": api_key,
            "HTTP_X_SSCEGOV_TIMESTAMP": timestamp,
            "HTTP_X_SSCEGOV_SIGNATURE": signature,
        }
        if secure:
            headers["HTTP_X_FORWARDED_PROTO"] = "https"
        return Client().post(
            self.endpoint,
            data=body,
            content_type="application/json",
            **headers,
        )

    def test_create_and_replay_never_duplicates(self):
        payload = self.payload()
        first = self.request(payload)
        second = self.request(payload)

        self.assertEqual(first.status_code, 201)
        self.assertEqual(second.status_code, 200)
        self.assertTrue(first.json()["account_ready"])
        self.assertTrue(second.json()["account_ready"])
        self.assertEqual(CentreUserAccount.objects.count(), 1)
        self.assertEqual(get_user_model().objects.filter(username="123456789012").count(), 1)

    def test_standard_pass_keeps_existing_response_fields(self):
        response = self.request(self.payload())

        self.assertEqual(response.status_code, 201)
        self.assertEqual(
            set(response.json()),
            {"ok", "status", "centre_user_id", "matched_by", "account_ready"},
        )
        self.assertEqual(response.json()["status"], "created")
        self.assertEqual(response.json()["matched_by"], "new")
        self.assertTrue(response.json()["account_ready"])
        account = CentreUserAccount.objects.get()
        self.assertEqual(account.exam_status, "Passed")
        self.assertEqual(account.qualification_type, "main_exam")
        self.assertIsNotNone(account.exam_completed_at)
        self.assertIsNone(account.approved_at)

    def test_missing_pan_uses_fallback_for_new_account(self):
        response = self.request(self.payload())

        self.assertEqual(response.status_code, 201)
        self.assertEqual(CentreUserAccount.objects.get().pan_card_number, "-")

    def test_supplied_pan_is_preserved_for_new_account(self):
        response = self.request(self.payload(pan_card_number="ABCDE1234F"))

        self.assertEqual(response.status_code, 201)
        self.assertEqual(CentreUserAccount.objects.get().pan_card_number, "ABCDE1234F")

    def test_existing_real_pan_is_not_replaced_by_fallback(self):
        self.assertEqual(
            self.request(self.payload(pan_card_number="ABCDE1234F")).status_code,
            201,
        )

        update = self.payload(email="updated@example.com")
        self.assertNotIn("pan_card_number", update)
        self.assertEqual(self.request(update).status_code, 200)

        account = CentreUserAccount.objects.get()
        self.assertEqual(account.pan_card_number, "ABCDE1234F")

    def test_matching_order_uses_username_then_email_then_mobile(self):
        self.assertEqual(self.request(self.payload()).status_code, 201)

        by_email = self.payload(
            source_user_id=11,
            source_candidate_id=21,
            username="123456789013",
            email="candidate@example.com",
            mobile="9876543211",
        )
        response = self.request(by_email)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["matched_by"], "email")
        self.assertEqual(CentreUserAccount.objects.count(), 1)

        by_mobile = self.payload(
            source_user_id=12,
            source_candidate_id=22,
            username="123456789014",
            email="new@example.com",
            mobile="9876543211",
        )
        response = self.request(by_mobile)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["matched_by"], "mobile")
        self.assertEqual(CentreUserAccount.objects.count(), 1)

        by_username = self.payload(
            source_user_id=13,
            source_candidate_id=23,
            username="123456789014",
            email="another@example.com",
            mobile="9876543212",
        )
        response = self.request(by_username)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["matched_by"], "username")
        self.assertEqual(CentreUserAccount.objects.count(), 1)

    def test_failed_exam_and_plaintext_password_are_rejected(self):
        failed = self.request(self.payload(exam_status="Failed"))
        self.assertEqual(failed.status_code, 400)
        self.assertEqual(CentreUserAccount.objects.count(), 0)

        plaintext = self.request(self.payload(password="9876543210"))
        self.assertEqual(plaintext.status_code, 400)
        self.assertEqual(CentreUserAccount.objects.count(), 0)

        nested_plaintext = self.payload()
        nested_plaintext["centre"]["password"] = "9876543210"
        self.assertEqual(self.request(nested_plaintext).status_code, 400)
        self.assertEqual(CentreUserAccount.objects.count(), 0)

    def test_api_authentication_requires_https_and_valid_key(self):
        self.assertEqual(self.request(self.payload(), api_key="wrong").status_code, 401)
        self.assertEqual(self.request(self.payload(), secure=False).status_code, 400)

    def test_compatible_hash_is_preserved_on_destination_user(self):
        self.assertEqual(self.request(self.payload()).status_code, 201)
        account = CentreUserAccount.objects.get()
        self.assertTrue(check_password("9876543210", account.user.password))

        update = self.payload(email="updated@example.com", password_hash=None)
        self.assertEqual(self.request(update).status_code, 200)
        account.refresh_from_db()
        self.assertTrue(check_password("9876543210", account.user.password))

    def test_valid_exemption_provisions_without_exam_completion(self):
        response = self.request(self.exemption_payload())

        self.assertEqual(response.status_code, 201)
        self.assertTrue(response.json()["account_ready"])
        account = CentreUserAccount.objects.get()
        self.assertEqual(account.exam_status, "Passed")
        self.assertEqual(account.qualification_type, "main_exam_exemption")
        self.assertIsNone(account.exam_completed_at)
        self.assertEqual(account.approved_at.isoformat(), "2026-11-20T10:00:00+00:00")
        self.assertEqual(
            account.exemption_metadata["reference"],
            "EXEMPT-20",
        )

    def test_exemption_delivery_reuses_the_same_account(self):
        payload = self.exemption_payload()
        first = self.request(payload)
        second = self.request(payload)

        self.assertEqual(first.status_code, 201)
        self.assertEqual(second.status_code, 200)
        self.assertEqual(second.json()["matched_by"], "source_candidate_id")
        self.assertTrue(second.json()["account_ready"])
        self.assertEqual(CentreUserAccount.objects.count(), 1)
        self.assertEqual(get_user_model().objects.count(), 1)

    def test_exemption_requires_approved_at_metadata_and_no_exam_date(self):
        missing_approval = self.exemption_payload()
        missing_approval.pop("approved_at")
        self.assertEqual(self.request(missing_approval).status_code, 400)

        invalid_approval = self.exemption_payload(approved_at="not-a-date")
        self.assertEqual(self.request(invalid_approval).status_code, 400)

        missing_metadata = self.exemption_payload()
        missing_metadata.pop("exemption_metadata")
        self.assertEqual(self.request(missing_metadata).status_code, 400)

        exam_date = self.exemption_payload(
            exam_completed_at="2026-11-16T10:00:00+00:00"
        )
        self.assertEqual(self.request(exam_date).status_code, 400)
        self.assertEqual(CentreUserAccount.objects.count(), 0)
