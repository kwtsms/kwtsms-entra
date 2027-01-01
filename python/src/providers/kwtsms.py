"""kwtSMS adapter: sends Microsoft Entra ID sign-in codes as SMS through the kwtSMS API.

API reference: https://www.kwtsms.com/api-documentation.html
Credentials come from two Key Vault secrets (API username and API password, never the
account mobile number). Settings: KWTSMS_SENDER_ID (required, a private Sender ID) and
KWTSMS_TEST_MODE (0 or 1, default 0; 1 queues the message and never delivers it).
"""
import json
import logging
import re

from kwtsms import clean_message, validate_phone_input

from .. import otp_log
from ..models import Outcome, ProviderResult
from ..provider import OutboundRequest, PhoneProviderBase, ProviderSendError, classify_failure

SENDER_PATTERN = re.compile(r"[A-Za-z0-9 ._-]{1,11}")
ERROR_CODE_PATTERN = re.compile(r"ERR\d{3}")
# Spam or banned-words rejection is a policy block (endpoint 422), not a failure to retry.
BLOCK_CODES = {"ERR031", "ERR032"}
# Full queue, same number too soon (a quick Resend) and the daily international cap are throttling.
THROTTLE_CODES = {"ERR013", "ERR028", "ERR035"}


class KwtSmsProvider(PhoneProviderBase):
    name = "kwtsms"
    authentication_mode = "apiKey"

    @property
    def credential_spec(self):
        return {
            "mode": self.authentication_mode,
            "key_vault_secret_name": "kwtsms-api-password",
            "identity_key_vault_secret_name": "kwtsms-api-username",
        }

    def send_otp(self, channel, endpoint, delivery, credential, env, timeout_ms, log):
        # Bad input must answer 400 with a logged reason; an exception in build_request would become 502.
        if channel != "sms":
            self._reject(log, "channel_not_supported")
        valid, _, _ = validate_phone_input(delivery.phone_number or "")
        if not valid:
            self._reject(log, "invalid_phone_number")
        if not clean_message(delivery.message or "").strip():
            self._reject(log, "empty_message")
        if (env.get("KWTSMS_TEST_MODE") or "").strip() == "1":
            log.log(logging.WARNING, "kwtSMS test mode is on: the message is queued and never delivered",
                    extra={"event_id": 1206, "event_name": "provider_test_mode"})
        return super().send_otp(channel, endpoint, delivery, credential, env, timeout_ms, log)

    @staticmethod
    def _reject(log, reason):
        otp_log.request_failed(log, logging.WARNING, "provider_request_build", reason, 400)
        raise ProviderSendError(400)

    def build_request(self, channel, endpoint, delivery, credential, env):
        sender = (env.get("KWTSMS_SENDER_ID") or "").strip()
        if not SENDER_PATTERN.fullmatch(sender):
            raise ValueError("KWTSMS_SENDER_ID is missing or invalid")
        _, _, mobile = validate_phone_input(delivery.phone_number)
        body = {
            "username": credential["identity"],
            "password": credential["secret"],
            "sender": sender,
            "mobile": mobile,
            "message": clean_message(delivery.message),
            "test": _test_flag(env),
        }
        headers = {"Content-Type": "application/json", "Accept": "application/json"}
        # ASCII JSON (\u escapes): a str body with Arabic would not survive the HTTP client's Latin-1 encoding.
        return OutboundRequest("POST", endpoint, headers, json.dumps(body))

    def map_response(self, payload, http_status):
        payload = payload if isinstance(payload, dict) else {}
        result = payload.get("result")
        message_id = payload.get("msg-id")
        code = payload.get("code")
        if result == "OK" and isinstance(message_id, str) and message_id and 200 <= http_status < 300:
            return ProviderResult(
                outcome=Outcome.CONTINUE,
                status_recognized=True,
                provider_http_status=http_status,
                provider_message_id=message_id,
                provider_status_name="OK",
            )
        recognized = result == "ERROR" and isinstance(code, str) and bool(ERROR_CODE_PATTERN.fullmatch(code))
        outcome = Outcome.BLOCK if recognized and code in BLOCK_CODES else Outcome.FAIL
        status = 429 if recognized and code in THROTTLE_CODES else http_status
        return ProviderResult(
            outcome=outcome,
            status_recognized=recognized,
            provider_http_status=status,
            provider_status_name=code if recognized else None,
            # kwtSMS sends blocks with HTTP 406; label them as blocks, not as HTTP errors.
            failure_reason="provider_blocked" if outcome == Outcome.BLOCK else classify_failure(status, outcome, recognized),
        )


def _test_flag(env):
    value = (env.get("KWTSMS_TEST_MODE") or "0").strip()
    if value not in ("0", "1"):
        raise ValueError("KWTSMS_TEST_MODE must be 0 or 1")
    return value
