# Changelog

Notable changes to *grazr*, newest first. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the versions
follow [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## 0.6.1 - 2026-12-26

### Fixed

- An account whose stored login is missing, or has no refresh left, is passed
  over for the next one instead of being swapped to. The log and a toast say
  which account to enrol again. A swap asked for by name refuses it. Issue 16.
- A swap is refused when the live login is the one stored for another account
  than the one Claude names, so a login is never parked in the wrong account's
  slot. Issue 17.
- Keychain errors in the log have long token-like text scrubbed, not only hex.
  Issue 20.
- Logging in for enrolment uses a new folder every time, never one an aborted
  enrolment left behind. Issue 21.

## 0.6.0 - 2026-11-04

### Added

- `REMAINING_SESSION_<name>` and `REMAINING_WEEKLY_<name>` give one account
  thresholds of its own, such as a reserve on an account you also chat on.
  Each account is judged by its own, whichever one is active. One set above
  the global value holds even when every account is low. `status` shows them
  where they differ. Pull request 13.
- `RETURN_MARGIN` sets the ten points a parked week needs above its threshold
  before grazr goes back for it. A lower one spends leftovers that would
  expire at a weekly reset, at the price of more swaps. Pull request 13.
- An account's reserve is free to spend in the last hour of its week, so it
  no longer expires unused. Pull request 14.

### Fixed

- When the five-hour window is null, empty or has no usable percentage, as
  on Ultra once that limit is gone, grazr keeps the weekly reading instead of
  dropping both. Pull request 12.

## 0.5.4 - 2026-10-30

### Fixed

- After a plugin update the status line kept running the old checkout, and
  Herdr removes old checkouts later, which left grazr blind. The shim now
  follows the update when a Claude pane starts or Herdr does, keeping your
  previous status line. Issue 10.

## 0.5.3 - 2026-10-21

### Fixed

- The status line could end up calling itself. Connecting now leaves a bar
  of your own that calls grazr alone, and the shim never runs a saved
  previous line that calls grazr. Such a bar also counts as connected.
- A toast Herdr did not show is tried again a minute later, not on every
  message of every pane.

## 0.5.2 - 2026-10-20

### Fixed

- "Claude X sends no rate limits" fired once per Claude version, from a
  resumed session that repeated its payload while idle. A miss now counts
  only when the session has more tokens than at its last miss, which takes
  a turn.

## 0.5.1 - 2026-10-15

### Fixed

- A parked account's leftover was logged once per pane when several panes
  reported in the same second. The parked record is now read again under
  the readings lock.
- Some builds of Claude send a reset time with a fraction of a second that
  drifts between payloads. A reading from a pane still on the old account
  then slipped past the left-behind guard, was logged as a weekly reset and
  made the handover rule swap two healthy accounts back and forth. Reset
  times are now rounded to the minute, on reading and on loading a record,
  and a week has to end at least an hour sooner to be worth a handover.
  Issue 7.

## 0.5.0 - 2026-10-07

### Added

- `grazr.py swap <account>` moves to the account you name, by name or id.
  It is the same swap the key makes: same lock, toast, log and `DRY_RUN`.
  Any enrolled account can be named. An account below your thresholds is
  refused, like the key does, because the next message would move you off
  it again. Issue 4.

## 0.4.9 - 2026-10-07

### Fixed

- A reading from the account just left can no longer land on the new one.
  Until a session makes its next request it still reports the old account,
  and grazr tells such a reading by reset times. When the new account had no
  windows on record, because its week ran out while parked, the guard fell
  back to the figures, and a reading one point under the parked copy passed
  as the new account's. The result was a false "every account is low" toast
  and two wrong leftover lines. Until the new account's first reading proves
  it, a reading with the old account's windows is now the old account's.

## 0.4.8 - 2026-10-07

### Fixed

- MCP logins survive a swap at any size. The credential now goes to the
  macOS `security` tool as a hex argument, the way Claude Code writes it,
  instead of through the tool's interactive line, which truncates past 4095
  bytes. With a few MCP servers the carry no longer fit, and 0.4.7 then
  installed the arriving credential without them, silently. Issue 6.

### Removed

- The refusal to write a credential that does not fit the interactive line.
  Nothing is measured against it any more.

## 0.4.7 - 2026-10-04

### Fixed

- Swaps and enrolment work again for a login with many MCP servers. The
  parked copy of a credential leaves out the MCP logins now. With enough of
  them it was too long for the macOS keychain, and the refusal stopped every
  swap. A swap never read them from the parked copy anyway: it carries the
  live ones onto the arriving credential. Issue 2.

## 0.4.6 - 2026-10-04

### Fixed

- No more false "cannot read Claude's usage" toasts after a weekly reset.
  Once both windows have run out and before the next request, Claude's
  status line carries no limits at all, and a session that missed twice set
  off the warning meant for a renamed field. A session that has carried
  limits before has proven the field name, so its later misses are now left
  alone. A session that never carries any still warns.

## 0.4.5 - 2026-09-28

### Fixed

- A parked account's leftover is logged when its window runs out. The line
  only looked at the account you are on, and the account *grazr* left is
  the one whose leftover says whether leaving was right. Its record is now
  checked on every reading, the window that ran out is logged once, and it
  is dropped from the record.

## 0.4.4 - 2026-09-27

### Fixed

- A fresh week no longer hands over for a few points. A lightly used week
  reads as fresh for days, and every time the other account's session had
  room again *grazr* moved there for its week that ends sooner, then back
  five hours later when that session ran low. The handover now needs the
  same ten points above the weekly threshold as the last-day rule. Less is
  not worth two swaps.

## 0.4.3 - 2026-09-25

### Fixed

- The leftover of a window that ran out is logged even when the payload no
  longer carries it. Claude drops a window from the status line the moment
  its reset passes, and the next window arrives only with the next request.
  In between, the record lost the old window and had nothing to report. The
  clock now counts, and a window that ran out never gets back on record.
- The first-reading line after a swap no longer counts a payload that merely
  lacks a window. A session window that ran out while the account was parked
  is missing from the first payloads, and that passed for a turn. Only a
  reading that lowers a window or opens a new one counts now.
- A window the payload leaves out stays on record while it is live. It was
  dropped, and a threshold crossing in it was invisible until it returned.

## 0.4.2 - 2026-09-25

### Fixed

- The first-reading line after a swap could quote an idle pane. Such a pane
  repeats the figure from its last request every minute, from whenever in the
  week that was, and it can be the first payload to arrive. Only a reading
  that moves the record counts now, so the line shows a turn on the new
  account and not a stale repeat.

### Changed

- The record of sessions whose payload carried no limits is now
  `statusline.unreadable.json`, named like `statusline.previous.json` beside
  it. An old `unreadable_pending.json` in the state directory does nothing and
  can be deleted.

## 0.4.1 - 2026-09-25

### Added

- In the last day of an account's week, *grazr* goes back for what is left
  there. A session swap hours before a weekly reset parked that remainder,
  and 0.4.0 only came back for it once the week on your account was fresh.
  Now it comes back once the parked session has room again and at least ten
  points more than the weekly threshold remain. Less is not worth two swaps.
- The first reading after a swap goes in the log, next to what the account
  had when it was parked, as in "First reading on work after the swap:
  session 100% -> 97%". The drop is the price of a swap: a token refresh and
  a cold prompt cache on every pane. It has been a guess until now.

## 0.4.0 - 2026-09-25

### Added

- A weekly reset hands over to the account whose week ends sooner. What that
  account has left is gone at its reset unless you spend it first. So when the
  week on your account has just reset and another account still has headroom
  in a week that ends earlier, *grazr* moves there. At most once per reset.
- When every account is below your thresholds, *grazr* moves to the one with
  the most left on its lowest window, if that is ten points more than the
  account you are on. Before, it stayed, and you hit the limit while the other
  account still had something.
- The log says which window triggered a swap, as in "Rotated work -> personal,
  weekly 19% < 10%", and what a window had left when a newer one replaced it.
  If that number is often well above your threshold, the threshold is too high.

### Changed

- `REMAINING_WEEKLY` defaults to 10, down from 20. What is below the threshold
  when *grazr* leaves an account stays there until the reset, so 20 lost a
  fifth of that account's week each time. A `config.env` you already have
  keeps its own value.

## 0.3.7 - 2026-09-25

### Fixed

- Saving the login you are on no longer races a swap. It read the credential
  and the account it belongs to one after the other, and a swap landing in
  between filed one account's credential under the other's name. While a swap
  is running it now refuses and asks you to try again.
- A pane still showing an old usage window can no longer hide a low reading.
  Its figures could replace the current window's just before the decision ran,
  and that decision then let the account run on. The window on record now
  stays until a newer one arrives.
- A login you never enrolled says why *grazr* does not rotate off it. There is
  nowhere to keep its reading, so the decision never saw one, and it stayed
  put without a word. It now says so once in the log and as a notification.
  The status screen no longer claims it rotates away on its own, and points
  you to the swap key or to enrolling it.

## 0.3.6 - 2026-09-24

### Added

- Every swap says what it handed over: whether the arriving credential's token
  had lapsed while it sat parked, and when the refresh behind that token runs
  out. Claude renews a lapsed token on its next request, but a renewal that
  fails signs the account out, and these two times are the only record of what
  *grazr* installed.
- Claude signing you out goes in the log. A reading with no account behind it
  means Claude has signed out, and *grazr* saw that and dropped it.

### Fixed

- The log keeps every swap. A line the same as the one before it was dropped,
  and swaps run between the same two accounts, so a second swap read exactly
  like the first and never appeared at all. A standing situation, such as a
  Claude lock that is busy or a dry run, still takes one line, since those
  repeat on every message of every pane.

## 0.3.5 - 2026-09-24

### Fixed

- The wait *grazr* names is now the one that ends it. "Every account is below
  your thresholds" and "nothing to swap to" quoted the first window to reopen
  anywhere, even one that still had plenty left, so you were told to come back
  in an hour while the weekly window you were really behind had three days to
  go. Only windows below your thresholds count now, and an account behind two
  of them is named for the later one, since the first to reset still leaves it
  short.
- The swap key no longer names the account you are already on. It never swaps
  to that one, so its reset said nothing about when the key would work.

### Changed

- Both messages say which account frees up first and which window is holding
  it, as in "earliest reset Thu 09:00 (work, weekly window)". They gave a bare
  time before, and a five-hour wait and a weekly one read the same.

## 0.3.4 - 2026-09-13

### Fixed

- No more "cannot read Claude's usage" at a weekly reset. Right at a reset the
  usage block is missing for a turn, and with several sessions crossing the
  line together, 0.3.3 counted those single misses as one version going blind.
  The warning now follows a single session. It fires only when one session
  completes two turns and never once gets usage, which is what a dropped field
  looks like and a reset never does.

## 0.3.3 - 2026-09-10

### Fixed

- No more "cannot read Claude's usage" after a restart or a Claude update. A
  completed turn can come back with no limits block for a turn right after a
  session resumes, and grazr read that one gap as the field being gone. It now
  waits: the first gap arms the warning, a reading that does carry limits
  clears it, and only a version that keeps missing them trips it.

## 0.3.2 - 2026-09-09

### Fixed

- No more false "every account is low" right after a swap. A session keeps
  reporting the account it left until its next request, and grazr counted that
  leftover reading against the account it had just moved to when the last
  message before the swap ticked the old account a shade below the figure grazr
  parked. The reading's reset time already says whose it is, so grazr now
  trusts that over the headroom when the two accounts' windows reset at
  different times.

## 0.3.1 - 2026-09-08

### Fixed

- A rotation no longer brings back the toast that says a Claude session sends
  no usage. Each rotation wiped the record of having shown it, and a pane
  resumed days ago and idle since re-runs the status line every minute with
  no limits to report, so the toast was back within a minute of every swap.
- A swap on demand goes to `grazr.log` like an automatic one. Only Herdr's
  plugin log had it.
- A swap on demand that one of Claude's locks refuses says so on screen and in
  a toast, the way having nowhere to go does. The refusal reached only the
  plugin log.

### Changed

- Messages are written as sentences, with a capital letter first and no
  semicolons.

## 0.3.0 - 2026-09-07

### Added

- *grazr* reads usage from Claude's status line. After every message Claude
  hands that command the session's five-hour and weekly usage. *grazr* sits in
  the command, shows your own status line unchanged, keeps the reading, and
  swaps within one message when a threshold is crossed. The swap runs in a
  separate process, so Claude cancelling the status line for the next update
  cannot leave it half done. Before this, *grazr* read a cache that could sit
  still for an hour while a window drained, which is how panes kept hitting
  the wall.
- Enrolling connects the status line. Two actions connect and disconnect it by
  hand. When a Claude pane starts and the status line is no longer *grazr*'s,
  a toast says so once.
- A toast, once per Claude version, when a session that has talked to the API
  sends no usage in its status line. A Claude release that renames the field
  is noticed the same day.
- Every decision goes to `grazr.log` in the state directory, with a timestamp.
- A sidebar tag. *grazr* publishes the active account to every Claude pane as
  a `$grazr` token, set when Claude starts in a pane and refreshed after every
  swap. Herdr shows a token only where your own sidebar row names it, so the
  README has the row to add. A pane you have scrolled up in is skipped, since
  repainting a pane's metadata can jump it to the bottom.

### Removed

- `LIVE_USAGE_BELOW` and the call to the undocumented usage endpoint. The
  status line makes both unnecessary. A `config.env` that still has the
  setting is refused with a line naming it.
- The refusal to rotate away from a restricted account. The restriction came
  from the endpoint, which is gone, and Claude shows the restriction itself.

### Fixed

- A swap no longer signs you out of your MCP servers. Their logins live in the
  same store as the account credential and belong to no account, so they now
  stay put while the login around them changes. When carrying them makes the
  credential too long for the macOS keychain, the swap goes ahead without them.
- A swap interrupted half way is finished by the next attempt. It no longer
  parks the arriving credential over the outgoing account's.
- A swap no longer leaves the account you left behind in Claude's config. Its
  `/login` API key stayed there and could be spent by the account you moved
  to, and its plan and model caches described the wrong account until Claude
  asked again.
- An `apiKeyHelper`, `ANTHROPIC_API_KEY` or `ANTHROPIC_AUTH_TOKEN` in
  `settings.json` puts Claude on API-key auth, so a swap under it changes
  nothing. *grazr* used to report those swaps as done. It now stops and names
  the setting to unset.
- A swap says when the account it moved to had a token that expired while it
  was parked. Claude refreshes one on its next request, but a refresh token
  already spent elsewhere makes that fail and signs the account out.
- When no account is above your thresholds, *grazr* says they are low rather
  than spent. They still serve requests.
- The panes are tagged after the rotation lock is let go, not while it is held.
  Two Herdr calls per pane, capped at five seconds each, would stall every
  other pane's swap.
- The files *grazr* shares between panes are put in place in one step. A plain
  write empties a file before it fills it.
- The keychain is reached at `/usr/bin/security` rather than by name, so a
  `security` planted earlier on `PATH` is never handed a credential.
- A credential the keychain will not hold, and a line in `config.env` that
  will not parse, print one line saying so instead of a stack trace.
- An account file that is valid JSON but not shaped like an account is skipped
  instead of stopping the decision for every account.

### Internal

Housekeeping, none of which changes what *grazr* does.

- Two modules split out of files that held more than they said. `accounts.py`
  keeps the accounts *grazr* enrolled, which are its own files rather than
  Claude's, and `atomic.py` keeps the single way a file is put in place.
- An entry point is handed what it works on instead of building it from the
  environment. A `Runtime` carries the paths, the credential store, the state
  directory and the config, so a test cannot reach the real keychain by
  forgetting a variable.
- Every open situation *grazr* has reported is kept, with whether its toast
  appeared, so two situations cannot evict each other and toast in turns.
- A test pins the agreement between the keychain timeout and the lock stale
  ages. Raising either alone would let a swap lose a lock mid-write.

## 0.2.0 - 2026-09-04

### Added

- A `swap` action you can bind to a Herdr key. It moves you to the first
  account in `ACCOUNTS` that still has room, without waiting for the
  threshold. `DRY_RUN` still applies. `ENABLED` does not, because that flag
  only turns off the automatic switch. If no other account has room, the key
  shows a toast that says so and tells you when the first window opens again.

### Changed

- Reset times in toasts and in the log are shown as a local weekday and time,
  like "Fri 01:00", instead of a UTC timestamp.

## 0.1.1 - 2026-09-04

### Changed

- The manifest description now says what grazr does in the words people
  search for: automatic account switching at the usage limit.

### Fixed

- A live usage reply in an unexpected shape now reads as "unknown" instead of
  raising in the hook. The cached reading already did.

## 0.1.0 - 2026-09-04

First release.

### Added

- Rotation to a fresh account when the active one drops below the configured
  headroom, decided on every Claude pane's turn end.
- A credential swap that moves the identity with it, under the same locks
  Claude uses for its own config and token refresh, so a refresh in flight can
  never land on a half-finished swap.
- Parked credentials in the macOS keychain, or in owner-only files on Linux.
  No secret is ever written to a command line or a log.
- A live usage check for when Claude's cached reading is too old to trust,
  because that copy can sit unrefreshed long enough for a window to run dry
  unseen. `LIVE_USAGE_BELOW` sets the headroom it starts asking at, and `0`
  turns it off.
- A refusal to rotate away from an account the server has restricted, since
  leaving would be circumventing the restriction.
- Panes to enrol an account and to read what each one has left, plus a Herdr
  toast when a swap happens.
- `DRY_RUN`, which logs the decision and swaps nothing.
