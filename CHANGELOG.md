# Changelog

Versions follow `MAJOR.MINOR.PATCH`. The major number only goes up for changes
that break an existing installation.

## 2.1.0

Cleanup that keeps its hands off the download client's folders, download loops
that are now noticed, and far less repetition in the lists and messages.

### Before you upgrade

* **Mount the two download folders separately** (`/downloads` for the finished
  ones, `/incomplete` for the rest), not their common parent. The template and
  the README show how.
* The database moves to schema 7. A backup is written before the upgrade, and
  every finding that is still open gets one new row on the first pass.

### Added

* **`file_scores_below_release`**: a file that scores lower than the release it
  came from, so that the same release is downloaded again and again as an
  upgrade. Reports only; a series gets one line per show and cause.
* **`size_penalty_loop`**: a profile format that penalises small files strongly
  enough to start such a loop. Reports only, nothing is changed.
* `grab_loop` also sees slow loops: the same release imported twice from
  different downloads within 90 days (setting).
* `unreadable_file` can *blocklist and search again*. By itself only after the
  file was reported several times (3 by default); by hand it asks first. The
  file is never deleted.

### Changed

* A finding that stays open is one row that counts, instead of a new row on
  every pass that acts on it.
* Notifications and summaries report files below their profile as one line per
  profile and reason.
* The profile builder no longer creates "under X GB" formats and no longer asks
  for minimum sizes. Those belong in the quality definitions of Radarr and
  Sonarr.
* Empty folders wait 6 hours before they count as debris (was 2).
* Files a transcoder is still writing (`-TdarrCacheFile-`) are ignored, and a
  folder holding one is never deleted.
* A pass reads only the recent history of SABnzbd; the whole history is read
  when there is something to delete. Passes are also quicker on large
  libraries.
* `certifi` 2026.10.18 and `opentelemetry-api` 1.45.2.

### Fixed

* **Cleanup could delete the download client's own empty folders** when their
  parent was mounted. SABnzbd is now asked for its folders, and they are
  protected both when found and when deleted.
* Clearing a download client entry, which also removes its files, matched any
  entry whose name merely contained the title ("Saw" took "Saw II" with it).
* Blocklisting from the history could hit another release for the same reason.
* An unpack folder was judged, and could be deleted, while SABnzbd was not
  answering or had taken the job up again.
* Cleanup went on when the queue of Radarr or Sonarr could not be read.
* The backup taken before a database upgrade could miss the latest changes.

## 2.0.0

A new interface, a profile builder that says how much room it will take, and
connections that hold up behind a proxy, on a self-signed certificate and on
every supported version of every service.

### Before you upgrade

* **A service whose address you change needs its API key entered again.** The
  stored key is only ever sent to the address it was entered for. The same holds
  for ntfy, Gotify and webhook secrets.
* **Changes sent from another web page are refused.** The interface itself is
  unaffected; a script that posts to the API from a page on another origin is
  not. `/api/event`, where the services send their webhooks, is exempt.
* The database moves to schema 6. A backup is written before the upgrade.

### Added

* **A new interface.** The pages are regrouped around what you come to do.
  *Home* says in one sentence whether anything needs you. *To do* holds every
  finding waiting for a decision, with the recommended action as the first
  button and the service's own words under a stuck download. *Activity* shows
  what was done, the full log and the numbers per day. *Library* shows how full
  each disk is and when it will be full. *Profiles* offers ready profiles with
  their price on the disk, a builder with per-resolution sources and sizes, and
  moving titles between profiles with a preview first. *Settings* has six tabs,
  including the summary preview with "send now" and backup and restore with a
  preview of every change. Anything that deletes asks in a proper dialog; every
  button shows it is working and reports back in plain words; status is only
  refreshed while the tab is visible. On a phone, navigation moves to a bar
  along the bottom. Old bookmarks still work.
* **Ready profiles.** Ten presets: for films 720p compact, 1080p space-saving,
  1080p balanced, 1080p high quality, 2160p HDR and 2160p archive; for series
  720p, 1080p and 2160p HDR; and Anime 1080p. Each is combined with your
  languages and opens in the full form as a starting point. Series stop
  upgrading at the WEB-DL: fetching every season again when the Blu-ray comes
  out costs the room once more.
* **One resolution on its own.** Sources and a size window per resolution, a
  codec that is required rather than preferred, and a source to stop upgrading
  at.
* **How much room a profile will take.** Per film, per episode and for the
  whole library: what is there now, what it will be, which files would be
  replaced, and whether it fits. Measured on your own files wherever there are
  any, because the services' size settings say nothing until somebody sets
  them — at their defaults a two-hour WEB-DL is "233 GB". Every number says what
  it rests on.
* **Storage outlook.** Root folders per disk (Radarr and Sonarr on one pool
  count once), library size by resolution and quality, the largest titles, and
  growth over the last 90 days from the services' own history. From that: when
  the disk is full, or that the history is too short to say. Measured on a live
  server: each service alone said six months; together it is under three.
