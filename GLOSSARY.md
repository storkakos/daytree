# Daytree

Daytree syncs calendars from TimeTree and other places. It shows them on a homepage and serves them as iCalendar feeds that Outlook can subscribe to.

## Language

### Calendars

**Calendar**:
One calendar Daytree syncs, can show on the homepage, and can serve in feeds. Each one has its own name, color, name tag and feed token.
_Avoid_: source

**TimeTree calendar**:
A Calendar exported from a TimeTree account.

**Uploaded calendar**:
A Calendar whose events come from an `.ics` file the owner uploaded.
_Avoid_: file calendar, file source

**Subscribed calendar**:
A Calendar fetched from a URL on its own interval.
_Avoid_: URL calendar, URL source

**TimeTree offer**:
The calendars a TimeTree account offered at the last sign-in. The owner picks some of them to become TimeTree calendars.
_Avoid_: available calendars, calendars (for this list)

**Name tag**:
A Calendar's name, shown on the homepage at each of its events.
_Avoid_: tag, label

### Feeds

**Combined feed**:
The one iCalendar feed that merges every Calendar with its feed switched on. It is protected by the main ICS token.
_Avoid_: ICS file, the feed

**Calendar feed**:
The iCalendar feed of a single Calendar, protected by that Calendar's own token so sharing it reveals no other Calendar.
_Avoid_: per-source feed

### Syncing

**Sync**:
The scheduled run that exports the TimeTree calendars, on the interval set in Settings.
_Avoid_: refresh, export (for the whole run)

**Fetch**:
Getting a Subscribed calendar's events from its URL, on that Calendar's own interval.
_Avoid_: sync (for a Subscribed calendar)

### Homepage

**Task**:
A to-do item shown on the homepage, with a title and a done flag.
_Avoid_: todo, reminder

**Waste calendar**:
The uploaded calendar of waste collection days. It shows bins by waste type and can remind the day before. It is not a Calendar: it never appears in feeds.
_Avoid_: waste source, bin calendar

**Background photo**:
The photo behind the homepage, fetched now and then and kept across restarts.
_Avoid_: wallpaper

**Weather**:
The current conditions and forecast for the owner's address, shown on the homepage.
