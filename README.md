# peakapps-shorts

Scheduled runner that posts short vertical videos about Peak Apps Studio's own iPhone and Android apps
to our own YouTube, Instagram and X accounts.

- `videos/queue.json`: what to post next (one entry per video, the mp4 sits next to it in `videos/`).
- `ledger/ledger.json`: what was posted where, written back by each run.
- `.github/workflows/shorts.yml`: three runs a day, at most one post per platform per day.
- Publishing is off until the repository variable `PUBLISH` is set to `true`; until then each run only checks
  that every account still authenticates (read-only calls).

All credentials live in encrypted repository secrets. Nothing personal and no app source code is stored here.