* **Moving titles to another profile**, with a preview of what would be
  replaced and the size impact. Nothing is searched.
* **`stray_files`: files in a title folder that the service does not account
  for** — archive parts, the remains of an unpack, sample videos, other videos.
  Measured on a live library of about five hundred films: ten folders, ninety
  gigabytes, one of them holding another film's complete archive set. Report
  only; subtitles, artwork, .nfo files and Plex/Jellyfin extras are left alone.
* **Insights**: per day findings, automatic and manual actions, failures and
  space freed; the busiest rules; how long problems stay open; every safety
  pause.
* **A summary, if you want one.** Daily or weekly, at an hour you choose,
  through every notification connection: what was fixed and how much space that
  freed, what is waiting, what failed, and whether automatic actions were
  paused. Off by default; nothing is sent when there is nothing to say.
* **Backup and restore** of settings, rules, services and notifications, without
  API keys unless asked for. A restore shows what it would change first, never
  deletes, and skips what it cannot use.
* **Accept a self-signed certificate**, per service, off by default.
* Supported and tested: Radarr 4–6, Sonarr 3–4, Prowlarr 1–2, SABnzbd 3–5.

### Changed

* **Existing profiles** show their loop risk, how many titles use them, their
  size on disk and their expected size.
* **A pass reads each list once**: fast pass 29 → 23 requests, deep pass
  51 → 43, measured against a live installation.
* **Long lists are read in full**: queue, blocklist and wanted lists were read
  as a single page, so the stale-blocklist rule never saw an entry past the
  500th.
* Reads are retried on a dropped connection or a gateway error, anything is
  retried while a service is still starting, and timeouts are never retried.
* Every action records what came of it and how much space it gave back; actions
  and safety pauses are kept for 90 days.
* Every dependency is pinned and audited in CI; the image carries plain uvicorn
  and no pip.
* Internally, the web application is one router per area, the action handlers
  live in a module of their own, and the interface is a set of small modules
  without a build step. No change to the API.

### Fixed

* **A button on a queue finding did nothing an hour later.** Radarr 6 hands out
  a new id for the same queue entry over time — measured: an entry blocked for
  two days was found under one id and listed under another when its button was
  pressed, and the removal was answered with "not found". Entries are now found
  again by their download, and one that has really left the queue is reported as
  gone rather than as a failure.
* **`detached_folder` named the wrong cause.** Almost always the container's
  download path is mapped to a different host folder than the service's — found
  that way on a live server, where every download-folder rule had been looking
  at an empty folder. The finding now says so and what to change.
* Redirects are followed only for reads on the same host: the API key was sent
  wherever a redirect pointed, and a command answered with a redirect was sent
  again as a read.
* A login page or reverse proxy in front of a service is named as such, not
  reported as "did not answer with JSON".
* On Sonarr 3 a missing custom-format endpoint stopped every rule; on Radarr 4
  the missing and cutoff checks found nothing; SABnzbd 5's wrong-key answer was
  reported as "403".
* Sign-in throttling could be sidestepped with a forged forwarding header; it
  now also counts per account. New setting `FORWARDED_ALLOW_IPS`.
* Tokens and keys no longer reach the log, including the uvicorn access log and
  tracebacks. The database is readable by its owner only.
* Discord embeds stay within Discord's limits and release names no longer turn
  into formatting; long Telegram and Pushover messages are cut between lines
  rather than inside a tag; ntfy stays under its 4 KB limit; a short rate limit
  is waited out once; a failed test shows the provider's own reason.
* A schema upgrade interrupted halfway no longer loses the rest of its columns.
  Tested against a real 1.6.0 database: every row of every table survives, and
  the backup written before the upgrade is identical to the original file.
* The safety limits now also apply to rules set to "as suggested". The
  stuck-download rules, which are set to it out of the box, were counted under
  that name rather than as the action carried out, so neither the discard
  limit nor the re-grab guard saw them.
* A stuck SABnzbd job that Radarr or Sonarr tracks is also found again by its
  download when its button is pressed later.
* A restore without keys no longer carries a stored API key to a service whose
  address the backup changed; that service is skipped and named.
* Insights counted the first hour of a day towards the day before once the
  clocks had changed; days are now counted in `TZ`.
* The summary includes findings from before its period that were dealt with by
  hand during it.

## 1.6.0

Three things: nothing that acts by itself can run away, no download sits stuck
without somebody hearing about it, and whatever is not certain enough to be done
unasked is one press away.

### Added

* **Safety limits: no automatic action can run away.** Measured live: an
  episode was blocklisted and searched for, the service grabbed another copy
  within seconds, the same rule flagged that one too — eight rounds in four
  minutes, each recorded as a failure although it had happened. Every automatic
  action, whichever rule asks for it, now has to pass three limits: the same
  title at most 3 times in 24 hours across all rules; a title that a rule flags
  again right after throwing it out is left for a person; and more than 60
  automatic actions an hour, or 30 that throw something away, pause them all
  until somebody presses *Resume automatic actions*. The pause survives a
  restart, is announced on every notification connection whatever its filters,
  and is shown on every page. Buttons are never blocked, but count towards the
  per-title limit. The numbers are under *Settings → Safety limits*.
