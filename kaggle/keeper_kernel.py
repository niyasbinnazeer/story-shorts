# Runs on Kaggle's free GPU: the hooded Lantern Keeper speaking one line, with InfiniteTalk through WanGP
# (open source, made for small graphics cards). Inputs come from the private dataset attached to this notebook.
import glob, json, os, shutil, subprocess, sys, time

def run(cmd, cwd=None):
    print("$", cmd, flush=True)
    subprocess.run(cmd, shell=True, check=True, cwd=cwd)

run("nvidia-smi; df -h; free -g; python --version")
keeper = glob.glob("/kaggle/input/**/keeper.png", recursive=True)[0]
voice = glob.glob("/kaggle/input/**/line.wav", recursive=True)[0]
out = "/kaggle/working/out"
os.makedirs(out, exist_ok=True)

# Put the program and its model files on the disk with the most room.
home = max(["/kaggle/tmp", "/tmp", "/kaggle/working"],
           key=lambda p: shutil.disk_usage(p).free if os.path.isdir(p) else 0)
wgp = os.path.join(home, "Wan2GP")
run(f"git clone --depth 1 https://github.com/deepbeepmeep/Wan2GP {wgp}")
run("pip install -q torch==2.7.1 torchvision==0.22.1 torchaudio==2.7.1 --index-url https://download.pytorch.org/whl/cu126")
skip = ("torch", "jax", "pygame", "sounddevice", "gradio")
reqs = [l for l in open(f"{wgp}/requirements.txt").read().splitlines()
        if l.strip() and not l.startswith("#") and not l.split("=")[0].split(">")[0].strip().lower().startswith(skip)]
open("/kaggle/working/reqs.txt", "w").write("\n".join(reqs))
run("pip install -q -r /kaggle/working/reqs.txt gradio==5.29.0")

# A speed-up add-on (open source, made for this model) lets it finish in a few steps with no extra guidance passes.
lora = "lightx2v_i2v_480p_rank64.safetensors"
loras = "/tmp/loras"  # outside /kaggle/working, so it is not copied into the notebook output
os.makedirs(loras, exist_ok=True)
for url in ("https://huggingface.co/Kijai/WanVideo_comfy/resolve/main/Lightx2v/"
            "lightx2v_I2V_14B_480p_cfg_step_distill_rank64_bf16.safetensors",
            "https://huggingface.co/Kijai/WanVideo_comfy/resolve/main/"
            "Wan21_I2V_14B_lightx2v_cfg_step_distill_lora_rank64.safetensors"):
    if subprocess.run(f"wget -q -O {loras}/{lora} {url}", shell=True).returncode == 0:
        print("Downloaded the speed-up add-on from", url, flush=True)
        break
else:
    lora = None
    print("The speed-up add-on could not be downloaded, so this run uses 10 normal steps.", flush=True)

settings = {
    "model_type": "infinitetalk",
    "prompt": ("A hooded storyteller holds a glowing brass lantern and speaks to the camera, gesturing slowly with his "
               "free hand, the flame flickering, cloak moving slightly, night, cinematic painting"),
    "image_prompt_type": "S",
    "image_start": keeper,
    "image_refs": [keeper],
    "audio_prompt_type": "A",
    "audio_guide": voice,
    "resolution": "480x832",
    "video_length": 81,  # one window of 81 frames, about 3 seconds, so no second pass
    "sliding_window_size": 81,
    "seed": 7,
}
if not lora:
    settings["num_inference_steps"] = 10
flags = f"--fp16 --attention sdpa --profile 4 --output-dir {out} --verbose 1"
if lora:
    # WanGP accepts an absolute path for an add-on (wgp.py: update_loras_url_cache and check_loras_exist keep it as
    # it is), so no folder guessing. The other values are WanGP's own preset for this add-on,
    # profiles/wan_i2v/"Image2Video lightx2v - 4 Steps.json": 4 steps and one guidance pass instead of three.
    settings.update({"activated_loras": [f"{loras}/{lora}"], "loras_multipliers": "1", "num_inference_steps": 4,
                     "guidance_phases": 1, "guidance_scale": 1, "alt_guidance_scale": 1, "audio_guidance_scale": 1})
json.dump(settings, open("/kaggle/working/settings.json", "w"), indent=2)
print("Settings:", json.dumps(settings), flush=True)
check = f"python wgp.py --process /kaggle/working/settings.json --dry-run {flags}"
if lora and subprocess.run(check, shell=True, cwd=wgp).returncode:
    # The program would not take the add-on, so make the clip without it rather than stopping.
    print("The program did not accept the speed-up add-on, so this run uses 10 normal steps.", flush=True)
    for name in ("activated_loras", "loras_multipliers", "guidance_phases", "guidance_scale", "alt_guidance_scale",
                 "audio_guidance_scale"):
        settings.pop(name)
    settings["num_inference_steps"] = 10
    json.dump(settings, open("/kaggle/working/settings.json", "w"), indent=2)
    print("Settings:", json.dumps(settings), flush=True)
run(check, cwd=wgp)
# The program can stay open after saving the video, so watch for the file and close the program once it is saved.
job = subprocess.Popen(f"exec python wgp.py --process /kaggle/working/settings.json {flags}", shell=True, cwd=wgp)
found, sizes = [], {}
while True:
    time.sleep(20)
    found = sorted(glob.glob(f"{out}/**/*.mp4", recursive=True), key=os.path.getmtime)
    if found and sizes.get(found[-1]) == os.path.getsize(found[-1]) > 0:
        break  # the newest video has stopped growing
    if found:
        sizes[found[-1]] = os.path.getsize(found[-1])
    if job.poll() is not None and not found:
        sys.exit("No video was made.")
job.kill()
shutil.copy(found[-1], "/kaggle/working/talking-keeper.mp4")
print("Made", found[-1])
