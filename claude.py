import contextlib
import hashlib
import json
import os
import shutil
import time
from collections import namedtuple
from datetime import datetime, timezone

import accounts
import atomic
import core

# proper-lockfile options Claude uses for .oauth_refresh.lock in the same binary.
OAUTH_LOCK_STALE_MS = 60_000

# Claude's saveConfigWithLock builds this path at runtime, so the name is not
# greppable. Its stale age is unpublished, so this matches the other lock.
CONFIG_LOCK_STALE_MS = 60_000

# `mcpOAuth` holds a login per MCP server, minted against that server and not
# against a Claude account, so it survives a swap. An allowlist, not "everything
# except the login": a key Claude adds later must not start crossing accounts.
CARRIED_CREDENTIAL_KEYS = ("mcpOAuth",)

# `primaryApiKey` is a raw key Claude reads back as an auth source, so a
# leftover spends the outgoing account's key on the incoming one. The caches
# describe its plan and model access. Claude re-fetches each on demand, so
# dropping them costs a request. `cachedUsageUtilization` is left in place:
# read_limits already discards it when it names another account.
ACCOUNT_SCOPED_CONFIG_KEYS = (
    "primaryApiKey",
    "customApiKeyResponses",
    "overageCreditGrantCache",
    "passesEligibilityCache",
    "passesLastSeenRemaining",
    "cachedExtraUsageDisabledReason",
    "orgModelDefaultCache",
    "modelAccessCache",
    "additionalModelCostsCache",
    "additionalModelOptionsCache",
)


@contextlib.contextmanager
def _proper_lock(path, stale_ms, busy_message):
    """Mirrors proper-lockfile, so grazr and Claude exclude each other: acquire
    by mkdir, treat a holder past its stale age as abandoned, and on release
    leave behind any lock whose mtime changed, since that one is Claude's.
    """
    try:
        os.mkdir(path)
    except FileExistsError:
        try:
            age_ms = (time.time() - os.path.getmtime(path)) * 1000
        except FileNotFoundError:
            # Released between the two calls. There is no holder to respect,
            # so fall through to the retake below rather than raising.
            age_ms = stale_ms
        if age_ms < stale_ms:
            raise RuntimeError(busy_message)
        # Another process may be breaking the same lock. The loser must back
        # off rather than assume it holds it too.
        try:
            os.rmdir(path)
        except FileNotFoundError:
            pass
        try:
            os.mkdir(path)
        except FileExistsError:
            raise RuntimeError(busy_message)
    held = [os.path.getmtime(path)]

    def renew():
        """Claude refreshes its own lock every 5s. Slow work must do the same,
        or the lock looks abandoned and Claude takes it."""
        os.utime(path, None)
        held[0] = os.path.getmtime(path)

    try:
        yield renew
    finally:
        held_since = held[0]
        try:
            if os.path.getmtime(path) == held_since:
                os.rmdir(path)
        except OSError:
            pass


def _oauth_refresh_lock(config_dir):
    """Held across a swap so a token refresh cannot rewrite the live item."""
    return _proper_lock(
        os.path.join(config_dir, ".oauth_refresh.lock"),
        OAUTH_LOCK_STALE_MS,
        "Claude is refreshing its token, so grazr is not swapping now",
    )


Paths = namedtuple("Paths", "config_path config_dir accounts_dir")


STATUSLINE_WINDOWS = (("five_hour", "session", "session"), ("seven_day", "weekly_all", "weekly"))


def _statusline_window(windows, window, kind, group):
    """One window as the status line reports it, or None when it is missing or
    carries no numeric used_percentage (Ultra's five-hour window is being removed,
    so Claude sends it as null, {} or not at all)."""
    entry = windows.get(window)
    if not isinstance(entry, dict):
        return None
    used = entry.get("used_percentage")
    if not isinstance(used, (int, float)) or isinstance(used, bool):
        return None
    return core.Limit(
        kind=kind,
        scope=None,
        group=group,
        remaining=max(0, 100 - used),
        resets_at=_from_unix(entry.get("resets_at")),
    )


