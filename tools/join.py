"""Join a test room with its code, the way a phone does. The first guest is the boss."""

import http.client
import json
import ssl
from urllib.parse import urlsplit


def join(link, code=None, token=None, status=200, source=None):
    url = urlsplit(link)
    conn = http.client.HTTPSConnection(
        url.hostname,
        url.port,
        timeout=5,
        source_address=source,
        context=ssl._create_unverified_context(),
    )
    body = json.dumps({"code": url.fragment if code is None else code, "token": token})
    conn.request("POST", "/join", body, {"Origin": f"https://{url.netloc}"})
    response = conn.getresponse()
    assert response.status == status, response.status
    data = response.read()
    conn.close()
    return json.loads(data) if status == 200 else None
