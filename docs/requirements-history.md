# Requirements history

Moved out of `AGENTS.md` section 2. Read it when you wonder why a decision was made. The decisions themselves stay in `AGENTS.md`.

The user wrote in German; these are faithful English translations. Treat every item as a binding requirement.

1. Links given: `eoleedi/TimeTree-Exporter` and `gottfried1980/timetable-docker`.
   *"Can we turn these two into one TimeTree-to-ICS solution together with a dashboard, in Docker?
   We talked before about exporting TimeTree and linking it to my Outlook calendar."*
2. Link given: `Poeschl/docker-timetree-exporter`, *"And what did he do?"* — (answered: it runs
   cron + `timetree-exporter` and serves the ICS via nginx on port 8080; no dashboard, no token
   protection.) Reference only; its code is not used.
3. *"Can we also set the sync intervals in our dashboard?"*
4. *"Calendar selection must also be in the dashboard. All settings must be in the dashboard — in a
   separate menu."*
5. *"No, nothing may be stored in plaintext!"* (answer to the question whether to add a dashboard
   password, plus the plaintext-credentials complaint). Also: *"I may also want to set up a Cloudflare
   tunnel from the dashboard using the Cloudflare token. Uptime Kuma does that [in the same way].
   And I want to define whether Cloudflare exposes the dashboard or only the ICS. The Docker
   container should be slim — maybe with Alpine?"*
6. *"Create a ZIP with agent.md, the build and a README. Everything must be in English, including
   what I asked you. I will put it into a repo and another AI agent should implement it."*
   → this file, the code, and `README.md`.