def statusline_limits(payload):
    """The limits Claude hands its status-line command after every message, for
    the token the session is using. Each window is read on its own, so one that
    is unusable is left out and the others are kept. None when the payload has
    no readable rate_limits object at all, or when its windows read as nothing
    but carry fields without used_percentage, which is a renamed field and
    must reach the unreadable warning."""
    try:
        windows = json.loads(payload)["rate_limits"]
    except (AttributeError, KeyError, TypeError, ValueError):
        return None
    if not isinstance(windows, dict):
        return None
    limits = (_statusline_window(windows, window, kind, group) for window, kind, group in STATUSLINE_WINDOWS)
    limits = [limit for limit in limits if limit is not None]
    renamed = any(
        isinstance(windows.get(window), dict) and windows[window] and "used_percentage" not in windows[window]
        for window, _, _ in STATUSLINE_WINDOWS
    )
    return None if renamed and not limits else limits


def _from_unix(seconds):
    if not isinstance(seconds, (int, float)) or isinstance(seconds, bool):
        return None
    # Some builds send a fraction that drifts between payloads, and a window
    # is told by its reset time.
    return datetime.fromtimestamp(round(seconds / 60) * 60, timezone.utc)


def active_account(paths):
    try:
        with open(paths.config_path) as handle:
            return (json.load(handle).get("oauthAccount") or {}).get("accountUuid") or None
    except (OSError, ValueError, AttributeError):
        return None


def enrol(paths, store, name, source_config_dir=None):
    """Copy an existing login into grazr's keeping. Authentication is always
    Claude's own `claude auth login`; grazr never sees a password. `source_config_dir`
    is an isolated CLAUDE_CONFIG_DIR, so enrolling a second account never
    disturbs the live one."""
    config_path = (
        os.path.join(source_config_dir, ".claude.json")
        if source_config_dir
        else paths.config_path
    )
    blob = (
        store.read_isolated(source_config_dir) if source_config_dir else store.read_live()
    )
    if blob is None:
        raise RuntimeError("No login found. Run `claude auth login` first")

    with open(config_path) as handle:
        identity = (json.load(handle).get("oauthAccount") or {})
    account_id = accounts.account_id(identity.get("accountUuid"))

    # Accounts are looked up by name, so a duplicate hides one of them for good.
    for existing in accounts.load(paths, []):
        if existing.name == name and existing.id != account_id:
            raise RuntimeError("The name %r is already used by another account" % name)

    store.write_parked(account_id, _parkable(blob))
    accounts.write(
        paths,
        account_id,
        {
            "name": name,
            "email": identity.get("emailAddress"),
            "organization": identity.get("organizationName"),
            "oauthAccount": identity,
            "snapshot": None,
        },
    )
    return account_id


def discard_isolated_login(store, config_dir):
    """Remove the throwaway login enrolment used, stored credential and all.
    The copy grazr keeps is the parked one; this one is an untracked duplicate.

    Returns whether the credential is gone. Never raises: it is called from a
    finally, and masking the failure it is cleaning up after would hide the
    real problem.
    """
    removed = store.discard_isolated(config_dir)
    shutil.rmtree(config_dir, ignore_errors=True)
    return removed