* **No download sits stuck unnoticed.** Two new rules, `stuck_in_queue` and
  `stuck_in_downloader`, catch every state a download can be stuck in: imports
  that are blocked or pending — including Radarr's *"matched to movie by ID.
  Manual Import required"*, which nothing reported when the release name did not
  fit the film — failed downloads, jobs SABnzbd paused because they are
  encrypted or carry an unwanted file, post-processing that never finishes, and
  jobs that failed or finished without the service that grabbed them noticing.
  Each finding carries the service's own words and the fix they call for. The
  new action *Do what the finding suggests* carries that fix out only when the
  outcome is certain; everything else is offered as a button. New setting: *A
  download counts as stuck after* (3 hours).
* **Every open finding is one press from resolved.** What was found and not
  dealt with by itself waits under *Findings → Waiting for you*, one card each:
  what was found, why nothing happened, and what is recommended, as the first
  button. Everything else the rule can do sits beside it; what cannot be undone
  is marked and asks first. **Dismiss** hides a finding until it changes.
* **The overview says what is waiting for you,** rule by rule, with one button
  that does what is recommended for all of them. Anything that would delete is
  left out and keeps its own button.

### Changed

* An action counts when it was attempted, not when it succeeded.
* A season pack is thrown out once, not once per episode.
* A burst of webhooks is one pass now and one after the gap; the last event of
  a burst used to be dropped.
* `manual_import` understands Sonarr's wording and alternate titles;
  `not_an_upgrade` also catches entries marked as blocked.
* The batch button applies each finding's own recommendation and leaves out a
  finding when what it would do deletes, rather than when its rule merely could.
* A design pass over the whole interface: one set of colour and spacing tokens,
  buttons that show they are working, proper empty and loading states, tables
  that become cards on a phone, long release names that wrap.

### Fixed

* Profiles built here counted every English WEB-DL as German: the bare `DL` of
  German dual-language releases also matched the `DL` of `WEB-DL`.
* Profiles set their language to "Original" when a service offered no "Any" —
  the film's own language, which refuses German dubs.
* Asking for WEB-DL without WEBRip let WEBRip in.
* A profile made by hand was overwritten when its name was typed into the
  builder. The builder now refuses instead.
* Profiles written to Sonarr no longer refuse box sets: a pack of every season
  is how a finished series is fetched. Films called *The Collection* or
  *… Anthology* are no longer refused as box sets.
* Source and quality modifier conditions never matched when a download was
  scored again, and negated ones always did. A group condition was matched
  against the whole name when a release had no group.
* `collection_pack` took every release of a film with a colon in its title for
  a box set.
* Matching an orphaned file failed on accents, apostrophes and titles that are
  numbers.
* `indexer_ranking` reported indexers at the same priority as out of order.
* `missing_audio_language` reported almost every German file: Radarr writes
  `ger/eng`, the setting says "German". Languages are now compared as languages.
* `unreadable_file` would report the whole library when media analysis is off.
* `season_gaps`, `series_incomplete`, `missing_audio_language` and
  `below_profile` searched on every full pass forever.

## 1.5.0

Everything in this release was found by reading five days of a real store and a
real Radarr and Sonarr history, not by reading the code. Most of it is about one
thing: nothing should happen twice for no reason.

### Added

* **`profile_loop`: a quality profile that makes the service fetch the same
  thing forever.** Six of seven profiles on a live library said *keep upgrading
  until a file scores 520000*; the best German release those indexers carried
  scored 381600, and not one of 224 grabs reached the target. Every file was
  permanently "not good enough yet", and one episode was fetched eleven times in
  an hour. The rule measures the target against the grabs the service actually
  made, and its default action sets *upgrade until custom format score* to zero.
  Scores still pick the best release on offer; resolution upgrades still
  happen. When a profile manager such as Profilarr sets the value back, the
  rule does not fight it — it says where the value has to be changed instead.
  A cutoff on a disallowed quality is caught as well; a floor nothing can reach
  is reported and left to a person.

### Changed

* **A failed action is not retried on the next pass.** The same import failed
  ninety-six times in a row, once a minute. The wait now starts at an hour and
  doubles with each failure, up to a day.
* **Searches only count when they are spread out.** Seventy-one "searches"
  inside forty-five seconds were enough to declare that nothing better existed.
  Two tries now have to be twelve hours apart to count as two, and verdicts
  drawn from rows written before this are taken back.
* **Profiles built here never upgrade on score.** The target is zero, not the
  floor: a file can score less after import than its release did before it.
* **Only titles that are out are missing.** Films still in cinemas and
  episodes that have not aired were reported and searched for.

