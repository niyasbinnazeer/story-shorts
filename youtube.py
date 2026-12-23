"""Uploads the newest finished video to the channel: public unless the automatic fact check found a serious problem, then private.

  python youtube.py --sign-in   once, on your Mac: allow access and pick the Unsolved by Lantern channel
  python youtube.py             upload the newest video in outbox/
"""
import base64, hashlib, json, os, secrets, sys, urllib.error, urllib.parse, urllib.request, webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer

from config import LANGUAGE, ROOT, env

CHANNEL_ID = "UCseEl5vA0ZwYtC62YR1bEAA"  # Unsolved by Lantern: nothing is uploaded anywhere else
CLIENT_FILE = ROOT / "../Automated Youtube Shorts/client_secrets.json"
AUTH_FILE = ROOT / "youtube_auth.json"
SCOPES = "https://www.googleapis.com/auth/youtube"  # manage the channel's videos: upload, and add translations to earlier ones
TOKEN_URL = "https://oauth2.googleapis.com/token"
API = "https://www.googleapis.com/youtube/v3"
UPLOAD_URL = "https://www.googleapis.com/upload/youtube/v3/videos?uploadType=resumable&part=snippet,status,localizations"


def send(url, data=None, headers=None, method=None):
    request = urllib.request.Request(url, data=data, headers=headers or {}, method=method)
    try:
        with urllib.request.urlopen(request, timeout=600) as response:
            return response.headers, json.loads(response.read() or b"{}")
    except urllib.error.HTTPError as error:  # show Google's reason, never the request
        raise SystemExit(f"YouTube said {error.code}: {error.read().decode()[:600]}")


def token(fields):
    return send(TOKEN_URL, urllib.parse.urlencode(fields).encode())[1]


def check_channel(access):
    found = send(f"{API}/channels?part=snippet&mine=true", headers={"Authorization": f"Bearer {access}"})[1]
    channels = {item["id"]: item["snippet"]["title"] for item in found.get("items", [])}
    if list(channels) != [CHANNEL_ID]:
        raise SystemExit(f"Signed in to {', '.join(channels.values()) or 'no channel'}, not Unsolved by Lantern. "
                         "Sign in again and pick Unsolved by Lantern. Nothing was saved or uploaded.")


