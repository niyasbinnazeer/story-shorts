# story-shorts

Makes history and mystery YouTube Shorts from a list of Wikipedia topics.

```bash
../OpenMontage/.venv/bin/python make.py
```

1. Gemini writes an 8-scene script from the article, then checks it against the article.
2. Gemini narrates it (voice in `config.json`).
3. faster-whisper times the captions.
4. A local model draws eight images (needs an Apple Silicon Mac).
5. A quiet royalty-free track is mixed in and Remotion renders the video.

Each video lands in `outbox/<date>-<topic>/` with `video.mp4`, `title.txt`, `description.txt`, `review.txt` and
`contact.jpg`. **Read `review.txt` and watch the video before publishing. Nothing is uploaded automatically.**

## Depends on
- `../OpenMontage/remotion-composer` (AGPL-3.0; renders with Remotion, which has its own licence terms)
- `GEMINI_API_KEY` in the env file named in `config.json`
- Music in `music_tracks/`: Kevin MacLeod, CC BY 4.0, credit goes in every description

## Not done yet
- Images in the cloud (change `media.image`)
- Upload: must be private until approved, with `containsSyntheticMedia` set to true
- Scheduling