### Fixed

* Sonarr's file list takes one series per request. A comma separated list is
  answered with 400, so the series library rules never saw an episode file.
* An import into Sonarr sent Radarr's description of the file (`webdl` where
  Sonarr expects `web`) and was answered with a 500. The service that imports
  is now asked what it makes of the file.
* An episode called *1912* was read as the release year and blocklisted, eight
  times. Only the part of the name in front of the episode marker is read.
* A queue entry that left between being found and being acted on — imported,
  or removed by somebody — was recorded as a failure.
* `cutoff_unmet` on Radarr said "on disk as ?"; the quality is now read from the
  movie list. A cutoff that is a group is named by the qualities in it.

## 1.4.0

### Added

* **`collection_pack`: a box set, when one film was asked for.** Switched on
  and acting by default, on every fast pass rather than only the full one,
  because the point is to stop it before the download arrives.

  The case it was written for:

  ```
  Transformers.2007-2018.COMPLETE.UHD.BluRay.2160p.TrueHD.Atmos.7.1.HEVC-GRP
  ```

  asked for as *Transformers* (2007). Sixty-eight gigabytes, of which one film
  is wanted. Radarr cannot import such a thing — it fetches the lot and then
  fails, or takes the wrong one — and **nothing caught it.** The year check
  cannot: 2007 is in the name and 2007 is the right year, so as far as it is
  concerned the release agrees with the film. The title check cannot either,
  because the name does start with the title; it simply carries on and names
  four more.

  Four signals, each close to conclusive on its own, each measured **against
  the film's own title**: a span of years, a word that means more than one
  film, a numbered range, and several separate years. One is enough to say so;
  the confidence rises with each, and the action only fires above 80 % — a
  figure the rule ships with rather than leaving at zero, because it throws a
  download away.

  Half the work is in what it must *not* catch, and there are tests for every
  one of them: *Blade Runner 2049 (2017)* is not a span, *1917* and *2012* are
  not lists of years, a film actually called *The Collection* is not a
  collection, `7.1` and `DDP5.1` are not ranges, `2007-06-12` is a date, and
  "COMPLETE UHD BLURAY" on a single disc means nothing was left out of that one
  film.

* **Profiles refuse box sets too**, so one is never grabbed in the first place.
  On by default. The custom format is deliberately narrower than the rule: it
  sees the release name and nothing else, so it sticks to the markers that
  cannot be anything but a box, while the rule — which knows which film was
  asked for — can take the title out of the name before judging it.

* **A rule can ship with a condition already set.** Most want nothing, which is
  why this is rare. A rule whose default action throws a download away is the
  exception: leaving its confidence at zero until somebody thinks to raise it
  is the wrong way round. A condition somebody has set, including back to zero,
  is never overwritten by a later build.

## 1.3.0

### Added

* **Deal with everything at once.** A button above the findings list applies
  each finding's own action to all of them — and to exactly what is in the list
  as it is filtered right now, so narrowing to one rule and pressing it means
  that rule and nothing else. Anything that deletes is left out; those keep
  their own button, because a single press that removes forty folders is not a
  convenience.

  The services are contacted once for the whole batch rather than once per
  finding, and a batch does not wait on each search: one search is worth twenty
  seconds of somebody's attention, forty is not, and what came of them shows up
  in the list on the next pass either way.

* **It works out when there is simply nothing better out there.** A title that
  is below its cutoff, or missing, was reported on every pass for ever — and
  searched for again on every pass, at the cost of an indexer query each time,
  even when the answer had been the same for months.

  Nothing has to tell it whether a search helped. The next full pass answers
  that for free: a title that was searched for last time and is *still* on the
  list is one the search did not help. After a few of those the conclusion is
  drawn — **there is no better copy out there** — and the finding says so
  instead: "on disk as HDTV-720p; three searches since 4 March have turned up
  nothing better, this is probably the best copy there is". It stops being
  searched for by itself. It is still reported, the button still works, and the
  verdict is forgotten after six months, because the world gets new releases.

* **A great deal more to ask of a video profile.** It was six questions; it is
  now closer to fifteen, and they are the ones that actually decide what lands:

  * **Where it came from** — HDTV, WEBRip, WEB-DL, Blu-ray, Remux, picked
    separately from the resolution. A disc rip and a broadcast capture at 1080p
    are both "1080p" and are not the same thing. The order is the preference,
    and the ladder itself is narrowed to what was asked for.
  * **Colour** — HDR, or Dolby Vision. Asking for Dolby Vision also **refuses
    it when there is no HDR10 layer underneath**, because such a file plays
    washed out and green on a television that does not speak Dolby Vision, and
    it looks like the best release in the list right up until it plays.
  * **Release groups** — two tiers of groups with a reputation for getting the
    encode right, scored accordingly.
  * **Surround** over stereo, **repacks and propers** over the release they
    fix, an **edition** where more than one cut exists, and a **streaming
    service** where you have a preference.
  * **Refusals** for burned-in subtitles and for names that have been scrambled
    or stripped of the group that made them.

