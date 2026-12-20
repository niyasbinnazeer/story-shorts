# story-shorts

Makes history and mystery YouTube Shorts from a list of Wikipedia topics.

```bash
../OpenMontage/.venv/bin/python make.py
```

1. Gemini writes an 8-scene script of about 70 words (about 30 seconds) from the article, then checks it against the
   article. It also writes a short line of screen text for the first 2 seconds.
2. Gemini narrates it (voice in `config.json`).
3. faster-whisper times the captions.
4. Cloudflare Workers AI draws 16 images, two per scene, so the picture changes about every 2 seconds (a local model
   is used when its keys are not set). `photos.py` swaps in up to 5 freely licensed photos from Wikipedia and Wikimedia
   Commons where Gemini finds a good match, credited in the description. When `channel/keeper.png` exists, the hooded
   Lantern Keeper is the first and last picture of every video.
5. A quiet royalty-free track is mixed in and Remotion renders the video.

Each video lands in `outbox/<date>-<topic>/` with `video.mp4`, `title.txt`, `description.txt`, `review.txt` and
`contact.jpg`. **Read `review.txt` and watch the video before publishing. Nothing is uploaded to YouTube automatically.**

## Depends on
- `../OpenMontage/remotion-composer` (AGPL-3.0; renders with Remotion, which has its own licence terms)
- `GEMINI_API_KEY` in the env file named in `config.json`
- Music in `music_tracks/`: Kevin MacLeod, CC BY 4.0, credit goes in every description

## Daily run
A Cloudflare timer (`cloudflare/`) starts the GitHub workflow (`.github/workflows/daily.yml`) at 9:45 AM and 4:45 PM India
time, because GitHub's own schedule ran hours late. `make.py` makes one video a day: the 4:45 PM run finds that day's
video already made and stops without uploading or sending anything. Every third new story is told in two parts on two
days (the titles end in "(Part 1)" and "(Part 2)"); part 1's script is kept in `parts.json` so part 2 can follow on. Each run sends its video to a private Telegram
chat and saves the finished topic in `history.json`, so `git pull` before editing. A failed run sends a Telegram alert.
`refill.py` adds topics to `topics.txt` (one Wikipedia title per line) when fewer than 14 are waiting. Every other video
comes from `topics_india.txt` (India-linked stories), which `refill.py` tops up when fewer than 7 are waiting.

Secrets: `GEMINI_API_KEY`, `CLOUDFLARE_ACCOUNT_ID`, `CLOUDFLARE_API_TOKEN`, `TELEGRAM_BOT_TOKEN`,
`TELEGRAM_REVIEW_CHAT_ID`.

The timer holds its own secret on Cloudflare, `GH_TOKEN`: a GitHub key limited to this repo's Actions. It expires; when it
does, runs stop with no alert. Replace it with `npx wrangler@4 secret put GH_TOKEN` in `cloudflare/`.

## YouTube
`youtube.py` uploads each video to Unsolved by Lantern, marked as AI-made. It is public when the automatic fact check found
no serious problem, and private when it found one, so you can read it and decide in Studio (the Telegram message links to it).
It refuses any other channel. Sign in once with `python youtube.py --sign-in` (uses the deals project's
`client_secrets.json`), then put the contents of `youtube_auth.json` in the GitHub secret `YOUTUBE_AUTH`. Without that
secret, runs skip the upload.
