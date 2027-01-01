import json
import logging
from pathlib import Path
from unittest.mock import Mock

import pytest
import requests

import function_app
import src.provider as provider_module
from src.models import OtpDelivery, Outcome
from src.otp_log import RequestLogger
from src.provider import ProviderSendError, to_endpoint_http_status
from src.providers.kwtsms import KwtSmsProvider

ENDPOINT = "https://www.kwtsms.com/API/send/"
PHONE = "+96550001234"
USERNAME = "apiuser77"
PASSWORD = "Secret-Pass-9"
CREDENTIAL = {"mode": "apiKey", "identity": USERNAME, "secret": PASSWORD}
ENV = {"KWTSMS_SENDER_ID": "MYCOMPANY"}
PROFILE = Path(__file__).resolve().parents[2] / "setup" / "providers" / "kwtsms.json"


def _delivery(message="Your verification code is 012345.", phone=PHONE, channel="sms"):
    return OtpDelivery(phone, message, channel, "message", "correlation", "en-US", otp="012345")


def _log():
    return RequestLogger(logging.getLogger("test.kwtsms"), {"function_request_id": "request"})


def _response(status, payload):
    response = Mock(status_code=status)
    response.json.return_value = payload
    return response


def _send(monkeypatch, response=None, delivery=None, env=None, channel="sms", error=None):
    request = Mock(return_value=response, side_effect=error)
    monkeypatch.setattr(provider_module.requests, "request", request)
    result = KwtSmsProvider().send_otp(
        channel, ENDPOINT, delivery or _delivery(channel=channel), CREDENTIAL,
        ENV if env is None else env, 2500, _log())
    return result, request


def _body(request):
    return json.loads(request.call_args.kwargs["data"])


def _status(monkeypatch, **kwargs):
    try:
        result, _ = _send(monkeypatch, **kwargs)
    except ProviderSendError as error:
        return error.status_code
    return to_endpoint_http_status(result)


def test_registered_under_its_lowercase_id():
    assert isinstance(function_app._providers["kwtsms"], KwtSmsProvider)


def test_secret_names_match_the_setup_profile():
    authentication = json.loads(PROFILE.read_text())["deployment"]["authentication"]
    spec = KwtSmsProvider().credential_spec
    assert spec["mode"] == authentication["mode"] == "apiKey"
    assert spec["key_vault_secret_name"] == authentication["keyVaultSecretName"]
    assert spec["identity_key_vault_secret_name"] == authentication["identityKeyVaultSecretName"]


def test_send_body_follows_the_api_documentation(monkeypatch):
    result, request = _send(monkeypatch, _response(200, {"result": "OK", "msg-id": "abc123"}))
    assert request.call_args.args == ("POST", ENDPOINT)
    assert request.call_args.kwargs["allow_redirects"] is False
    assert _body(request) == {
        "username": USERNAME, "password": PASSWORD, "sender": "MYCOMPANY",
        "mobile": "96550001234", "message": "Your verification code is 012345.", "test": "0",
    }
    assert result.outcome == Outcome.CONTINUE
    assert result.provider_message_id == "abc123"
    assert to_endpoint_http_status(result) == 200


def test_arabic_text_survives_and_digits_become_latin(monkeypatch):
    message = "رمز التحقق: ٠١٢٣٤٥"
    _, request = _send(monkeypatch, _response(200, {"result": "OK", "msg-id": "m1"}), _delivery(message))
    raw = request.call_args.kwargs["data"]
    assert raw.isascii()
    assert _body(request)["message"] == "رمز التحقق: 012345"


def test_phone_with_arabic_digits_and_spaces_is_normalized(monkeypatch):
    _, request = _send(monkeypatch, _response(200, {"result": "OK", "msg-id": "m1"}),
                       _delivery(phone="+965 ٥٠٠٠ ١٢٣٤"))
    assert _body(request)["mobile"] == "96550001234"


def test_emoji_and_hidden_characters_are_removed(monkeypatch):
    _, request = _send(monkeypatch, _response(200, {"result": "OK", "msg-id": "m1"}),
                       _delivery("Code\u200b 012345 \U0001F600"))
    assert _body(request)["message"] == "Code 012345 "


def test_test_mode_sends_test_flag_and_warns(monkeypatch, caplog):
    caplog.set_level(logging.INFO)
    _, request = _send(monkeypatch, _response(200, {"result": "OK", "msg-id": "m1"}),
                       env={**ENV, "KWTSMS_TEST_MODE": "1"})
    assert _body(request)["test"] == "1"
    assert any(getattr(r, "event_name", None) == "provider_test_mode" and r.levelno == logging.WARNING
               for r in caplog.records)