* **A refusal cannot be outvoted.** With enough preferences switched on, a
  camera recording with the right language, the right sound and a well-regarded
  group on it could collect more in bonuses than a fixed penalty took away, and
  be grabbed on merit. The penalty is now worked out from the bonuses each
  profile actually hands out, so one unwanted marker always puts a release
  below the floor — and `check` refuses to write a profile where that is not
  true.

## 1.2.0

### Added

* **Video profiles.** A quality profile is the thing that decides what gets
  fetched, and building one by hand means a ladder of qualities plus a pile of
  custom formats with numbers on them that have to agree with each other. This
  asks six questions instead — which resolutions, how good the sound, which
  languages and whether they are compulsory, which codec, what size, may a file
  be replaced — and writes the profile and every format behind it into Radarr
  and Sonarr.

  Beside the form is the whole plan: every format it will create, what each one
  is worth, and why it is there. Nothing is written until you say so.

  **It cannot cause a download loop, and that is a property rather than a
  hope.** A loop happens when the service believes the file it has is worse
  than something it can go and fetch, and is wrong about that — so it fetches
  the same release again, and again. One setting decides whether that is
  possible: *upgrade until custom format score*. Published profiles set it to
  ten or fifty thousand so that the best available is always chased, which
  works right up until a file scores lower after import than its release scored
  before it. Here it is set to the same number a release had to clear to be
  grabbed at all: a file that was good enough to fetch is good enough to keep.
  Resolution upgrades still happen, because a ladder is finite and ordered. On
  top of that a replacement has to be a *meaningful* improvement, so two
  near-identical releases cannot take turns, and a profile that could never be
  satisfied — a cutoff on a quality that is switched off, a floor no release
  could reach — is refused rather than written.

  **The language is asked for with a custom format, not with the profile's
  language setting.** That is not a style choice. Before the import the service
  reads the language out of the release *name*, and the German marker `.DL.`
  (German plus the original audio) is not one its parser knows — so a profile
  that demands German throws away most of the German releases it was set up to
  find. A custom format sees the whole name, including `German DL`, `GerDub`,
  `[DE+EN]` and the bare `DL` that the majority of them actually carry.

  Everything it writes is named after this program, so saving twice changes the
  same profile instead of leaving a second one behind — and a format somebody
  made by hand is never touched.

## 1.1.2

### Added

* **Every finding can be acted on from the page it is reported on.** A finding
  that only reports is a finding you have to go and act on somewhere else,
  having first worked out which program and which screen — and by then you have
  lost the thread. The rule already knows what it is allowed to do, so that is
  now one button away: the action it would take by itself, with the rest behind
  a short list next to it. An action that removes something is marked as such
  and asks first.
* **A search says what it found.** "A search was started" is not the answer
  anybody wants. The button waits for the service to finish asking its
  indexers — which takes seconds — and then reports what was grabbed and from
  where, or that there was nothing out there.
* Pressing a button is not subject to the dry run. That switch guards changes
  nobody asked for; a button is the opposite, and one that quietly does nothing
  because of a setting on another page would be worse than no button at all.
  What it does obey is the rule's own list of permitted actions.

### Fixed

* **A queue finding could not be acted on after the run that produced it.** The
  queue id was never written down, so the row that survived the run had nothing
  for an action to remove.
* The reason a finding was held back is cleared once it has been dealt with. It
  said "not acted on: too young", and it had by then been acted on.

## 1.1.1

### Added

* **The setup assistant stops asking.** Its button sat in the top bar of every
  page, for good, offering to redo something nobody redoes. Once the setup has
  been run through it moves to the bottom of the settings page, where you go
  looking for it on the rare occasion you want it.
* **A finding that was held back now says why.** A rule can be told to wait for
  an age, to leave anything over a size alone, or to act only above a
  confidence. When one of those stops it, the reason has been recorded since
  the day conditions were added — and shown to nobody. A rule waiting out its
  own age limit looked exactly like a rule that had done nothing.
* **Severity is written out, not only coloured.** It was a three pixel stripe
  down the left edge of a finding and nothing else, which is no difference at
  all to a fair number of people.
* **A severity filter on the findings page**, beside the rule filter.
* **Five more rules, and Sonarr stops being a second-class citizen.** The
  library rules that read a file — missing audio language, unreadable file,
  below the profile — used to say "Radarr only". That was never a statement
  about the question; a series file lacks a language, fails to read and falls
  below a profile exactly the way a film does. It was a statement about this
  program, which only knew how to find a movie's file. It knows how to find a
  series' files now, and says so.
* **`premature_grab`.** A release for something that is not out yet. There is
  no honest copy of a film three weeks from its cinema date and no honest copy
  of an episode that has not aired; what turns up under those names is a
  re-encode of a trailer or a different film with the right name on it.
  Reporting by default, with a day of grace, because release dates carry no
  time zone.
