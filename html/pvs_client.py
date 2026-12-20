"""Read-only device-list access for the configured telemetry collector."""

import json

import requests


class PollError(Exception):
    def __init__(self, category, status=None):
        super().__init__(category)
        self.category = category
        self.status = status


class PvsClient:
    def __init__(self, config):
        self.config = config
        self.session = requests.Session()
        self.session.trust_env = False
        self.authenticated = False

    def close(self):
        self.session.close()

    def _get(self, path, **kwargs):
        try:
            return self.session.get(
                self.config.gateway_url + path,
                timeout=self.config.timeout_seconds,
                verify=self.config.verify_tls,
                allow_redirects=False,
                **kwargs,
            )
        except requests.Timeout:
            raise PollError("timeout") from None
        except requests.exceptions.SSLError:
            raise PollError("tls") from None
        except requests.RequestException:
            raise PollError("network") from None

    def _login(self):
        self.authenticated = False
        self.session.cookies.clear()
        response = self._get("/auth?login", auth=(self.config.username, self.config.password))
        if response.status_code >= 500:
            raise PollError("gateway_http", response.status_code)
        if response.status_code != 200 or not self.session.cookies:
            raise PollError("authentication", response.status_code)
        self.authenticated = True

    def fetch_devices(self):
        path = "/cgi-bin/dl_cgi/devices/list"
        if self.config.authenticated and not self.authenticated:
            self._login()
        response = self._get(path)
        if response.status_code in (401, 403) and self.config.authenticated:
            self._login()
            response = self._get(path)
        if response.status_code in (401, 403):
            self.authenticated = False
            raise PollError("authentication", response.status_code)
        if response.status_code != 200:
            raise PollError("gateway_http", response.status_code)

        try:
            payload = json.loads(response.content)
        except (ValueError, RecursionError):
            raise PollError("invalid_payload") from None
        devices = payload.get("devices") if isinstance(payload, dict) else payload
        if not isinstance(devices, list) or not all(isinstance(device, dict) for device in devices):
            raise PollError("invalid_payload")
        return response.content, devices