def rotate(paths, store, active_id, next_id, snapshot):
    """Park the live credential under the account leaving, install the one
    arriving, and move the identity with it. Every refusal happens before the
    first write, and a failure part-way is resumed by the next attempt rather
    than parked over."""
    override = settings_auth_override(paths.config_dir)
    if override:
        raise RuntimeError(
            "%s in settings.json puts Claude on API-key auth, so swapping the "
            "saved claude.ai login would change nothing. Unset it to let grazr "
            "rotate" % override
        )

    arriving = store.read_parked(next_id)
    if arriving is None:
        raise RuntimeError("No parked credential for %s. Enrol it again" % next_id)
    identity = accounts.read(paths, next_id)["oauthAccount"]

    # Both locks before the first write. The identity write comes last, but its
    # lock can be busy too, and refusing after the credential moved is the whole
    # thing this order prevents.
    with _config_lock(paths.config_path) as renew_config, _oauth_refresh_lock(
        paths.config_dir
    ) as renew_oauth:

        def renew():
            renew_config()
            renew_oauth()

        leaving = store.read_live()
        if leaving is None:
            raise RuntimeError("There is no live credential to park, so grazr is not swapping")
        renew()
        pending = _pending_swap(paths, store, active_id, leaving)
        if pending is None:
            owner = _stored_for_another(paths, store, active_id, leaving)
            renew()
            if owner:
                raise RuntimeError(
                    "The live login is the one stored for %s, but Claude names %s, so grazr "
                    "is not swapping. Log in to the right account and save it with enrol"
                    % (owner, accounts.read(paths, active_id).get("name", active_id))
                )
            parking = _parkable(leaving)
            # The marker goes first, so a retry can tell how far this got.
            _write_swap_marker(paths, active_id, next_id, parking)
            store.write_parked(active_id, parking)
            renew()
            store.write_live(_carry_shared_keys(arriving, leaving))
            renew()
        elif pending["next"] != next_id:
            _merge_oauth_account(
                paths.config_path, accounts.read(paths, pending["next"])["oauthAccount"]
            )
            _clear_swap_marker(paths)
            raise RuntimeError(
                "Finished a swap to %s that had been interrupted. Try again" % pending["next"]
            )
        _merge_oauth_account(paths.config_path, identity)
        _clear_swap_marker(paths)

    accounts.record_snapshot(paths, active_id, snapshot)
    return _arrival_note(arriving)


def _stored_for_another(paths, store, active_id, live):
    """The name of another enrolled account whose stored login is the live one,
    or None. Claude's config names the account, nothing in the credential does,
    and parking under a wrong name loses that account's own login. Once Claude
    has refreshed the live login it matches no stored copy, so this only
    catches a login that was put in place and not used since."""
    for entry in accounts.load(paths, []):
        if entry.id == active_id:
            continue
        parked = store.read_parked(entry.id)
        if parked is not None and _same_login(live, parked):
            return entry.name
    return None


def unusable_login(store, account_id):
    """Why this account's stored login cannot take over, or None. A swap to a
    login with no refresh left signs every pane out. One that names no refresh
    time says nothing either way, and is used."""
    blob = store.read_parked(account_id)
    if blob is None:
        return "it has no stored login"
    try:
        refresh_expires_at = _epoch_milliseconds(
            json.loads(blob)["claudeAiOauth"].get("refreshTokenExpiresAt")
        )
    except (AttributeError, KeyError, TypeError, ValueError):
        return None
    if refresh_expires_at is not None and refresh_expires_at <= datetime.now(timezone.utc).timestamp() * 1000:
        return "its stored login has no refresh left"
    return None


def _arrival_note(blob):
    """What to say about the credential a swap just installed, or None.

    Claude refreshes an expired token on its next request, so a lapse is not a
    refusal. A refresh that fails signs the account out, and then these two
    times are the only record of what grazr handed over.
    """
    try:
        oauth = json.loads(blob)["claudeAiOauth"]
        expires_at = _epoch_milliseconds(oauth.get("expiresAt"))
        refresh_expires_at = _epoch_milliseconds(oauth.get("refreshTokenExpiresAt"))
    except (AttributeError, KeyError, TypeError, ValueError):
        return None
    notes = []
    if expires_at is not None and expires_at <= time.time() * 1000:
        notes.append("Its token had expired while parked, so Claude has to refresh it")
    if refresh_expires_at is not None:
        notes.append(
            "The refresh behind it runs to %s"
            % datetime.fromtimestamp(refresh_expires_at / 1000, timezone.utc)
            .astimezone()
            .strftime("%Y-%m-%d %H:%M")
        )
    return ". " + ". ".join(notes) if notes else None


def _epoch_milliseconds(value):
    """Claude writes its token times as epoch milliseconds."""
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        return None
    return value


def settings_auth_override(config_dir):
    """The setting in settings.json that puts Claude on API-key auth, or None.

    Claude reaches every one of these before the saved claude.ai login, so a
    swap underneath one changes nothing while the log says it worked. Its own
    words in the 2.1.261 binary: "ANTHROPIC_API_KEY is set, so this session is
    using API-key auth", and the same for the other two. `env` there is
    "Environment variables to set for Claude Code sessions", so a key parked in
    that block counts as set.
    """
    try:
        with open(os.path.join(config_dir, "settings.json")) as handle:
            settings = json.load(handle)
    except (OSError, ValueError):
        return None
    if not isinstance(settings, dict):
        return None
    if str(settings.get("apiKeyHelper") or "").strip():
        return "apiKeyHelper"
    env = settings.get("env")
    if isinstance(env, dict):
        for key in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN"):
            if str(env.get(key) or "").strip():
                return "env.%s" % key
    return None