* **`cutoff_unmet`.** There is a file, but it is below the quality the profile
  asks for. The services keep this list and will act on it when asked — the
  problem is that nobody asks. A cutoff that is never met is invisible: the
  title looks complete in every view and it plays.
* **`season_gaps`** *(Sonarr)*. A season that is *partly* there, which is a
  different thing from one nobody has started: eight of ten episodes means a
  season pack that imported partly, or two episodes that failed months ago and
  were never noticed. Costs no extra request — the counts arrive with the
  series list. Its search asks for the missing episodes rather than the whole
  season, so filling two holes does not make Sonarr query every indexer for
  every episode it already has.
* **`series_incomplete`** *(Sonarr)*. A series that has finished airing and is
  still missing episodes. A running series missing last week is waiting for an
  indexer to catch up; one that ended four years ago is missing them for good.
* **`stale_blocklist`.** The blocklist is permanent and nothing ever reviews
  it. A release refused months ago because it failed to unpack once is still
  refused today, and if it was the only copy anyone had, the title simply never
  comes. Raised only where the title is still missing, with a new action —
  **take off the blocklist and search again** — because removing the entry on
  its own changes nothing.

### Changed

* **The result of an action is translated.** It used to be a sentence, built
  where the action ran and stored as written, so the German interface read
  "blocklisted, new search started" in English — on the one line that says what
  actually happened to somebody's files. Results now travel as a key and are
  rendered when they are read, including for rows written months ago. The
  English wording is kept in the store as well, because that column is queried
  for the dry run and failure markers and those queries are not localised.
* **One definition of "this really happened".** There were three copies of it —
  in the store's counting, in the notification filter and in the interface —
  and they did not agree about `FAILED:`.
* The history is fetched once per connection per run instead of once per
  question. Blocklisting ten orphaned files asked for the same five hundred
  rows ten times, and a deep pass asked every service for them twice.

### Fixed

* **No switch on the settings or rules page could be switched.** What you see
  is drawn by the element beside the checkbox, because the checkbox itself is
  zero pixels wide — and that element was not a control, so clicking it landed
  on nothing. On the rules page the switch could not be moved at all; in the
  settings it answered only if you happened to hit the few words of text above
  it. That is why the dry run could not be turned off anywhere except in the
  setup assistant. Every switch is now a label pointing at its own control, on
  both halves.
* **The version ran out of the sidebar and across the page behind it.** A
  container built from a branch rather than a tag reports itself as `main-`
  followed by a forty character commit hash. The number now comes from the
  source, in one place; the build identity moved to the tooltip, where its
  length costs nothing.
* **An update did not reach the browser.** The script and the stylesheet were
  linked without a version, so a browser that had been here before kept the
  interface it already had — the container restarts, the API changes, and the
  page in front of you is still last month's, running against it. The links
  now carry the version, so each release is fetched exactly once.
* **Sonarr said "?" where the title and the quality belong.** Both "what is
  missing" and "what is below the cutoff" are answered with bare episodes: a
  season number, an episode number and ids. The series and the file that is
  already there are sent only when asked for, and nothing asked.
* **Twenty episodes of one season were twenty findings.** One gap is one
  thing that went wrong. Reported one by one they filled the page with
  identical sentences and buried everything else; they are now one line per
  season, naming the episodes in it.
* **"Below the quality the profile asks for" named neither quality.** Both
  ends are named now: what is on disk, and the quality the profile stops
  upgrading at — with the profile's own name, so there is something to decide
  from.
* **Several messages at once showed as one.** The strip they appear in had no
  styling of its own, so every message was positioned at the same fixed corner
  and landed exactly on top of the one before it. A run reporting three errors
  showed the third.
* **The sidebar could not be scrolled on a short window.** A flex child does
  not shrink below its content unless it is told to, so on a laptop at 125 %
  or a phone turned sideways the list grew past the bottom of the screen and
  took the sign-out button with it.
* **Full height was measured against the wrong thing on a phone.** A phone's
  toolbars slide in and out, and `100vh` is the height without them — so a
  full-height element was taller than the visible area and its last row sat
  under the address bar.
* **The back button left the application.** Views replaced each other in the
  address bar instead of stacking, so going back from the fourth page left the
  site altogether. An address pasted into the bar of a page that was already
  open did nothing at all.
* **Tab escaped the setup dialog** into the page behind it, where every control
  is hidden from the eye but not from the keyboard, with no way back except the
  mouse. The dialog also takes the focus when it opens and returns it when it
  closes.
* **"open" appeared where a name belongs.** With the login switched off the
  server answers with a stand-in account by that name; printed in the sidebar
  it read as though somebody were signed in under it, untranslated in both
  languages.
* A table that continues past the edge of the screen now says so.
* The filters on the findings page were given their widths in the markup,
  which a narrow screen cannot argue with: two filters side by side came out
  different lengths for no visible reason.
