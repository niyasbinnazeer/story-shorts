"""Makes the talking Lantern Keeper clip on Modal's GPU (free monthly credit) and sends it to Telegram.

Same recipe as the Kaggle test (kaggle/keeper_kernel.py): InfiniteTalk through WanGP, one 81-frame window at 480p,
with WanGP's own 4-step speed-up preset. The model files are kept in a Modal Volume, so only the first run downloads them.

Run from GitHub Actions with `modal run keeper_modal.py`. Needs the secrets MODAL_TOKEN_ID and MODAL_TOKEN_SECRET,
plus GEMINI_API_KEY (the voice line) and TELEGRAM_BOT_TOKEN / TELEGRAM_REVIEW_CHAT_ID (the review chat).
"""
import modal

GPU = ["L4", "A10", "T4"]  # the first of these that Modal has free; Modal allows GPUs only with a payment method
WGP_COMMIT = "16396dd"  # the WanGP version whose code was read for these settings
LINES = {
    "en": ("Six tonnes of iron. Sixteen hundred years of rain. And still, almost no rust. "
           "In Delhi, a pillar has stood since the fifth century, and nobody alive has ever seen it stained. "
           "Tonight, the lantern finds out why."),
    "hi": ("छह टन लोहा। सोलह सौ साल की बारिश। और फिर भी, लगभग कोई ज़ंग नहीं। "
           "दिल्ली में एक स्तंभ पाँचवीं सदी से खड़ा है, और आज जीवित किसी भी इंसान ने उस पर कभी दाग़ नहीं देखा। "
           "आज रात, लैंटर्न खोलेगा इसका राज़।"),  # says the channel's name, Lantern, not the Hindi word for a lamp
}
PROMPT = ("A hooded storyteller holds a glowing brass lantern and speaks to the camera, gesturing slowly with his "
          "free hand, the flame flickering, cloak moving slightly, night, cinematic painting")
LORA = "/root/loras/lightx2v_i2v_480p_rank64.safetensors"
LORA_URLS = ("https://huggingface.co/Kijai/WanVideo_comfy/resolve/main/Lightx2v/"
             "lightx2v_I2V_14B_480p_cfg_step_distill_rank64_bf16.safetensors",
             "https://huggingface.co/Kijai/WanVideo_comfy/resolve/main/"
             "Wan21_I2V_14B_lightx2v_cfg_step_distill_lora_rank64.safetensors")

app = modal.App("lantern-keeper")
ckpts = modal.Volume.from_name("lantern-wgp-ckpts", create_if_missing=True)
image = (
    modal.Image.debian_slim(python_version="3.11")
    .apt_install("git", "wget", "ffmpeg", "libgl1", "libglib2.0-0", "build-essential")
    .pip_install("torch==2.7.1", "torchvision==0.22.1", "torchaudio==2.7.1",
                 index_url="https://download.pytorch.org/whl/cu126")
    .run_commands(
        f"git clone https://github.com/deepbeepmeep/Wan2GP /root/Wan2GP && cd /root/Wan2GP && git checkout {WGP_COMMIT}",
        # The same packages the Kaggle run installed: everything but torch (installed above), jax, sound and UI extras.
        "grep -viE '^[[:space:]]*(torch|jax|pygame|sounddevice|gradio|#|$)' /root/Wan2GP/requirements.txt"
        " > /root/reqs.txt && pip install -r /root/reqs.txt gradio==5.29.0",
        "mkdir -p /root/loras && (wget -q -O " + LORA + " " + LORA_URLS[0]
        + " || wget -q -O " + LORA + " " + LORA_URLS[1] + " || rm -f " + LORA + ")",
    )
)


@app.function(image=image, cpu=1, memory=1024, timeout=120)
def probe() -> str:
    """No GPU: shows whether Modal starts a machine with this program at all."""
    import platform
    return f"plain machine started: {platform.node()}"


@app.function(image=image, gpu=GPU, cpu=2, memory=32768, timeout=600)
def check() -> str:
    """A one-minute look before the real run: the GPU, PyTorch on it, the speed-up add-on and WanGP starting."""
    import subprocess
    print("GPU machine started", flush=True)
    steps = ["nvidia-smi --query-gpu=name,memory.total --format=csv",
             "python -c \"import torch; print('torch', torch.__version__, 'cuda', torch.cuda.is_available(), "
             "torch.cuda.get_device_name(0))\"",
             f"ls -la {LORA}", "free -g", "cd /root/Wan2GP && git log --oneline -1 && python wgp.py --help | head -5"]
    report = []
    for step in steps:
        done = subprocess.run(step, shell=True, capture_output=True, text=True)
        report.append(f"$ {step}\n{done.stdout}{done.stderr}(exit {done.returncode})")
    return "\n".join(report)


# Memory and cores sized like Kaggle's free machine (29 GB of memory), which loaded this model.
@app.function(image=image, gpu=GPU, cpu=2, memory=32768, timeout=2 * 3600,
              volumes={"/root/Wan2GP/ckpts": ckpts})