def install_statusline(config_dir, record_path, command):
    """Put grazr's shim in as Claude's status line and keep what was there.

    The record keeps the exact shim too, so a plugin checked out under a new
    path re-installs instead of passing as connected, and a status line the
    user replaced by hand is recognised as theirs.
    """
    settings = _read_settings(config_dir)
    current = settings.get("statusLine")
    recorded = _read_record(record_path)
    if _command(current) == command:
        return "Status line already connected"
    if (recorded and _is_ours(current, recorded)) or _is_shim(current):
        # Any grazr shim counts as ours. An upgrade that died between the two
        # writes leaves the old shim in the settings, and it is not the user's
        # status line. Without the record, what it wrapped is gone: the shim
        # must not become its own previous line, or it would run itself.
        previous = recorded["previous"] if recorded else None
    elif runs_grazr(_command(current)):
        # The user's own bar calls grazr for a segment. Wrapped, the shim would
        # run the bar, which runs grazr, which runs the bar, on every message.
        return "Status line already runs grazr in your own bar, left alone"
    else:
        previous = current
    atomic.write(record_path, json.dumps({"previous": previous, "shim": command}))
    settings["statusLine"] = {
        "type": "command",
        "command": command,
        "refreshInterval": (previous or {}).get("refreshInterval", 60),
    }
    _write_settings(config_dir, settings)
    return "Status line connected"


def uninstall_statusline(config_dir, record_path):
    recorded = _read_record(record_path)
    if recorded is None:
        return "Status line was not connected"
    settings = _read_settings(config_dir)
    if not _is_ours(settings.get("statusLine"), recorded):
        return "Status line was not grazr's, left alone"
    if recorded["previous"]:
        settings["statusLine"] = recorded["previous"]
    else:
        del settings["statusLine"]
    _write_settings(config_dir, settings)
    os.remove(record_path)
    return "Status line disconnected"


def statusline_installed(config_dir, command):
    """This checkout's shim is in, or the user's own bar calls grazr. A shim
    from another checkout is neither: the pane start moves it here."""
    try:
        current = _read_settings(config_dir).get("statusLine")
    except RuntimeError:
        return False
    if _command(current) == command:
        return True
    return runs_grazr(_command(current)) and not _is_shim(current)


def statusline_is_shim(config_dir):
    """grazr's shim, from whichever checkout wrote it."""
    try:
        return _is_shim(_read_settings(config_dir).get("statusLine"))
    except RuntimeError:
        return False


def runs_grazr(command):
    """The command calls grazr's status line somewhere: the shim, or a bar of
    the user's own that calls grazr for one segment."""
    return "grazr.py" in command and "statusline" in command


def _is_ours(entry, recorded):
    return _command(entry) == recorded["shim"] or _is_shim(entry)


def _is_shim(entry):
    command = _command(entry)
    return "grazr.py" in command and command.rstrip().endswith("statusline")


def _command(entry):
    return (entry.get("command") if isinstance(entry, dict) else None) or ""


def _read_record(record_path):
    try:
        with open(record_path) as handle:
            return json.load(handle)
    except (OSError, ValueError):
        return None


def _read_settings(config_dir):
    try:
        with open(os.path.join(config_dir, "settings.json")) as handle:
            settings = json.load(handle)
    except OSError:
        return {}
    except ValueError:
        raise RuntimeError("%s is not valid JSON, not touching it" % os.path.join(config_dir, "settings.json"))
    return settings if isinstance(settings, dict) else {}


def _write_settings(config_dir, settings):
    os.makedirs(config_dir, exist_ok=True)
    atomic.write(os.path.join(config_dir, "settings.json"), json.dumps(settings, indent=2) + "\n")


SWAP_MARKER = ".swap.json"