* **A stalled download was never reported on an install with more than one
  service.** The rule that measures whether a download is still moving keeps
  its measurements in the store, and once per service it dropped every entry it
  did not recognise. With two services they took turns deleting each other's
  rows, so nothing survived to a second pass and nothing could ever be measured
  as standing still. Measurements now belong to the connection that made them.
* **An action could be carried out against the wrong instance.** Two Radarr
  instances are the same *kind* and share nothing else: queue id 41 names one
  download in the first and a different one — or none — in the second. Findings
  now come back to the instance that produced them.
* **Sonarr: a missing episode was searched for as if it were a series.** Sonarr
  answers the "what is missing" question with episodes, where `id` is the
  episode; that id was passed to a series search. Missing episodes now carry
  their series, and the search asks for exactly the episodes that are missing
  rather than re-searching the whole series.
* **Sonarr: importing a file reported success and imported nothing.** Sonarr
  imports episodes, not series. A file handed over with only a series id is
  accepted and then quietly does nothing, so the action claimed success on
  every run while the file stayed where it was. The episodes now travel with
  the import.
* **The free space rule could switch itself off.** The services answer the disk
  question per mount, and a mount is usually a shorter path than the library
  folder on it — often just `/`. Comparing the two for equality discarded every
  row on such an install. Mounts and root folders are now matched by
  containment, and when nothing matches at all everything is reported rather
  than nothing.
* **Blocklisting a release that had left the queue often did nothing.** The
  recorded release name and the folder on disk shorten each other in either
  direction, and only one of the two directions was tested.
* **A deleted file could claim an orphaned folder.** History entries were
  searched for a matching name without regard to what kind of event they were,
  and a row about a deleted or renamed file carries a path rather than a
  release name.
* **Sonarr: searching for several series searched for one.** Sonarr's series
  search takes a single series; the remaining ids were dropped without a word.
* **Failed actions were counted as fixes.** The badge and the tiles counted
  anything with a result, including `FAILED:`.
* **An indexer whose grabs all scored zero looked like it had no history.** A
  score of zero is a measurement, not a missing one. It was excluded from the
  quality benchmark and additionally told it had too little data to judge.
* The download percentage in the queue view could read below zero while a
  repair was running.
* **The year check condemned episodes of any series running longer than a
  year.** A series is not *from* a year the way a film is — it runs. An episode
  of a show that started in 2015 carries this year's date, and daily
  programmes are named by date outright: `Show.Name.2024.03.04.1080p.WEB`. Held
  against the year the series is filed under, every one of those read as a
  different programme — and that rule blocklists and searches again by default,
  so good episodes were thrown away as fast as they arrived. The whole
  broadcast span is accepted now, left open at the top unless the service says
  the series has ended *and* says when it last aired.
* **`manual_import` could never fire for a series.** It demanded that the
  release state a year, which is how a film identifies itself. An episode
  states an episode instead, so every one of them sat waiting for somebody to
  press the button by hand.

## 1.1.0

### Added

* **An action per rule, instead of a switch.** Every rule now declares what it
  is allowed to do and you pick from that: report only, remove from the queue,
  blocklist, blocklist and search again, import, import and clean up, search,
  read the file again, delete, acknowledge a warning, remove an entry, resume.
* **Conditions.** A rule can be told to wait a minimum age, to leave anything
  over a size alone, or to act only above a confidence. A finding that fails a
  condition is still reported, with the reason recorded next to it. A rule only
  offers the conditions its own findings can answer.
* **Five more notification channels.** Telegram, Discord, ntfy, Gotify and a
  plain webhook, alongside Pushover. Each connection filters for itself by
  severity, rule, category or "only what was changed", so several can run side
  by side without either becoming noise.
* **A setup assistant**, opening by itself on a fresh install: services with a
  connection test each, paths, the callback address, notifications, and a dry
  run to finish on.
* **`api_changes` rule.** The services mark parts of their API as replaced
  before removing them. That notice is now surfaced as an ordinary finding,
  months before anything stops working.
* **Permissions are explained.** The paths page works out which rules are set
  to remove files and asks for write access only where that matters, naming the
  rules.
* **`ca_profile.xml`**, required for a Community Applications submission.

### Changed

* **A fresh install starts in dry run.** Two rules delete by default and nobody
  installing for the first time has agreed to that yet. Everything is found and
  reported, nothing is touched, until the switch is turned off deliberately. An
  existing installation keeps whatever it was set to.
* **The year check was rebuilt.** It was a subtraction, and wrong both ways. A
  title that is itself a number supplied its own year, so
  `1917.German.DL.1080p` — which states no release year at all — was compared
  against 2019; the same for `2012`, `Blade Runner 2049` and a resolution
  written out as `1920x1080`. In the other direction it rejected legitimate
  differences: a festival premiere one year and cinemas the next, a limited
  December run with a March disc, a home release a year ahead of the Western
  one. It now discounts numbers belonging to the title and accepts the premiere
  year and the release dates the service already holds, reporting a confidence
  so a near miss and a twenty year gap can be treated differently.
