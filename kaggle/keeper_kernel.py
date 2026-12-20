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
loras = "/tmp/loras"  # handed to the program as both of its Wan add-on folders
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
if lora:
    settings.update({"num_inference_steps": 6, "guidance_scale": 1, "audio_guidance_scale": 1,
                     "activated_loras": [lora], "loras_multipliers": "1"})
else:
    settings["num_inference_steps"] = 10
flags = f"--fp16 --attention sdpa --profile 4 --output-dir {out} --verbose 1"
if lora:
    # The program looks for add-ons in folders named in its own code, so link the file into every one of them.
    import re
    names = set()
    for src in glob.glob(f"{wgp}/**/*.py", recursive=True):
        names.update(re.findall(r"[\"'](loras[\w./-]*)[\"']", open(src, errors="ignore").read()))
    names |= {"loras", "loras_i2v", "loras/wan", "loras/wan_i2v", "loras/infinitetalk"}
    for name in sorted(names):
        if name.endswith((".json", ".py", ".safetensors", ".lset", ".txt")):
            continue
        folder = os.path.join(wgp, name)
        os.makedirs(folder, exist_ok=True)
        if not os.path.exists(os.path.join(folder, lora)):
            os.symlink(f"{loras}/{lora}", os.path.join(folder, lora))
    print("Add-on linked into:", sorted(names), flush=True)
json.dump(settings, open("/kaggle/working/settings.json", "w"), indent=2)
print("Settings:", json.dumps(settings), flush=True)
check = f"python wgp.py --process /kaggle/working/settings.json --dry-run {flags}"
if lora and subprocess.run(check, shell=True, cwd=wgp).returncode:
    # The program would not take the add-on, so make the clip without it rather than stopping.
    print("The program did not accept the speed-up add-on, so this run uses 10 normal steps.", flush=True)
    for key in ("guidance_scale", "audio_guidance_scale", "activated_loras", "loras_multipliers"):
        settings.pop(key)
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
