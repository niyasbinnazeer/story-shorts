"""DealCircuit presenter sample: the GPU parts, on Modal (pay per second, inside the monthly free credit).

talk():    InfiniteTalk (the Lantern keeper's program) makes the presenter speak a voice line from a still frame.
animate(): Wan 2.2 image-to-video (Lightning, 4 steps) turns a still frame into a 5-second shot of her using the product.

Both go through WanGP, pinned to the version the Lantern keeper uses, and share the keeper's model Volume so the
InfiniteTalk files are not downloaded again. Needs MODAL_TOKEN_ID and MODAL_TOKEN_SECRET.
"""
import modal

WGP_COMMIT = "16396dd"
LORA = "/root/loras/lightx2v_i2v_480p_rank64.safetensors"
LORA_URL = ("https://huggingface.co/Kijai/WanVideo_comfy/resolve/main/Lightx2v/"
            "lightx2v_I2V_14B_480p_cfg_step_distill_rank64_bf16.safetensors")
RESOLUTION = "720x1280"  # width x height, vertical

app = modal.App("dealcircuit-presenter")
ckpts = modal.Volume.from_name("lantern-wgp-ckpts", create_if_missing=True)
image = (
    modal.Image.debian_slim(python_version="3.11")
    .apt_install("git", "wget", "ffmpeg", "libgl1", "libglib2.0-0", "build-essential")
    .pip_install("torch==2.7.1", "torchvision==0.22.1", "torchaudio==2.7.1",
                 index_url="https://download.pytorch.org/whl/cu126")
    .run_commands(
        f"git clone https://github.com/deepbeepmeep/Wan2GP /root/Wan2GP && cd /root/Wan2GP && git checkout {WGP_COMMIT}",
        "grep -viE '^[[:space:]]*(torch|jax|pygame|sounddevice|gradio|#|$)' /root/Wan2GP/requirements.txt"
        " > /root/reqs.txt && pip install -r /root/reqs.txt gradio==5.29.0",
        f"mkdir -p /root/loras && (wget -q -O {LORA} {LORA_URL} || rm -f {LORA})",
    )
)
FLAGS = "--attention sdpa --profile 4 --verbose 1"


def _run_wgp(settings: dict, out: str, min_seconds: float, kinds=("mp4",)) -> bytes:
    """Runs one WanGP job and returns the finished mp4. WanGP can stay open after saving, so watch for the file."""
    import glob, json, os, subprocess, time
    work = os.path.dirname(out)
    os.makedirs(out, exist_ok=True)
    path = f"{work}/settings.json"
    json.dump(settings, open(path, "w"), indent=2)
    print("Settings:", json.dumps(settings), flush=True)
    flags = f"{FLAGS} --output-dir {out}"
    if subprocess.run(f"python wgp.py --process {path} --dry-run {flags}", shell=True, cwd="/root/Wan2GP").returncode:
        raise RuntimeError("WanGP refused the settings")
    # The dry run writes WanGP's config. Its automatic INT8 kernel choice picks a library that needs CUDA 13 on the
    # L40S (it failed on Dec 26), so use plain PyTorch for INT8 layers instead.
    config = "/root/Wan2GP/wgp_config.json"
    if os.path.exists(config):
        values = json.load(open(config))
        values["int8_kernels"] = "disabled"
        json.dump(values, open(config, "w"), indent=1)
    job = subprocess.Popen(f"exec python wgp.py --process {path} {flags}", shell=True, cwd="/root/Wan2GP")

    def length(p):
        done = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", p],
                              capture_output=True, text=True)
        try:
            return float(done.stdout.strip())
        except ValueError:
            return 0.0

    sizes, start = {}, time.time()
    while True:
        time.sleep(15)
        found = sorted((f for k in kinds for f in glob.glob(f"{out}/**/*.{k}", recursive=True)), key=os.path.getmtime)
        if found and sizes.get(found[-1]) == os.path.getsize(found[-1]) > 0 and (
                not min_seconds or length(found[-1]) >= min_seconds or job.poll() is not None):
            break
        if found:
            sizes[found[-1]] = os.path.getsize(found[-1])
        if job.poll() is not None and not found:
            raise RuntimeError("WanGP stopped without making anything")
    job.kill()
    print(f"Made {found[-1]} in {time.time() - start:.0f} s", flush=True)
    return open(found[-1], "rb").read()


@app.function(image=image, gpu=["L40S", "A100-80GB", "A10"], cpu=4, memory=65536, timeout=3 * 3600,
              volumes={"/root/Wan2GP/ckpts": ckpts})