@pytest.mark.parametrize("env", [{}, {"KWTSMS_SENDER_ID": ""}, {"KWTSMS_SENDER_ID": "TOO-LONG-SENDER"},
                                 {**ENV, "KWTSMS_TEST_MODE": "yes"}])
def test_bad_configuration_fails_before_any_call(monkeypatch, env):
    with pytest.raises(ProviderSendError) as error:
        _send(monkeypatch, env=env)
    assert error.value.status_code == 502


@pytest.mark.parametrize("kwargs", [
    {"channel": "voice"},
    {"delivery": _delivery(phone="+123")},
    {"delivery": _delivery(phone="")},
    {"delivery": _delivery(message="\U0001F600\u200b")},
])
def test_bad_input_answers_400_without_calling_kwtsms(monkeypatch, caplog, kwargs):
    caplog.set_level(logging.INFO)
    with pytest.raises(ProviderSendError) as error:
        _send(monkeypatch, **kwargs)
    assert error.value.status_code == 400
    assert any(getattr(r, "event_name", None) == "request_failed" for r in caplog.records)


@pytest.mark.parametrize("http,payload,expected", [
    (200, {"result": "OK", "msg-id": "m1", "numbers": 1, "points-charged": 1}, 200),
    (200, {"result": "OK"}, 502),
    (200, {"unexpected": True}, 502),
    (200, {"result": "ERROR", "code": "ERR010"}, 502),
    (403, {"result": "ERROR", "code": "ERR003", "description": "Wrong username or password."}, 400),
    (403, {"result": "ERROR", "code": "ERR024"}, 400),
    (406, {"result": "ERROR", "code": "ERR025"}, 400),
    (406, {"result": "ERROR", "code": "ERR026"}, 400),
    (406, {"result": "ERROR", "code": "ERR011"}, 400),
    (406, {"result": "ERROR", "code": "ERR013"}, 429),
    (406, {"result": "ERROR", "code": "ERR028"}, 429),
    (406, {"result": "ERROR", "code": "ERR035"}, 429),
    (406, {"result": "ERROR", "code": "ERR031"}, 422),
    (406, {"result": "ERROR", "code": "ERR032"}, 422),
    (500, {"result": "ERROR", "code": "ERR999"}, 502),
])
def test_response_mapping(monkeypatch, http, payload, expected):
    assert _status(monkeypatch, response=_response(http, payload)) == expected


def test_blocked_and_unrecognized_results_are_labelled():
    provider = KwtSmsProvider()
    blocked = provider.map_response({"result": "ERROR", "code": "ERR032"}, 406)
    assert blocked.outcome == Outcome.BLOCK and blocked.failure_reason == "provider_blocked"
    unknown = provider.map_response({"result": "MAYBE"}, 200)
    assert unknown.status_recognized is False
    assert unknown.failure_reason == "unrecognized_provider_status"


def test_timeout_answers_504(monkeypatch):
    assert _status(monkeypatch, error=requests.exceptions.ReadTimeout()) == 504


def test_logs_hold_no_number_code_or_login(monkeypatch, caplog):
    caplog.set_level(logging.DEBUG)
    _send(monkeypatch, _response(200, {"result": "OK", "msg-id": "m1", "balance-after": 77}))
    _send(monkeypatch, _response(403, {"result": "ERROR", "code": "ERR003"}), env={**ENV, "KWTSMS_TEST_MODE": "1"})
    dumped = " ".join(caplog.text.split()) + " " + " ".join(str(r.__dict__) for r in caplog.records)
    for private in ("96550001234", "012345", USERNAME, PASSWORD, "balance-after"):
        assert private not in dumped


@pytest.mark.parametrize("region", ["global", "eu"])
def test_both_setup_routes_send_to_the_same_kwtsms_address(region):
    # Setup picks the route from the directory and rejects a provider without it.
    deployment = json.loads(PROFILE.read_text(encoding="utf-8"))["deployment"]
    assert deployment["supportedEndpointRegions"] == ["global", "eu"]
    route = deployment["routes"][region]
    assert route["smsEndpoint"] == ENDPOINT
    assert 0 < route["timeoutMilliseconds"] <= 2500
    request = KwtSmsProvider().build_request("sms", route["smsEndpoint"], _delivery(), CREDENTIAL, ENV)
    assert request.url == ENDPOINT
