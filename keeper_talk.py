"""The Lantern Keeper speaking parts of the narration, made on Modal's GPU by keeper_modal.talk.

Each part is cut from the finished narration, so his lips move with the same voice the viewer hears. All parts are
made at the same time, on separate GPUs, so the wait is about as long as the longest part (about 7 to 10 minutes).
"""
import math

import media


def clips(voice, picture, spans, work):
    """voice: the narration wav. spans: (start, end) seconds to speak. Returns one mp4 path per span, in order."""
    import modal
    from keeper_modal import app, talk

    lines, seconds = [], [math.ceil(end - start) for start, end in spans]
    for k, ((start, end), whole) in enumerate(zip(spans, seconds)):
        line = work / f"keeper_line_{k}.wav"
        # Padded with silence to whole seconds (the clip's length), so the keeper stays on screen through the closing
        # music too; the video shows only the span itself.
        media.ffmpeg("-ss", f"{start:.3f}", "-t", f"{end - start:.3f}", "-i", voice,
                     "-af", f"apad=whole_dur={whole}", "-ar", "16000", "-ac", "1", line)
        lines.append(line)
    outs = [work / f"keeper_talk_{k}.mp4" for k in range(len(spans))]
    with modal.enable_output(), app.run():
        calls = [talk.spawn(picture.read_bytes(), line.read_bytes(), whole) for line, whole in zip(lines, seconds)]
        for out, call in zip(outs, calls):
            out.write_bytes(call.get(timeout=3 * 3600))
    return outs
