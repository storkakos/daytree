# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project adheres to
[Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [0.33.17] - 2026-12-02

Dependency updates; the app is unchanged.

### Changed

- Updated gunicorn to 27.0.1 and icalendar to 7.3.2. Requirements are now compiled for the image's Python 3.15, so two packages only older Python versions need are no longer installed (#178).

## [0.33.16] - 2026-12-02

Internal clean-up of the TimeTree sign-in and export; signing in, the TimeTree offer and Syncs are unchanged.

### Internal

- Internal: a TimeTree module owns the sign-in, the TimeTree offer and the export, and is the only code that hands the TimeTree credentials to the exporter (through its environment only). The Sync code keeps running a Sync and the Fetch of Subscribed calendars; the settings page calls the TimeTree module for the sign-in (#171).

## [0.33.15] - 2026-12-02

Internal clean-up of how calendar data is stored; Syncs, uploads, Fetches and the feeds are unchanged.

### Internal

- Internal: the Calendars module turns raw calendar bytes into stored events. It checks, repairs (the ICS repair, unchanged) and stores them, and owns the upload size limit; the TimeTree export, uploads and Fetches hand it their bytes, and the Sync code no longer stores calendar bytes itself (#170).

## [0.33.14] - 2026-12-02

Internal clean-up of when a Sync runs; Sync now, the sync interval, restores and the sync API are unchanged.

### Internal

- Internal: the Sync module owns the Sync timing. Callers ask for a Sync (which restarts the interval and starts it unless one runs), whether one is running and when the next is due; whether a Sync is due is decided from a passed-in time, and the scheduler thread is a thin loop around it. The exporter and its timeout can be passed in, so the timeout path is now tested (#169).

## [0.33.13] - 2026-12-02

Internal clean-up of how the Background photo is kept; the homepage photo, the manual refresh and the background API are unchanged.

### Internal

- Internal: the Background photo has its own module, which owns the photos in memory, the stored photos file, when a new photo is fetched and the manual refresh, with the current time passed in and the network reached through the network adapter. Nothing is read from disk at import; the background routes only map HTTP (#168).

## [0.33.12] - 2026-12-02

Internal clean-up of how the Weather is looked up; the homepage weather, the weather settings and the weather API are unchanged.

### Internal

- Internal: the Weather has its own module, which owns the cache, its 30-minute expiry, the geocoding of the address and the forecast, with the current time passed in. Homepage lookups reach the network through one network adapter that tests replace with a fake; the weather route only maps HTTP (#167).

## [0.33.11] - 2026-12-02

Internal clean-up of how the Waste calendar is stored; the bins on the homepage, the waste settings and backups are unchanged.

### Internal

- Internal: the Waste calendar has its own module, the only code that writes the Waste calendar file. It checks an upload, owns the size limit, switches the display on after an upload and resets the waste settings on removal, and answers the homepage's questions; the settings page, the backup and the homepage call it (#166).

## [0.33.10] - 2026-12-02

Internal clean-up of how Tasks are stored; the homepage, the tasks API and backups are unchanged.

### Internal

- Internal: Tasks have their own module, the only code that writes the Tasks file. It holds the Task rules and the lock; the tasks API and the backup call it instead of repeating them (#165).
- Tooling: `tools/release_check.py` runs the real-app check before a release against a throwaway container and prints a result table (#153).

## [0.33.9] - 2026-12-01

Internal clean-up of how stale events and sync notices are decided; the homepage note and the notices are unchanged.

### Internal

- The sync-status module decides how stale the events are and whether a failure or recovery notice is due, and keeps the flag that remembers a delivered notice. The homepage only words the note and `notify` only sends (#118).

## [0.33.8] - 2026-12-01

Internal clean-up of how each Calendar's fetch status is kept; nothing looks different.

### Internal

- Each Calendar's fetch result is recorded in the sync-status module, which also decides when a refresh is due. The Calendars module tells it to forget a Calendar when it drops one. The status lines and `/api/status` are unchanged (#117).

## [0.33.7] - 2026-12-01

Internal clean-up of how the sync status is kept; nothing looks different.

### Internal

- The sync status has its own module, and the sync run records its result through it. `/api/status` no longer returns the internal `alerted` flag; its other fields are unchanged. An existing `state.json` loads as before (#116).

## [0.33.6] - 2026-12-01

Internal clean-up: Calendars are called by the names in `GLOSSARY.md`. Existing installations and old backups keep working.

### Internal

- The stored setting `sources` is now `calendars`, and the TimeTree offer (formerly `calendars`) is `timetree_offer`. Settings and backups made before this version are migrated when they are read; new backups use the new keys, so a backup made now does not restore on an older version (#103).
- The code says `calendar` and `calendar_id` where it said `source` and `source_id`. The feeds, `/api/calendars`, event JSON and form fields are unchanged.

## [0.33.5] - 2026-12-01

Internal clean-up of how settings are written; nothing looks or behaves differently.

### Internal

- Restoring a backup replaces the settings through the settings module, and a test now fails if any code outside it writes settings (#115).

## [0.33.4] - 2026-12-01

Internal clean-up of how security settings are checked and saved; nothing looks or behaves differently.

### Internal

- The tunnel, padlock password and API token forms, and the API token's "last used" date, change settings only through the settings module (#114). The tunnel token format and the host name are checked by its rules.

## [0.33.3] - 2026-12-01

Internal clean-up of how settings are checked and saved; nothing looks or behaves differently.

### Internal

- Every setting's rule now lives in one settings module (#112).
- The sign-in, sync interval, waste collection and notification forms change settings only through that module (#113).

## [0.33.2] - 2026-12-01

Restoring a backup now keeps settings within the values the settings form allows, so the homepage no longer breaks.

### Fixed

- A restore clamps numbers (such as days ahead or clock size) to their allowed range and resets unknown choices (such as the font or appearance) to their default. Values of the wrong type are still refused.

## [0.33.1] - 2026-12-01

Restoring a backup now checks calendars as thoroughly as the other settings do.

### Fixed

- A restore removes the stored events and sync status of calendars that are not in the backup.
- A restored calendar field of the wrong type (for example the name tag, color or token) falls back to its default.

## [0.33.0] - 2026-11-07

### Changed

- The name tag at events is chosen per calendar: **Show the name at its events** under each calendar replaces the
  one switch for all. Where it was on, every calendar keeps its tag.

## [0.32.0] - 2026-11-07

### Changed

- A pencil next to each calendar name under **Calendars** shows that it can be renamed; the name looks like a
  field while it is being edited.

## [0.31.1] - 2026-11-07

### Fixed

- In the settings panel of the homepage, **‹ Settings** in a group goes back to the menu instead of closing the
  panel.
- The settings menu works again in older browsers on wall displays (from Chromium 56).

## [0.31.0] - 2026-11-06

### Changed

- The settings open on a short menu: TimeTree, Calendars, Display, Weather, Background, Waste collection,
  Notifications, Cloudflare tunnel, Security and Backup. Each opens its own page, and after saving the same page
  stays open. The browser's back button and the homepage's settings panel work with it.

## [0.30.0] - 2026-11-06

### Added

- **School events pages:** an address under **Add a calendar** can also be a web page with a Contao calendar month
  view, as many school websites have instead of a subscription. Daytree recognizes by the content whether an address
  is an ICS file or such a page, reads the current month and the next three, and keeps each event's link. The
  settings show which kind was found.

## [0.29.0] - 2026-11-06

### Added

- Calendars can be renamed under **Calendars**. A TimeTree calendar keeps its new name when the list is loaded
  again; the feed takes it over with the next sync.

## [0.28.0] - 2026-11-06

Calendars from other places.

### Added

- **Add a calendar:** from an address (`https://`, `http://` or `webcal://`) that Daytree fetches on its own
  interval, or from an `.ics` file. Its events appear between the TimeTree events, with the same choices for color,
  homepage and ICS feed, and a feed of their own. **Update now** fetches an address at once.
- A calendar that cannot be fetched keeps its last events; the settings show the reason.
- Backups include uploaded calendar files.

### Security

- A calendar address can hold a private key. It is stored encrypted, pages only show its host, and errors never
  contain it.

## [0.27.0] - 2026-11-06

Several TimeTree calendars at once.

### Added

- **Several calendars:** tick any of your TimeTree calendars in the settings. They are synced one after the other;
  a calendar that fails keeps its last events, and the error names it.
- Under **Calendars**, per calendar: a color for events without one of their own (TimeTree colors stay), whether
  the homepage shows it, and whether it is part of the ICS feed.
- **Show the calendar name at each event:** a small tag on the homepage tells where an event comes from.
- `/ics/<calendar>?token=…`: each calendar has a feed of its own with its own token, so sharing one reveals no
  other. **Generate new token** renews all of them.
- `/api/calendars` lists every calendar with its color.

### Changed

- `/ics` combines every calendar switched on for the feed, with each time zone once and unique event IDs. With one
  calendar it is the same file as before.

### Security

- The synced calendars are stored encrypted. The unencrypted `timetree.ics` from earlier versions is moved into the
  encrypted file on start and deleted.

## [0.26.0] - 2026-11-06

### Added

- **Upcoming days** in the settings: the homepage lists 3 to 14 days after today instead of always 7. Waste bins
  and the daily forecast follow it.

## [0.25.0] - 2026-11-06

One port instead of two. **If you use the Cloudflare tunnel, change it when you update** (see below).

### Changed

- **Breaking:** port 8081 is gone. The tunnel now points to port 8080, like the home network, and the app
  recognizes requests through Cloudflare by the headers Cloudflare adds. The shared areas apply to them as before.
  In Cloudflare Zero Trust, under *Networks → Tunnels → your tunnel → Public Hostname*, change the service from
  `localhost:8081` to `localhost:8080` (or from `daytree:8081` to `daytree:8080` for an external `cloudflared`).
  Until then, the public hostname answers with an error from Cloudflare; nothing becomes reachable that was not.
- The ICS feed is at `/ics`. `/calendar.ics` sends calendars there with their token, so subscriptions keep working.

### Removed

- The `PUBLIC_PORT` setting.

## [0.24.2] - 2026-11-06

### Changed

- Daytree runs on Python 3.15 instead of 3.12.

## [0.24.1] - 2026-11-02

### Fixed

- Browsers with their own dark mode no longer override the appearance setting. The pages now tell the browser
  which color schemes they have: both for Automatic, only the chosen one for Light or Dark.

## [0.24.0] - 2026-11-02

The settings can stay light or dark, whatever the device does.

### Added

- **Appearance** in the settings: automatic, light or dark. It applies to the settings, the padlock page and the
  setup window, and changes at once. The homepage keeps its dark glass look.

### Changed

- The setup window and the settings panel on the homepage are dark when the device or the setting is.

## [0.23.0] - 2026-11-02

Daytree can be installed without building it.

### Added

- A prebuilt image for amd64 and arm64 at `ghcr.io/storkakos/daytree`, published with every release as `x.y.z`, `x.y`
  and `latest`. `docker compose pull` gets it; `docker compose up -d --build` still builds from source.
- `DAYTREE_VERSION` in `.env` pins the prebuilt image to a version.

## [0.22.0] - 2026-11-02

The homepage can be installed as an app.

### Added

- A web app manifest for `/`: browsers offer to install the homepage, which then opens without the address bar.
  It needs HTTPS. `/kiosk` stays a plain page, and there is no offline mode.

## [0.21.0] - 2026-11-02

Daytree can be backed up and moved with one file.

### Added

- **Backup** in the settings: download the settings with all credentials, the tasks and the waste calendar as one
  file, encrypted with a password of its own. It does not need the key file.
- **Restore** checks the whole file before it replaces anything, and changes nothing if the password is wrong or the
  file is damaged.

## [0.20.0] - 2026-11-02

Daytree tells you when the calendar is out of date.

### Added

- The homepage shows a note such as *Last updated 3 days ago* after a failed sync, or once the last success is
  older than two sync intervals, and *No connection to Daytree* when it cannot reach the app.
- Notifications in the settings: an ntfy topic or a JSON webhook gets one message when syncing stops working and one
  when it works again. The address is stored encrypted, and a test message checks it.

## [0.19.0] - 2026-11-02

Daytree can send browsers to your HTTPS reverse proxy.

### Added

- `HTTPS_URL` in `.env`: the homepage and the settings move to that address, and writes and API tokens over plain
  HTTP are refused. `/kiosk`, `/ping` and the healthcheck stay on HTTP. The padlock cookie is `Secure` behind HTTPS.

## [0.18.0] - 2026-11-02

Automations can start a sync.

### Added

- `POST /api/sync` starts a sync without waiting for it. It always needs a read-write API token, also on the home
  network, and answers `409` while a sync is running.

## [0.17.0] - 2026-11-02

The API covers calendars and every task operation.

### Added

- `GET /api/calendars` lists the synced calendar, and `GET /api/calendars/<id>/events` returns its events for a date
  range of up to 366 days.
- `GET` and `PUT` for a single task under `/api/tasks/<id>`. `PATCH` can change the title too, and `POST` can create
  a task that is already done.

### Changed

- The task API answers 400 for a body that is not a JSON object or has a `done` that is not true or false.

## [0.16.0] - 2026-11-02

You choose exactly what the tunnel shares.

### Changed

- The tunnel settings offer checkboxes instead of three modes: ICS feed, homepage (read-only) and API, in any
  combination. Your previous choice is taken over.
- A shared homepage no longer makes `/api/status` public, since the homepage does not use it.

### Added

- The API can be shared through the tunnel. It then needs an API token for every request.

## [0.15.1] - 2026-11-02

The chosen option of a switch with several choices is easy to see again.

### Fixed

- In dark mode, the chosen option of controls such as *Read only* / *Read and write* or the clock style was hard to
  tell apart. It is now blue with white text in both modes.

## [0.15.0] - 2026-11-02

Apps and scripts can use the API with their own tokens.

### Added

- API tokens in the settings: give each one a name, choose read-only or read-write, and revoke them one by one.
  A token is shown once and sent as `Authorization: Bearer`. Writing to the API from outside the homepage needs one.

### Changed

- Warnings below the settings sections are red again.

## [0.14.0] - 2026-11-02

The settings can be locked with a password.

### Added

- A padlock for the settings. With `SETTINGS_LOCK=true`, the settings, **Sync now** and new photos need a password,
  which you set in the browser. It locks again after 30 minutes without use, and with **Lock now**.

## [0.13.0] - 2026-11-02

The bins move next to the days they belong to.

### Changed

- Waste bins moved from their own panel into Today and Next 7 days, at the right of each day.
- The weather forecast has no title any more, because it explains itself.

### Added

- A switch shows the bins one day earlier, on the day they have to be put out.

## [0.12.0] - 2026-11-01

Daytree now shows when the bins go out.

### Added

- A waste collection calendar: upload an ICS file, pick a color per collection and see small bins for the next 7 days.
  The file is stored encrypted, and changes reach open homepages without a reload.

## [0.11.0] - 2026-11-01

The homepage gets a weather forecast and becomes a self-updating screen.

### Changed

- Weather icons come from Bonjourr, look the same in every browser and have night versions.
- The photo credit moved to the top left. The settings icon moved to the top right and appears on mouse hover.

### Added

- The homepage takes over settings changed on another device within 30 seconds and reloads itself after an app update.
- `/kiosk` shows the homepage for a fixed screen: tasks are read-only and there is no access to the settings.
- The background photo can change after a custom number of minutes.
- A weather forecast above the day view, for the next 10 hours or 7 days. Choose it under Settings → Weather.

### Fixed

- In automatic language mode the homepage opens in the browser's language straight away, and pages are no longer stored by the browser.
- On phones the homepage now scrolls, follows the system font size and no longer hides tasks and events.
- The background photo no longer changes when the app restarts, and a new change interval applies to the current photo.
- The homepage stayed empty on older browsers (Chromium 56 and similar).
  Homepage and settings no longer depend on newer JavaScript and CSS features.

## [0.10.0] - 2026-11-01

The project is now called Daytree and has grown from a calendar export into a home calendar app.

### Added

- Kiosk homepage for TV, monitor and tablet, in landscape and portrait, with clock, today's agenda, the next
  7 days, tasks and reminders 30 minutes before an event.
- First-time setup popup that requires the TimeTree sign-in and calendar selection.
- Encrypted task storage, with a setting to show or hide tasks on the homepage.
- German user interface, with automatic language detection and a language setting.
- Settings for the time zone, 12 or 24 hour clock and date style.
- Daytree logo, favicon and home screen icon.
- Photo or color backgrounds with blur and brightness settings. Photos come from Lorem Picsum.
- Colored bullets on the homepage that match the TimeTree event colors.
- Greeting with your name, and current weather from Open-Meteo.
- Analog clock, seconds, clock size, font family, font size and font weight settings.
- Settings panel on the homepage that saves changes immediately and shows them live.
- About section in the settings, with project links and the version.

### Changed

- The project is now called Daytree. The Compose project, container and volumes were renamed; see the README to
  keep your data when you upgrade.
- The sync status and **Sync now** moved to the settings page, opened with the gear icon on the homepage.
- The read-only public dashboard is now the kiosk view without tasks and settings.
- The CSRF check now covers all state-changing requests.
- New design for the homepage and settings, inspired by Bonjourr.
- The license changed from MIT to GPL-3.0.

## [0.9.0] - 2026-11-01

First public beta. Tested end to end with a real TimeTree account, a Cloudflare tunnel, Outlook and Google Calendar.

### Added

- Scheduled export of one TimeTree calendar, from every 0.5 to 24 hours (default: 3 hours).
- Private ICS feed under a secret token URL, with token replacement.
- Web dashboard with sync status, upcoming events including recurrences, and a **Sync now** button.
- Settings menu for sign-in, calendar selection, sync interval, feed token and tunnel.
- Optional built-in Cloudflare tunnel with the exposure modes *Nothing*, *ICS file only* and *Dashboard (read-only) + ICS*.
- `/ping` health check for uptime monitors, available in every exposure mode.
- Encrypted settings, with the key stored on a separate volume.
- Host port and time zone configuration through `.env`.
- ICS repair for strict calendar clients: `VALUE=DATE` on all-day events, complete `VTIMEZONE` data,
  and the `CALSCALE`, `METHOD` and `X-WR-CALNAME` properties.
- Logging of ICS requests without the token.

### Known limitations

- Depends on an unofficial TimeTree web API, which can break or rate-limit without notice.
- Exports one calendar at a time, and only for accounts with an e-mail address and password.
- Subscribed calendars show all events in one color.
- Behavior after a Cloudflare tunnel token is revoked has not been tested.

[Unreleased]: https://github.com/storkakos/daytree/compare/v0.33.0...dev
[0.33.17]: https://github.com/storkakos/daytree/compare/v0.33.16...v0.33.17
[0.33.16]: https://github.com/storkakos/daytree/compare/v0.33.15...v0.33.16
[0.33.15]: https://github.com/storkakos/daytree/compare/v0.33.14...v0.33.15
[0.33.14]: https://github.com/storkakos/daytree/compare/v0.33.13...v0.33.14
[0.33.13]: https://github.com/storkakos/daytree/compare/v0.33.12...v0.33.13
[0.33.12]: https://github.com/storkakos/daytree/compare/v0.33.11...v0.33.12
[0.33.11]: https://github.com/storkakos/daytree/compare/v0.33.10...v0.33.11
[0.33.10]: https://github.com/storkakos/daytree/compare/v0.33.9...v0.33.10
[0.33.9]: https://github.com/storkakos/daytree/compare/v0.33.8...v0.33.9
[0.33.8]: https://github.com/storkakos/daytree/compare/v0.33.7...v0.33.8
[0.33.7]: https://github.com/storkakos/daytree/compare/v0.33.6...v0.33.7
[0.33.6]: https://github.com/storkakos/daytree/compare/v0.33.5...v0.33.6
[0.33.5]: https://github.com/storkakos/daytree/compare/v0.33.4...v0.33.5
[0.33.4]: https://github.com/storkakos/daytree/compare/v0.33.3...v0.33.4
[0.33.3]: https://github.com/storkakos/daytree/compare/v0.33.2...v0.33.3
[0.33.2]: https://github.com/storkakos/daytree/compare/v0.33.1...v0.33.2
[0.33.1]: https://github.com/storkakos/daytree/compare/v0.33.0...v0.33.1
[0.33.0]: https://github.com/storkakos/daytree/compare/v0.32.0...v0.33.0
[0.32.0]: https://github.com/storkakos/daytree/compare/v0.31.1...v0.32.0
[0.31.1]: https://github.com/storkakos/daytree/compare/v0.31.0...v0.31.1
[0.31.0]: https://github.com/storkakos/daytree/compare/v0.30.0...v0.31.0
[0.30.0]: https://github.com/storkakos/daytree/compare/v0.29.0...v0.30.0
[0.29.0]: https://github.com/storkakos/daytree/compare/v0.28.0...v0.29.0
[0.28.0]: https://github.com/storkakos/daytree/compare/v0.27.0...v0.28.0
[0.27.0]: https://github.com/storkakos/daytree/compare/v0.26.0...v0.27.0
[0.26.0]: https://github.com/storkakos/daytree/compare/v0.25.0...v0.26.0
[0.25.0]: https://github.com/storkakos/daytree/compare/v0.24.2...v0.25.0
[0.24.2]: https://github.com/storkakos/daytree/compare/v0.24.1...v0.24.2
[0.24.1]: https://github.com/storkakos/daytree/compare/v0.24.0...v0.24.1
[0.24.0]: https://github.com/storkakos/daytree/compare/v0.23.0...v0.24.0
[0.23.0]: https://github.com/storkakos/daytree/compare/v0.22.0...v0.23.0
[0.22.0]: https://github.com/storkakos/daytree/compare/v0.21.0...v0.22.0
[0.21.0]: https://github.com/storkakos/daytree/compare/v0.20.0...v0.21.0
[0.20.0]: https://github.com/storkakos/daytree/compare/v0.19.0...v0.20.0
[0.19.0]: https://github.com/storkakos/daytree/compare/v0.18.0...v0.19.0
[0.18.0]: https://github.com/storkakos/daytree/compare/v0.17.0...v0.18.0
[0.17.0]: https://github.com/storkakos/daytree/compare/v0.16.0...v0.17.0
[0.16.0]: https://github.com/storkakos/daytree/compare/v0.15.1...v0.16.0
[0.15.1]: https://github.com/storkakos/daytree/compare/v0.15.0...v0.15.1
[0.15.0]: https://github.com/storkakos/daytree/compare/v0.14.0...v0.15.0
[0.14.0]: https://github.com/storkakos/daytree/compare/v0.13.0...v0.14.0
[0.13.0]: https://github.com/storkakos/daytree/compare/v0.12.0...v0.13.0
[0.12.0]: https://github.com/storkakos/daytree/compare/v0.11.0...v0.12.0
[0.11.0]: https://github.com/storkakos/daytree/compare/v0.10.0...v0.11.0
[0.10.0]: https://github.com/storkakos/daytree/compare/v0.9.0...v0.10.0
[0.9.0]: https://github.com/storkakos/daytree/releases/tag/v0.9.0
