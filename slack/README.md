# RegLens in Slack: the `/reglens` command

The website has the same command: press **Ask RegLens** at the bottom right of any page and
type `/reglens` and a question, no Slack needed.

Ask from any channel; the answer is visible only to you and cites every line:

```
/reglens how long must KYC records be kept?
/reglens nbfc: what is the cooling-off period on a digital loan?
/reglens help
```

Prefixes narrow the business: `bank:`, `nbfc:`, `pa:`, `ppi:`. Without one, RegLens answers
for any regulated entity. Free: a Slack app costs nothing, and RegLens uses the same free
LLM tiers as the website.

## Set it up (five minutes)

1. Go to <https://api.slack.com/apps>, **Create New App**, **From a manifest**, pick your
   workspace, and paste [`manifest.json`](manifest.json). Replace
   `https://YOUR-API.onrender.com` with your RegLens API address first.
2. **Install to Workspace**. The only permission asked for is `commands`: the app can't
   read messages or channels.
3. On the app's **Basic Information** page, copy the **Signing Secret** and add it to the
   API's environment (Render) as `SLACK_SIGNING_SECRET`. Redeploy.
4. In Slack, type `/reglens help`.

## How it's built (and kept safe)

- `POST /slack/command` (`api/src/reglens_api/routes_slack.py`). Every request's signature
  is checked with the signing secret (HMAC-SHA256, Slack's `v0` scheme), and requests older
  than five minutes are refused, so a captured request can't be replayed.
- Slack wants a reply within three seconds: RegLens acknowledges at once ("Reading the
  directions in force…") and posts the cited answer to Slack's `response_url` when it's
  ready. It only ever posts to `https://hooks.slack.com`: a forged request can't make the
  API call anywhere else (SSRF).
- Text from questions, the directions and the model is escaped for Slack's markup, so a
  question containing `<!channel>` can't ping a channel.
- 20 questions an hour per Slack user. Questions are logged like anonymous ones on the
  website. Without `SLACK_SIGNING_SECRET` the endpoint answers 404 and does nothing.
- On Render's free plan the API sleeps at night; a command then can take longer than
  Slack's three seconds and show a timeout. The keep-alive job covers 06:30 to 00:30 IST.