def _pending_swap(paths, store, active_id, live):
    """The swap an earlier try left half done, once its credential has moved:
    the retry then only writes the identity, instead of parking the arriving
    credential over the outgoing one. None when there is nothing to resume. A
    live credential that matches neither side is refused, not guessed at."""
    pending = _read_swap_marker(paths)
    if pending is None or pending["active"] != active_id:
        _clear_swap_marker(paths)
        return None
    if _digest(_parkable(live)) == pending["leaving"]:
        _clear_swap_marker(paths)
        return None
    arrived = store.read_parked(pending["next"])
    if arrived is not None and _same_login(live, arrived):
        return pending
    parked = store.read_parked(active_id)
    if parked is None or _digest(parked) != pending["leaving"]:
        # Nothing was parked, so nothing moved. Claude refreshed the outgoing token.
        _clear_swap_marker(paths)
        return None
    raise RuntimeError(
        "A swap from %s to %s was interrupted and the live credential matches "
        "neither account, so grazr leaves it alone. Log in again with `claude auth login`"
        % (active_id, pending["next"])
    )


def _write_swap_marker(paths, active_id, next_id, leaving):
    atomic.write(
        os.path.join(paths.accounts_dir, SWAP_MARKER),
        json.dumps({"active": active_id, "next": next_id, "leaving": _digest(leaving)}),
    )


def _read_swap_marker(paths):
    try:
        with open(os.path.join(paths.accounts_dir, SWAP_MARKER)) as handle:
            marker = json.load(handle)
        return marker if {"active", "next", "leaving"} <= set(marker) else None
    except (OSError, ValueError, TypeError):
        return None


def _clear_swap_marker(paths):
    try:
        os.remove(os.path.join(paths.accounts_dir, SWAP_MARKER))
    except FileNotFoundError:
        pass


def _digest(blob):
    return hashlib.sha256(blob.encode()).hexdigest()


def _same_login(one, other):
    """Same login, whatever MCP logins ride along. A swap carries those onto
    the arriving blob, so the live copy stops matching its parked one."""
    return _without_carried(one) == _without_carried(other)


def _parkable(blob):
    """The credential without the keys a swap carries. A parked copy of them
    is never read, since the carry takes the live ones on the way back in, and
    with enough MCP servers they push the keychain line past its limit. A blob
    with nothing to strip stays byte for byte, like the carry does."""
    stripped = _without_carried(blob)
    if not isinstance(stripped, dict) or stripped == json.loads(blob):
        return blob
    return json.dumps(stripped)


def _without_carried(blob):
    try:
        parsed = json.loads(blob)
    except ValueError:
        return blob
    if not isinstance(parsed, dict):
        return blob
    return {key: value for key, value in parsed.items() if key not in CARRIED_CREDENTIAL_KEYS}


def _carry_shared_keys(arriving, leaving):
    """Move what belongs to no account onto the credential coming in, so a swap
    does not sign the user out of every MCP server.

    Best-effort: a blob that will not parse is installed as it stands. Refusing
    here would strand the pane on an account that has already run out.
    """
    try:
        outgoing, incoming = json.loads(leaving), json.loads(arriving)
    except ValueError:
        return arriving
    if not isinstance(outgoing, dict) or not isinstance(incoming, dict):
        return arriving
    carried = {key: outgoing[key] for key in CARRIED_CREDENTIAL_KEYS if key in outgoing}
    if not carried:
        # Byte for byte, rather than a re-serialisation that only moves whitespace.
        return arriving
    incoming.update(carried)
    return json.dumps(incoming)


def _config_lock(config_path):
    return _proper_lock(
        config_path + ".lock",
        CONFIG_LOCK_STALE_MS,
        "Claude is writing its config, so grazr is not swapping now",
    )


def _merge_oauth_account(config_path, oauth_account):
    """Caller holds the config lock. Claude re-reads and merges under it too,
    so a copy taken before acquiring it could already be out of date."""
    with open(config_path) as handle:
        config = json.load(handle)
    config["oauthAccount"] = oauth_account
    for key in ACCOUNT_SCOPED_CONFIG_KEYS:
        config.pop(key, None)

    atomic.write(config_path, json.dumps(config))


