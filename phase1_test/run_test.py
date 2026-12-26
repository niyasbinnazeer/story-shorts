"""One-off check of the DealCircuit phase 1 plan + Gemini voice code on real Gemini (prints results in the log)."""
import base64, json, pathlib, sys
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from pipeline.short_plan import build_short_plan
from pipeline.gemini_voice import make_voice_lines
from pipeline.deal_checks import reconcile_prices

title = "Sony WH-1000XM5 Wireless Noise Cancelling Headphones with Auto NC Optimizer, 30 Hours Battery"
feats = "Industry-leading noise cancellation with 8 microphones and 2 processors, Up to 30 hours battery life, 3 minute quick charge gives 3 hours of playback, Multipoint connection, Speak-to-chat"
mrp, disc, _ = reconcile_prices("₹19,989", "₹34,990", "43% OFF")
plan = build_short_plan(title, "₹19,989", mrp, disc, feats)
print("PLAN " + json.dumps(plan, ensure_ascii=False))
out = pathlib.Path("p1voice")
lines = make_voice_lines(plan["lines"], out, voice=sys.argv[1], edge_voice="en-IN-NeerjaExpressiveNeural")
print("LINES " + json.dumps(lines))
for l in lines:
    print(f"CLIP {l['file']} " + base64.b64encode((out / l["file"]).read_bytes()).decode())