* Acting is dispatched on the chosen action rather than the rule name, so four
  queue rules share one blocklist implementation instead of four copies.
* Searching the rules list no longer refetches from the server on every
  keystroke.

### Fixed

* **Health webhooks never arrived.** The setting is called `onHealthIssue` but
  the value sent on the wire is `Health`, and the receiver matched the setting
  name.
* **Registering a webhook could fail at startup.** The services send a test
  call to the address before storing it, which nothing answers while this
  container is still coming up. The save is now forced.
* The remaining size of a queue entry is read under both its current and its
  announced future spelling, so the stalled rule survives that rename.
* The download client status call no longer asks for the dashboard, which was
  resolving public addresses and doing a DNS lookup on every pass.
* History events are matched by name rather than by numbers that mean
  different things in each application.
* A service that answers "still starting up" is asked again instead of being
  reported as an outage.

---

## 1.0.0

First public release.

### Features

* **26 rules across six categories** — queue, import, library, download client,
  indexers and system. Each one switches independently between *check* and
  *fix*, with a global dry run that stops every change.
* **Three ways of working at once**: webhooks for a reaction within seconds, a
  short schedule for the queue, a deep pass for the library and the indexers.
* **Re-scoring of waiting downloads** against the profile rules that apply
  today. A release is scored only once, when it is grabbed; change a profile
  afterwards and a download already in flight runs to nothing.
* **Matching of orphaned files** through the grab history first and name
  matching second, comparing against every alternate title.
* **Indexer rating** from yield, quality of the grabs, reliability and speed —
  read only, never changed.
* **Authentication.** The first start creates an account; after that the
  interface is protected. PBKDF2-HMAC-SHA256 with 600,000 rounds, sessions
  stored only as a digest, failed sign-ins throttled with a growing delay. Can
  be disabled with `AUTH=off` when something in front already handles it.
* **English and German interface**, following the browser by default. Findings
  recorded months ago are re-rendered in whichever language is active, because
  the store keeps the message key and its parameters rather than a finished
  sentence.
* **Seven dark themes** and three density settings. There is deliberately no
  light theme.
* **Everything configurable in the interface** — schedule, paths, thresholds,
  cleanup, indexers, notifications, appearance and maintenance — with an
  explanation for every value and server side validation.
* **Configurable paths** for finished and incomplete downloads, movies and
  series. The overview shows whether those paths actually exist inside the
  container, which is the single most common setup mistake.
* **Reverse proxy support**: `BASE_URL` for sub paths, `X-Forwarded-Proto` and
  `X-Forwarded-For` honoured.
* **PUID, PGID and UMASK** are applied. Only `/config` is taken over —
  never the mounted media folders.
* **Schema versioning.** The version lives in `PRAGMA user_version`, migrations
  run exactly once at startup, and a backup of the file is written before
  anything changes. A store written by a pre-release build is adopted along with
  its settings, services and history.
* **A dedicated liveness endpoint** at `/api/alive` that makes no outbound call
  at all.
* **503 tests**, including end to end calls through the whole stack and a
  check that every shipped language is complete — a forgotten translation fails
  the build instead of reaching a browser as a raw key.

### Found while testing, and fixed

These were caught before release by the tests and by driving the interface in a
browser. They are listed because the reasoning behind each fix is worth keeping.

* **An unknown setting key crashed the request.** The helper that builds a
  translated error took its translation key as a parameter called `key`, and
  `error.unknown_setting` has a placeholder of the same name. The two collided
  and raised a TypeError, turning a clean 400 into a 500.
* **The overview stayed blank for twelve seconds.** Services were contacted one
  after another, so four unreachable ones added up — every thirty seconds,
  because the page refreshes itself. They are now contacted at once, with a
  shorter timeout for the probe.
* **Behind a reverse proxy that does not strip its prefix, nothing matched.**
  The health check would have landed on the sign-in page and the container
  would have been reported as unhealthy while working perfectly.
* **Adopting an older store could strand data.** The copy ran only as part of a
  migration; if the schema step had once succeeded and the copy then failed,
  the next start skipped both.
* **Two different health problems from the same source were deduplicated into
  one.** Findings without an identifier of their own now fall back to their
  message rather than the title alone.
* **`q=0` in an `Accept-Language` header could select a language.** It means
  "not acceptable" and is now treated that way.
* **Password fields were not inside a form**, so password managers neither
  offered to fill them nor to store the new password.

### Notes for anyone upgrading from a pre-release build

* The container, the database file and the webhook entry in Radarr and Sonarr
  are all named *Correctarr* now. An existing webhook is adopted and renamed
  rather than leaving a duplicate behind.
* The store is migrated automatically. Settings, services and history are kept.
* The rule names have changed. Any rule you had switched off will be back at its
  default and needs setting again.
