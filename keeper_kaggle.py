"""Sends the keeper picture and one voice line to Kaggle's free GPU, waits, and sends the clip to Telegram.

Needs the GitHub secrets KAGGLE_USERNAME and either KAGGLE_KEY (from kaggle.json) or KAGGLE_API_TOKEN (a newer token).
"""
import json, os, shutil, subprocess, sys, time

from config import ROOT, VOICE, env
from gemini import speak
from web import post_form

LINE = "Six tonnes of iron. Sixteen hundred years of rain. And still, almost no rust."
USER = os.environ.get("KAGGLE_USERNAME", "")
SLUG = "lantern-keeper-talk-2"  # a fresh notebook: Kaggle left every run of the first one queued from Dec 20 evening
DATASET, KERNEL = f"{USER}/lantern-keeper-inputs", f"{USER}/{SLUG}"
WORK = ROOT / "outbox" / "kaggle"


def kaggle(*args, check=True):
    done = subprocess.run(["kaggle", *args], capture_output=True, text=True)
    print(done.stdout[-2000:], done.stderr[-2000:], flush=True)
    if check and done.returncode:
        raise SystemExit(f"kaggle {args[0]} {args[1]} failed")
    return done.stdout


def main():
    if not (USER and (os.environ.get("KAGGLE_KEY") or os.environ.get("KAGGLE_API_TOKEN"))):
        print("KAGGLE_USERNAME and KAGGLE_KEY (or KAGGLE_API_TOKEN) are not set yet; nothing to do.")
        return
    subprocess.run(["kaggle", "quota"])  # this week's GPU hours used and left
    if os.environ.get("KAGGLE_FOLLOW") in ("cputest", "gputest"):
        return tiny_test(os.environ["KAGGLE_FOLLOW"] == "gputest")
    earlier = kaggle("kernels", "status", KERNEL, check=False).lower()
    if os.environ.get("KAGGLE_FOLLOW") == "1":  # a check on the run already on Kaggle: never start a new one
        if "queued" in earlier:  # still waiting for a GPU: say so and stop, so each check costs only a minute or two
            print("Still queued on Kaggle:", earlier.strip())
            return
        print("Following the notebook run already on Kaggle.")
        return follow(earlier)
    for _ in range(20):  # let a run that is still being stopped finish stopping before sending a new one
        if "requested" not in earlier and "running" not in earlier and "queued" not in earlier:  # cancel_acknowledged means fully stopped
            break
        time.sleep(30)
        earlier = kaggle("kernels", "status", KERNEL, check=False).lower()
    data, code = WORK / "data", WORK / "kernel"
    for folder in (data, code):
        folder.mkdir(parents=True, exist_ok=True)
    shutil.copy(ROOT / "channel" / "keeper.png", data / "keeper.png")
    speak(LINE, VOICE, data / "line.wav")
    (data / "dataset-metadata.json").write_text(json.dumps(
        {"title": "lantern-keeper-inputs", "id": DATASET, "licenses": [{"name": "CC0-1.0"}]}))
    if "lantern-keeper-inputs" in kaggle("datasets", "list", "--mine", "-s", "lantern-keeper-inputs"):
        kaggle("datasets", "version", "-p", str(data), "-m", "new line", "-r", "zip")
    else:
        kaggle("datasets", "create", "-p", str(data), "-r", "zip")  # private unless made public
    for _ in range(60):
        if "ready" in kaggle("datasets", "status", DATASET, check=False):
            break
        time.sleep(10)
    shutil.copy(ROOT / "kaggle" / "keeper_kernel.py", code / "keeper_kernel.py")
    (code / "kernel-metadata.json").write_text(json.dumps({
        "id": KERNEL, "title": SLUG, "code_file": "keeper_kernel.py", "language": "python",
        "kernel_type": "script", "is_private": True, "enable_gpu": True, "enable_internet": True,
        "machine_shape": "NvidiaTeslaT4", "dataset_sources": [DATASET]}))
    pushed = kaggle("kernels", "push", "-p", str(code))
    if "error" in pushed.lower():  # Kaggle reports a refused push in its output, not in its exit code
        raise SystemExit("Kaggle did not accept the notebook: " + pushed.strip()[-300:])
    for _ in range(20):  # wait until Kaggle shows the new run, so an old run's status is not read as this one's
        time.sleep(30)
        status = kaggle("kernels", "status", KERNEL, check=False).lower()
        if "running" in status or "queued" in status:
            break
    if os.environ.get("KAGGLE_FOLLOW") == "push":  # send only; later short checks with follow=1 save GitHub minutes
        print("Sent to Kaggle; status now:", status.strip())
        return
    follow(status)


def tiny_test(gpu):
    """A one-line notebook, to see whether Kaggle starts any run on this account, with or without a GPU."""
    slug = "lantern-gpu-test" if gpu else "lantern-cpu-test"
    code = WORK / slug
    code.mkdir(parents=True, exist_ok=True)
    (code / "test.py").write_text("import subprocess\nprint(subprocess.run(['nvidia-smi'], capture_output=True, text=True).stdout or 'no GPU')\n")
    (code / "kernel-metadata.json").write_text(json.dumps({
        "id": f"{USER}/{slug}", "title": slug, "code_file": "test.py", "language": "python", "kernel_type": "script",
        "is_private": True, "enable_gpu": gpu, "enable_internet": False,
        **({"machine_shape": "NvidiaTeslaT4"} if gpu else {})}))
    print(kaggle("kernels", "push", "-p", str(code), check=False).strip())
    for minute in range(10):
        time.sleep(60)
        status = kaggle("kernels", "status", f"{USER}/{slug}", check=False).strip()
        print(f"after {minute + 1} min:", status, flush=True)
        if "complete" in status.lower() or "error" in status.lower():
            kaggle("kernels", "output", f"{USER}/{slug}", "-p", str(code / "out"), check=False)
            for log in (code / "out").glob("*.log"):
                print(log.read_text(errors="replace")[-1500:])
            return


def follow(status):
    missing = 0
    for minute in range(300):  # up to about 5 hours, queue included
        if minute % 15 == 0:  # show where the notebook has got to
            logs = subprocess.run(["timeout", "20", "kaggle", "kernels", "logs", "-f", KERNEL],
                                  capture_output=True, text=True)
            print("--- Kaggle log so far ---", (logs.stdout + logs.stderr)[-3000:], flush=True)
        if "complete" in status or "error" in status or "cancel" in status:
            break
        time.sleep(60)
        status = kaggle("kernels", "status", KERNEL, check=False).lower()
        missing = missing + 1 if not status.strip() else 0
        if missing >= 5:
            raise SystemExit("Kaggle has no record of the notebook run.")
    kaggle("kernels", "output", KERNEL, "-p", str(WORK / "result"), check=False)
    clip = WORK / "result" / "talking-keeper.mp4"
    if not clip.exists():
        for log in (WORK / "result").glob("*.log"):  # show the end of Kaggle's own log in this run's output
            print(log.read_text(errors="replace")[-6000:])
        raise SystemExit(f"Kaggle finished without a clip ({status.strip()}). Its log is in the run's files.")
    token, chat = env("TELEGRAM_BOT_TOKEN", ""), env("TELEGRAM_REVIEW_CHAT_ID", "")
    if token and chat.isdigit():
        post_form(f"https://api.telegram.org/bot{token}/sendVideo",
                  {"chat_id": chat, "caption": "SAMPLE, not on YouTube: the Lantern Keeper speaking, made free on Kaggle"},
                  {"video": clip})
    print("Sent the talking keeper clip.")


if __name__ == "__main__":
    main()
