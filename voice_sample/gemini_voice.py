"""One-off: Gemini voiceover for the DealCircuit motion sample. Prints the clip as base64 in the log.

The whole script is read in one request, so the delivery stays consistent and only one request of the
free daily quota is used. The lines are cut apart later at the pauses.
"""
import base64, pathlib, sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import gemini  # noqa: E402

gemini.STYLE = ("friendly, upbeat Indian tech deals host talking to one viewer, speaking with a natural "
                "Indian English accent, confident and conversational, crisp and quick but never rushed, "
                "a short pause between sentences")
SCRIPT = (
    "Sony XM5. Now just nineteen nine eighty nine. ... "
    "Thirty hours of battery. ... "
    "Eight mics that wipe out noise. ... "
    "A three minute charge, three hours of music. ... "
    "That is forty three percent off. You save over fifteen thousand rupees. ... "
    "Grab it from the link in bio."
)
for voice in sys.argv[1:]:
    out = pathlib.Path(f"vo_{voice}.audio")
    try:
        gemini.speak(SCRIPT, voice, out)
        print(f"CLIP {voice} " + base64.b64encode(out.read_bytes()).decode(), flush=True)
    except SystemExit as error:
        print("ERR", voice, str(error)[:300], flush=True)
