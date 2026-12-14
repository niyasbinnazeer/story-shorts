// Starts the video run on GitHub at the times in wrangler.toml, because GitHub's own timer runs late or not at all.
const RUN_URL = "https://api.github.com/repos/niyasbinnazeer/story-shorts/actions/workflows/daily.yml/dispatches";

export default {
  async scheduled(event, env) {
    for (let attempt = 1; ; attempt++) {
      const reply = await fetch(RUN_URL, {
        method: "POST",
        headers: {
          Authorization: `Bearer ${env.GH_TOKEN}`,
          Accept: "application/vnd.github+json",
          "User-Agent": "story-shorts-timer",
        },
        body: JSON.stringify({ ref: "main" }),
      });
      if (reply.ok) return console.log("Video run started.");
      // A rejected key will not fix itself; anything else is worth another try.
      if (attempt === 3 || reply.status < 500) throw new Error(`GitHub said ${reply.status}: ${await reply.text()}`);
      await new Promise((done) => setTimeout(done, 20000));
    }
  },
};
