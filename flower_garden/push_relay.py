"""HTTPS transport for already encrypted and signed Web Push requests."""
import os
from urllib.parse import urlsplit


class RelayError(OSError):
    pass


def mode():
    return os.getenv("GARDEN_PUSH_MODE", "direct").strip().lower()


class WorkerTransport:
    def __init__(self):
        self.origin = os.getenv("GARDEN_PUSH_RELAY_URL", "").strip().rstrip("/")
        self.token = os.getenv("GARDEN_PUSH_RELAY_TOKEN", "")
        try:
            url = urlsplit(self.origin)
        except ValueError:
            raise RelayError("relay-config") from None
        if (url.scheme != "https" or not url.hostname or url.username is not None or
                url.password is not None or url.path or url.query or url.fragment or len(self.token) < 32):
            raise RelayError("relay-config")

    def post(self, endpoint, *, data, headers, timeout):
        # pywebpush has already encrypted the data and signed for the original endpoint.
        import requests
        try:
            response = requests.post(
                self.origin + "/push", data=data,
                headers={**headers, "X-Garden-Relay-Token": self.token, "X-Garden-Push-Endpoint": endpoint},
                timeout=timeout + 3, allow_redirects=False,
            )
        except requests.exceptions.RequestException as error:
            raise RelayError(f"relay-connection:{type(error).__name__}") from None
        stage = response.headers.get("X-Garden-Relay-Stage")
        if stage != "upstream":
            known = {"auth", "config", "rate-limit", "route", "target", "headers", "body", "provider-connection"}
            label = stage if stage in known else "unexpected-response"
            raise RelayError(f"relay-{label}:HTTP {response.status_code}")
        return response

    def probe(self):
        import requests
        try:
            response = requests.get(self.origin + "/health", headers={"X-Garden-Relay-Token": self.token},
                                    timeout=12, allow_redirects=False)
        except requests.exceptions.RequestException as error:
            raise RelayError(f"relay-connection:{type(error).__name__}") from None
        if response.status_code != 200:
            raise RelayError(f"relay-probe:HTTP {response.status_code}")
        try:
            result = response.json()
            status = result["fcm_http_status"]
            if result["relay"] != "ok" or type(status) is not int or not 100 <= status < 500:
                raise ValueError
        except (KeyError, TypeError, ValueError):
            raise RelayError("relay-probe:invalid-response") from None
        return status


if __name__ == "__main__":
    try:
        print(f"Worker reachable; FCM returned HTTP {WorkerTransport().probe()} to the Worker probe.")
    except RelayError as error:
        raise SystemExit(str(error)) from None
