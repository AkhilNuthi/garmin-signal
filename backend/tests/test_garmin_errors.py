import requests

from app.garmin import _safe_response_error


def _error(status: int) -> requests.HTTPError:
    response = requests.Response()
    response.status_code = status
    return requests.HTTPError(response=response)


def test_token_400_explains_the_key_and_env_override():
    message = _safe_response_error(_error(400), "Token exchange failed")
    assert "HTTP 400" in message and "new key" in message and "GARMIN_PERSONAL_API_KEY" in message


def test_other_400s_keep_the_generic_message():
    assert _safe_response_error(_error(400), "Sleep request failed").endswith("Check Garmin Connect access and try again.")
