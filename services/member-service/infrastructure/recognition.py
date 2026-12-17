"""Kiosk gateway to Face Recognition Management (US-22).

The kiosk only talks to member-service. For face enrollment, member-service forwards the
member's confirmation token; recognition-service checks it with member-service again before
it changes anything, so a call that skips the kiosk gets no more rights.
"""
import json
import urllib.error
import urllib.request


class RecognitionFailure(Exception):
    def __init__(self, status: int, detail: str):
        super().__init__(detail)
        self.status, self.detail = status, detail


class RecognitionClient:
    def __init__(self, base_url: str, opener=urllib.request.urlopen):
        self.base_url, self.opener = base_url.rstrip("/"), opener

    def _call(self, method: str, path: str, token: str | None = None, body: dict | None = None) -> dict:
        headers = {"Content-Type": "application/json"}
        if token:
            headers["Authorization"] = "Bearer " + token
        data = json.dumps(body).encode("utf-8") if body is not None else None
        request = urllib.request.Request(self.base_url + path, data=data, method=method, headers=headers)
        try:
            with self.opener(request, timeout=6) as response:
                return json.loads(response.read())
        except urllib.error.HTTPError as error:
            try:
                detail = json.loads(error.read())["detail"]
            except (ValueError, KeyError, TypeError):
                detail = "Face recognition is unavailable."
            raise RecognitionFailure(error.code, str(detail)) from error
        except (OSError, ValueError) as error:
            raise RecognitionFailure(503, "Face recognition is unavailable. Your member code still works.") from error

    def status(self, token, member_id):
        return self._call("GET", f"/api/recognition/enrollments/{member_id}", token)

    def enroll(self, token, member_id, agreed):
        # The prototype camera uses the member's ID as the simulated face label.
        return self._call("POST", f"/api/recognition/enrollments/{member_id}", token,
                          {"agreed": agreed, "sample_label": str(member_id)})

    def withdraw(self, token, member_id):
        return self._call("DELETE", f"/api/recognition/enrollments/{member_id}", token)

    def identify(self, sample_label):
        return self._call("POST", "/api/recognition/identifications", body={"sample_label": sample_label})