def talk(picture: bytes, voice: bytes, seconds: int) -> bytes:
    import glob, json, os, subprocess, time

    wgp, work, out = "/root/Wan2GP", "/root/work", "/root/work/out"
    os.makedirs(out, exist_ok=True)
    open(f"{work}/keeper.png", "wb").write(picture)
    open(f"{work}/line.wav", "wb").write(voice)
    subprocess.run("nvidia-smi; df -h /root; free -g", shell=True)

    settings = {
        "model_type": "infinitetalk", "prompt": PROMPT,
        "image_prompt_type": "S", "image_start": f"{work}/keeper.png", "image_refs": [f"{work}/keeper.png"],
        "audio_prompt_type": "A", "audio_guide": f"{work}/line.wav",
        "resolution": "480x832", "seed": 7,
        # As long as the voice line: WanGP turns "Ns" into frames and makes it in 81-frame windows that overlap.
        "video_length": f"{seconds}s", "sliding_window_size": 81,
    }
    fast = {"activated_loras": [LORA], "loras_multipliers": "1", "num_inference_steps": 4, "guidance_phases": 1,
            "guidance_scale": 1, "alt_guidance_scale": 1, "audio_guidance_scale": 1}
    flags = f"--fp16 --attention sdpa --profile 4 --output-dir {out} --verbose 1"

    def write(extra):
        json.dump({**settings, **extra}, open(f"{work}/settings.json", "w"), indent=2)
        print("Settings:", json.dumps({**settings, **extra}), flush=True)
        return subprocess.run(f"python wgp.py --process {work}/settings.json --dry-run {flags}",
                              shell=True, cwd=wgp).returncode == 0

    if not (os.path.exists(LORA) and write(fast)):
        print("The speed-up add-on is missing or was refused, so this run uses 10 normal steps.", flush=True)
        if not write({"num_inference_steps": 10}):
            raise SystemExit("WanGP refused the settings.")
    # WanGP can stay open after saving the video, so watch for the file and close it once the file stops growing.
    job = subprocess.Popen(f"exec python wgp.py --process {work}/settings.json {flags}", shell=True, cwd=wgp)
    def length(path):  # seconds of video in a saved file, 0 if it cannot be read yet
        done = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", path],
                              capture_output=True, text=True)
        try:
            return float(done.stdout.strip())
        except ValueError:
            return 0.0

    sizes = {}
    while True:
        time.sleep(20)
        found = sorted(glob.glob(f"{out}/**/*.mp4", recursive=True), key=os.path.getmtime)
        # Take the video only once it has stopped growing and covers the whole voice line, or once WanGP has exited.
        # WanGP saves the first 81-frame window (3.24 s) as a video before the rest, and makes at least the frames
        # asked for, so anything shorter than the whole line is a part, not the finished clip.
        if found and sizes.get(found[-1]) == os.path.getsize(found[-1]) > 0 and (
                length(found[-1]) >= seconds - 0.2 or job.poll() is not None):
            break
        if found:
            sizes[found[-1]] = os.path.getsize(found[-1])
        if job.poll() is not None and not found:
            ckpts.commit()
            raise SystemExit("WanGP stopped without making a video.")
    job.kill()
    ckpts.commit()  # keep the downloaded model files for the next run
    print("Made", found[-1], flush=True)
    return open(found[-1], "rb").read()


@app.local_entrypoint()
def main(only_check: bool = False, lang: str = "en"):
    if only_check:
        import time
        start = time.time()
        print(probe.remote(), f"after {time.time() - start:.0f} s", flush=True)
        start = time.time()
        print(check.remote(), f"\nGPU check returned after {time.time() - start:.0f} s", flush=True)
        return
    import pathlib, sys
    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))  # the repo's own modules, on GitHub's runner
    from config import ROOT, VOICE, env
    from gemini import speak
    from web import post_form

    work = ROOT / "outbox" / "modal"
    work.mkdir(parents=True, exist_ok=True)
    speak(LINES[lang], VOICE, work / "line.wav")
    import math, wave
    with wave.open(str(work / "line.wav")) as w:
        seconds = math.ceil(w.getnframes() / w.getframerate())
    print(f"Voice line: {seconds} s", flush=True)
    clip = work / "talking-keeper.mp4"
    clip.write_bytes(talk.remote((ROOT / "channel" / "keeper.png").read_bytes(), (work / "line.wav").read_bytes(),
                                 seconds))
    token, chat = env("TELEGRAM_BOT_TOKEN", ""), env("TELEGRAM_REVIEW_CHAT_ID", "")
    if token and chat.isdigit():
        post_form(f"https://api.telegram.org/bot{token}/sendVideo",
                  {"chat_id": chat, "caption": f"SAMPLE ({lang}), not on YouTube: the Lantern Keeper speaking, made on Modal"},
                  {"video": clip})
    print("Sent the talking keeper clip.")
