# Setup: connecting Jarvis to Instagram

This takes about 20 minutes and has to be done by you — Meta only issues access
tokens to the person who owns the Instagram account. Nobody else can do these steps
for you, including an AI.

You will end up with two values, `IG_USER_ID` and `IG_ACCESS_TOKEN`, and put them in
GitHub as secrets. After that, Jarvis runs on its own.

---

## 1. Make the Instagram account a professional account

Instagram's publishing API only works for **Business** or **Creator** accounts, not
personal ones. It is free.

In the Instagram app: **Settings → Account type and tools → Switch to professional account**.
Pick a category (any is fine), then choose **Business** or **Creator**.

## 2. Create a Meta app

1. Go to <https://developers.facebook.com/apps> and sign in with the Facebook account
   you use for business stuff.
2. **Create app**.
3. When asked what you want to do, choose the option for **Instagram** (in the current
   flow: "Other" → then pick **Business**, then add the **Instagram** product).
4. In the app's left sidebar, open **Instagram → API setup with Instagram login**.
5. Under **Generate access tokens**, connect your Instagram account and generate a token.
   Approve these permissions:
   - `instagram_business_basic` — read the account
   - `instagram_business_content_publish` — publish posts

The dashboard shows you two things. Copy both:

| What it is | Looks like | Goes into |
| --- | --- | --- |
| Instagram account ID | a long number, e.g. `17841400000000000` | `IG_USER_ID` |
| Access token | a long string starting `IGAA...` | `IG_ACCESS_TOKEN` |

The token lasts about **60 days**. Jarvis tells you in `jarvis status` when it can no
longer log in. To renew it before then, run this on your own computer:

```bash
python -m jarvis.cli refresh-token
```

and paste the new value into the GitHub secret.

> While the app is in Development mode, publishing only works for Instagram accounts
> added as testers on the app (yours is). That is all you need for your own account.
> If you ever want Jarvis to run accounts you don't own, Meta requires app review.

## 3. Add the secrets to GitHub

In your repo: **Settings → Secrets and variables → Actions**.

Under **Secrets**, add:

- `IG_USER_ID`
- `IG_ACCESS_TOKEN`

Under **Variables** (not secrets), add:

- `IG_MEDIA_BASE_URL` = `https://YOUR-GITHUB-NAME.github.io/jarvis-instagram`
- `JARVIS_TZ` = your timezone, e.g. `Europe/London` or `America/New_York`
- `JARVIS_DAILY_CAP` = `20` (a sane ceiling; the hard limit is 50-100 per 24h)

Optional, only if you want AI-written captions — any OpenAI-compatible endpoint:

- Secret `LLM_BASE_URL`, secret `LLM_API_KEY`, variable `LLM_MODEL`

## 4. Turn on GitHub Pages (so Instagram can fetch your images)

Instagram will not accept an image it cannot download from a public URL.

1. **Settings → Pages**
2. **Source**: *Deploy from a branch*
3. **Branch**: `main`, folder `/ (root)` → **Save**
4. Wait a minute. Your site is now `https://YOUR-GITHUB-NAME.github.io/jarvis-instagram/`
5. Check it: open `https://YOUR-GITHUB-NAME.github.io/jarvis-instagram/media/README.md`
   — if that loads, image links will work.

Pages on a free account needs the repository to be **public**. This repo contains no
secrets, so that is safe. Anything you put in `media/` becomes public.

## 5. Test it

Open a new issue in the repo titled `jarvis status` and submit it.

Within a minute Jarvis comments back with the account name, how much publishing quota
is left, and what is queued. If it says the token is missing, recheck step 3 — secret
names must match exactly.

Then post something real:

```
jarvis post https://.../some-image.jpg | First post from Jarvis.
```

If it fails, the comment tells you why in plain language. The usual suspects:

| Message | Fix |
| --- | --- |
| "access token is invalid or expired" | Regenerate it (step 2) and update the secret |
| "could not download that image" | The URL isn't public, or isn't a `.jpg` |
| "only accepts JPEG images" | Convert the file to JPEG |
| "aspect ratio" | Crop to between 4:5 and 1.91:1 |
| Nothing happens at all | Check the Actions tab; the run may have been skipped |

---

## The two hosts (only if step 2 confused you)

Meta has three ways to reach the same API. Jarvis defaults to the simplest one.

| Setup | Host | Needs a Facebook Page? |
| --- | --- | --- |
| **Instagram API with Instagram Login** (default) | `graph.instagram.com` | No |
| Instagram API with Facebook Login | `graph.facebook.com` | Yes, linked to the account |
| Unified Login (business portfolio) | `graph.facebook.com` | No |

If you already have a Facebook Page linked to the account and got your token from
there, set the variable `IG_API_HOST` to `graph.facebook.com`. Nothing else changes.
