"""One-off sample: draws the shots in explainer_sample/shots.json with Cloudflare Workers AI.
Reference pictures of the characters are drawn first and passed in, so each character keeps one look."""
import base64, io, json, os, sys, time
from pathlib import Path
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from web import post_form

HERE = Path(__file__).parent
OUT = HERE / "out"
OUT.mkdir(exist_ok=True)
spec = json.loads((HERE / "shots.json").read_text())
url = (f"https://api.cloudflare.com/client/v4/accounts/{os.environ['CLOUDFLARE_ACCOUNT_ID']}"
       "/ai/run/@cf/black-forest-labs/flux-2-klein-4b")
auth = {"Authorization": f"Bearer {os.environ['CLOUDFLARE_API_TOKEN']}"}


def draw(prompt, w, h, seed, out, ref=None):
    for attempt in range(3):
        try:
            fields = {"prompt": f"{prompt}, {spec['style']}", "width": w, "height": h, "seed": seed}
            reply = post_form(url, fields, files={"input_image_0": ref} if ref else None, headers=auth)
            Image.open(io.BytesIO(base64.b64decode(reply["result"]["image"]))).convert("RGB").save(out, quality=95)
            print("drew", out.name, flush=True)
            return
        except SystemExit as e:
            print("retry", out.name, e, flush=True)
            if attempt == 2:
                raise
            time.sleep(20)


refs = {}
for name, prompt in spec["refs"].items():
    full = OUT / f"ref-{name}.jpg"
    draw(prompt, 768, 768, 4242, full)
    small = OUT / f"ref-{name}-small.png"
    Image.open(full).resize((496, 496)).save(small)
    refs[name] = small

for i, shot in enumerate(spec["shots"], 1):
    draw(shot["prompt"], 720, 1280, 1000 + i, OUT / f"shot-{i:02d}.jpg", refs.get(shot["ref"]))
