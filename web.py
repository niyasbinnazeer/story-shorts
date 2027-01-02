"""Multipart form POST with the standard library."""
import json, time, urllib.error, urllib.request, uuid


def post_form(url, fields, files=None, headers=None, timeout=300):
    mark = uuid.uuid4().hex
    body = b""
    for name, value in fields.items():
        body += f'--{mark}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{value}\r\n'.encode()
    for name, path in (files or {}).items():
        body += (f'--{mark}\r\nContent-Disposition: form-data; name="{name}"; filename="{path.name}"\r\n'
                 "Content-Type: application/octet-stream\r\n\r\n").encode() + path.read_bytes() + b"\r\n"
    body += f"--{mark}--\r\n".encode()
    request = urllib.request.Request(url, data=body, headers={
        "Content-Type": f"multipart/form-data; boundary={mark}", **(headers or {})})
    # A slow connection can time out partway through a video upload (Dec 31: the Telegram copy failed this way after
    # the video was already on YouTube), so a network error is tried twice more before giving up.
    for wait in (30, 90, None):
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                return json.load(response)
        except urllib.error.HTTPError as error:  # never include the URL: it can contain a token
            raise SystemExit(f"Upload failed with HTTP {error.code}: {error.read().decode()[:300]}")
        except (urllib.error.URLError, TimeoutError, ConnectionError) as error:
            if wait is None:
                raise SystemExit(f"Upload failed after three tries: {getattr(error, 'reason', error)}")
            print(f"Upload interrupted ({getattr(error, 'reason', error)}); trying again in {wait} s", flush=True)
            time.sleep(wait)