def animate(shots: list) -> list:
    """shots: [{"id", "picture": bytes, "prompt"}] -> [(id, mp4 bytes or None, note)], one after another."""
    import subprocess
    subprocess.run("nvidia-smi --query-gpu=name,memory.total --format=csv; free -g", shell=True)
    results = []
    for n, shot in enumerate(shots):
        work = f"/root/work/{shot['id']}"
        import os
        os.makedirs(work, exist_ok=True)
        open(f"{work}/frame.png", "wb").write(shot["picture"])
        settings = {
            "model_type": "i2v_2_2_Enhanced_Lightning_v2", "prompt": shot["prompt"],
            "negative_prompt": "blurry, distorted hands, extra fingers, warped product, text, watermark, cartoon",
            "image_prompt_type": "S", "image_start": f"{work}/frame.png",
            "resolution": RESOLUTION, "video_length": 81, "seed": 11 + n,
            "num_inference_steps": 4, "guidance_phases": 2, "switch_threshold": 900,
            "guidance_scale": 1, "guidance2_scale": 1, "flow_shift": 5,
        }
        try:
            results.append((shot["id"], _run_wgp(settings, f"{work}/out", 4.8), "ok"))
        except Exception as error:  # one failed shot shouldn't lose the others
            results.append((shot["id"], None, str(error)))
        ckpts.commit()
    return results


@app.function(image=image, gpu=["L40S", "A10", "L4"], cpu=4, memory=49152, timeout=3 * 3600,
              volumes={"/root/Wan2GP/ckpts": ckpts})
def talk(shots: list) -> list:
    """shots: [{"id", "picture": bytes, "voice": wav bytes, "seconds": float, "prompt"}] -> [(id, mp4 or None, note)]."""
    import math, os, subprocess
    subprocess.run("nvidia-smi --query-gpu=name,memory.total --format=csv; free -g", shell=True)
    results = []
    for shot in shots:
        work = f"/root/work/{shot['id']}"
        os.makedirs(work, exist_ok=True)
        open(f"{work}/frame.png", "wb").write(shot["picture"])
        open(f"{work}/line.wav", "wb").write(shot["voice"])
        seconds = math.ceil(shot["seconds"])
        settings = {
            "model_type": "infinitetalk", "prompt": shot["prompt"],
            "image_prompt_type": "S", "image_start": f"{work}/frame.png", "image_refs": [f"{work}/frame.png"],
            "audio_prompt_type": "A", "audio_guide": f"{work}/line.wav",
            "resolution": RESOLUTION, "seed": 7, "video_length": f"{seconds}s", "sliding_window_size": 81,
        }
        if os.path.exists(LORA):
            settings.update({"activated_loras": [LORA], "loras_multipliers": "1", "num_inference_steps": 4,
                             "guidance_phases": 1, "guidance_scale": 1, "alt_guidance_scale": 1,
                             "audio_guidance_scale": 1})
        else:
            settings["num_inference_steps"] = 10
        try:
            results.append((shot["id"], _run_wgp(settings, f"{work}/out", seconds - 0.2), "ok"))
        except Exception as error:
            results.append((shot["id"], None, str(error)))
        ckpts.commit()
    return results


@app.function(image=image, gpu=["L40S", "A100-80GB"], cpu=4, memory=65536, timeout=2 * 3600,
              volumes={"/root/Wan2GP/ckpts": ckpts})
def pictures(face_prompt: str, face: bytes, product: bytes, shots: list) -> dict:
    """The presenter's face (Z-Image Turbo, if face is empty) and each shot's first frame (Qwen Image Edit Plus 2511,
    given the face and the brand's product photo). shots: [{"id", "prompt"}]. Returns {"face": bytes, id: bytes}."""
    import os, subprocess
    subprocess.run("nvidia-smi --query-gpu=name,memory.total --format=csv; free -g", shell=True)
    work = "/root/work/pictures"
    os.makedirs(work, exist_ok=True)
    kinds = ("png", "jpg", "jpeg", "webp")
    results = {}
    if not face:
        face = _run_wgp({"model_type": "z_image", "prompt": face_prompt, "resolution": "720x1280",
                         "num_inference_steps": 8, "guidance_scale": 0, "seed": 21, "batch_size": 1},
                        f"{work}/face", 0, kinds)
        ckpts.commit()
    results["face"] = face
    open(f"{work}/face.png", "wb").write(face)
    open(f"{work}/product.png", "wb").write(product)
    for n, shot in enumerate(shots):
        if shot.get("base_image"):
            open(f"{work}/{shot['id']}_base.png", "wb").write(shot["base_image"])
        try:
            results[shot["id"]] = _run_wgp({
                "model_type": "qwen_image_edit_plus2_20B", "prompt": shot["prompt"],
                "video_prompt_type": "I",
                "image_refs": ([f"{work}/{shot['id']}_base.png"] if shot.get("base_only") else
                               [f"{work}/{shot['id']}_base.png" if shot.get("base_image") else f"{work}/face.png",
                                f"{work}/product.png"]),
                "resolution": "720x1280", "num_inference_steps": 30, "guidance_scale": 4, "seed": 31 + n,
                "batch_size": 1, "denoising_strength": 1.0, "model_mode": 0},
                f"{work}/{shot['id']}", 0, kinds)
        except Exception as error:
            print("picture failed for", shot["id"], error, flush=True)
        ckpts.commit()
    return results