def sign_in():
    client = json.loads(CLIENT_FILE.read_text())["installed"]
    state, verifier = secrets.token_urlsafe(16), secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
    answer = {}

    class Callback(BaseHTTPRequestHandler):
        def do_GET(self):
            query = dict(urllib.parse.parse_qsl(urllib.parse.urlparse(self.path).query))
            if query.get("state") == state:
                answer.update(query)
            self.send_response(200)
            self.send_header("Content-Type", "text/plain")
            self.end_headers()
            self.wfile.write(b"Done. Go back to the terminal." if answer else b"Waiting.")

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Callback)
    redirect = f"http://127.0.0.1:{server.server_port}/"
    url = "https://accounts.google.com/o/oauth2/v2/auth?" + urllib.parse.urlencode({
        "client_id": client["client_id"], "redirect_uri": redirect, "response_type": "code", "scope": SCOPES,
        "access_type": "offline", "prompt": "consent", "state": state,
        "code_challenge": challenge, "code_challenge_method": "S256"})
    print("Opening your browser. Pick the Unsolved by Lantern channel. If nothing opens, visit:\n\n" + url + "\n")
    webbrowser.open(url)
    while not answer:
        server.handle_request()
    if "code" not in answer:
        raise SystemExit(f"Sign-in was not allowed: {answer.get('error', 'no reason given')}")
    got = token({"client_id": client["client_id"], "client_secret": client["client_secret"], "code": answer["code"],
                 "code_verifier": verifier, "redirect_uri": redirect, "grant_type": "authorization_code"})
    if set(SCOPES.split()) - set(got.get("scope", "").split()):
        raise SystemExit("Both permissions are needed: tick both boxes on Google's screen and try again.")
    check_channel(got["access_token"])
    with open(os.open(AUTH_FILE, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as file:
        json.dump({"client_id": client["client_id"], "client_secret": client["client_secret"],
                   "refresh_token": got["refresh_token"]}, file)
    print(f"Signed in to Unsolved by Lantern. Saved to {AUTH_FILE.name}.")
    if got.get("refresh_token_expires_in"):
        print(f"WARNING: this sign-in expires in {got['refresh_token_expires_in'] // 86400} days. In Google Cloud, "
              "set the app's publishing status to 'In production', then sign in again.")


def saved_sign_in():
    text = os.environ.get("YOUTUBE_AUTH") or (AUTH_FILE.read_text() if AUTH_FILE.exists() else "")
    return json.loads(text) if text.strip() else None


def upload(box=None, publish_at=None):
    """Uploads one folder (the newest in outbox/ by default). publish_at (UTC, ISO) schedules a clean video to go public then.
    Returns (video id, 'public' | 'private'), or None when there was nothing to do."""
    auth = saved_sign_in()
    boxes = [box / "video.mp4"] if box else sorted((ROOT / "outbox").glob("*/video.mp4"), key=lambda p: p.stat().st_mtime)
    if not (auth and boxes):
        print("YouTube not set up, or nothing to upload.")
        return
    box = boxes[-1].parent
    record = box / "youtube.txt"
    if record.exists():
        print("Already uploaded:", record.read_text().split()[0])
        return
    access = token({**auth, "grant_type": "refresh_token"})["access_token"]
    check_channel(access)

    tags_file = box / "tags.txt"
    tags = tags_file.read_text().split("\n") if tags_file.exists() else []
    tags = [t.strip() for t in tags if t.strip()]
    # A video whose fact check flagged something is held back as private for you to read and decide.
    visibility = "public" if "no problems reported" in (box / "review.txt").read_text() else "private"
    clean = lambda name: (box / name).read_text().replace("<", "").replace(">", "").strip()
    description = clean("description.txt")
    body = {"snippet": {"title": clean("title.txt")[:100], "description": description[:4900], "categoryId": "27",
                        "tags": tags,
                        "defaultLanguage": LANGUAGE, "defaultAudioLanguage": LANGUAGE},
            "status": {"privacyStatus": visibility, "selfDeclaredMadeForKids": False, "containsSyntheticMedia": True}}
    try:  # titles and descriptions in Hindi, Tamil, Malayalam and Spanish; the upload goes ahead without them if this fails
        import localize
        body["localizations"] = localize.translations(box)
        body["localizations"]["en"] = {"title": body["snippet"]["title"], "description": body["snippet"]["description"]}
    except BaseException as error:
        print("No translated titles this time:", error)
    if publish_at and visibility == "public":
        # YouTube keeps it private and makes it public by itself at that time.
        body["status"].update(privacyStatus="private", publishAt=publish_at)
    video = boxes[-1].read_bytes()
    headers, _ = send(UPLOAD_URL, json.dumps(body).encode(), {
        "Authorization": f"Bearer {access}", "Content-Type": "application/json; charset=UTF-8",
        "X-Upload-Content-Type": "video/mp4", "X-Upload-Content-Length": str(len(video))})
    _, done = send(headers["Location"], video, {"Authorization": f"Bearer {access}", "Content-Type": "video/mp4"},
                   method="PUT")

    record.write_text(f"{done['id']}\n{visibility}\n")
    status = done.get("status", {})
    print(f"Uploaded {done['id']}: {status.get('privacyStatus')}, "
          f"marked as AI-made: {status.get('containsSyntheticMedia')}")
    expected = body["status"]["privacyStatus"]
    if status.get("privacyStatus") != expected or (publish_at and visibility == "public" and not status.get("publishAt")):
        raise SystemExit(f"The video is {status.get('privacyStatus')}, not {expected}. Check it now: "
                         f"https://studio.youtube.com/video/{done['id']}/edit")
    return done["id"], visibility


if __name__ == "__main__":
    sign_in() if sys.argv[1:] == ["--sign-in"] else upload()
