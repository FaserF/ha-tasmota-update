"""Support for Tasmota updates."""
# mypy: ignore-errors

from __future__ import annotations

import asyncio
import logging
import re
from contextlib import suppress
from datetime import datetime, timedelta
from typing import Any

import aiohttp
from homeassistant.components import update
from homeassistant.components.update import UpdateEntityFeature, UpdateEntityFeature
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.dispatcher import (
    async_dispatcher_connect,
    async_dispatcher_send,
)
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.event import async_track_time_interval
from packaging.version import Version

try:
    from homeassistant.helpers.update_coordinator import (  # type: ignore[attr-defined]
        UpdateFailedUnreachable,
    )
except ImportError:
    try:
        from homeassistant.helpers.update_coordinator import (
            UpdateFailed as UpdateFailedUnreachable,  # type: ignore[assignment,misc]
        )
    except ImportError:

        class UpdateFailedUnreachable(Exception):  # type: ignore[no-redef]
            """Fallback exception when HA update_coordinator is unavailable."""

from .const import DATA_REMOVE_DISCOVER_COMPONENT, DOMAIN
from .discovery import TASMOTA_DISCOVERY_ENTITY_NEW
from .entity import TasmotaAvailability, TasmotaDiscoveryUpdate, TasmotaEntity
from .github_api_base import async_github_api_get_json
from .hatasmota import TasmotaUpdate
from .hatasmota.entity import TasmotaEntity as HATasmotaEntity
from .hatasmota.models import DiscoveryHashType
from .release_notes import build_release_summary, normalize_release_notes
from .self_update_base import async_setup_self_update
from .update_part1 import _TasmotaUpdateEntityPart1Mixin

_LOGGER = logging.getLogger(__name__)

# GitHub API for latest Tasmota release
GITHUB_RELEASES_URL = "https://api.github.com/repos/arendst/Tasmota/releases/latest"
GITHUB_RELEASE_PAGE = "https://github.com/arendst/Tasmota/releases/latest"
VERSION_CHECK_INTERVAL = timedelta(hours=24)
GITHUB_FETCH_TIMEOUT = 15.0
GITHUB_FETCH_MAX_RETRIES = 2
GITHUB_RETRY_BASE_DELAY = 1.0
GITHUB_RETRY_STATUSES = (502, 503, 504)
GITHUB_LOG_WARN_THRESHOLD = 3
UPDATE_TIMEOUT = timedelta(minutes=8)
UPDATE_PROGRESS_INTERVAL = timedelta(seconds=5)
UPDATE_SAME_VERSION_GRACE = timedelta(seconds=45)
UPDATE_NO_OFFLINE_MAX_WAIT = timedelta(seconds=90)

# Staged upgrade path for old Tasmota firmware versions
# Each tuple: (minimum_version_to_skip_this_step, upgrade_url)
# NOTICE: Older versions use underscore in URL (pre 5.14 doesn't support dash)
UPGRADE_STEPS = [
    (Version("3.9.0"), None),  # Very old - manual upgrade required
    (Version("4.0.0"), None),  # Very old - manual upgrade required
    (Version("5.14.0"), "http://ota.tasmota.com/tasmota/release_5.14.0/sonoff.bin"),
    (Version("6.7.1"), "http://ota.tasmota.com/tasmota/release_6.7.1/sonoff.bin"),
    (Version("7.2.0"), "http://ota.tasmota.com/tasmota/release-7.2.0/tasmota.bin"),
    (Version("8.5.1"), "http://ota.tasmota.com/tasmota/release-8.5.1/tasmota.bin"),
    (Version("9.1.0"), "http://ota.tasmota.com/tasmota/release-9.1.0/tasmota.bin.gz"),
]

# Global cache for latest version and release info (shared across all entities)
_release_cache: dict[str, Any] = {
    "version": None,
    "release_url": None,
    "release_summary": None,
    "release_notes": None,
    "etag": None,
    "last_check": None,
    "last_success": None,
    "consecutive_failures": 0,
    "rate_limited": False,
}


def _cached_release_fallback(*, rate_limited: bool = False) -> dict[str, Any] | None:
    """Return cached release info when GitHub is transiently unreachable."""
    if not _release_cache.get("version"):
        return None
    return {
        "version": _release_cache["version"],
        "release_url": _release_cache.get("release_url"),
        "release_notes": _release_cache.get("release_notes"),
        "release_summary": _release_cache.get("release_summary"),
        "etag": _release_cache.get("etag"),
        "rate_limited": rate_limited,
        "stale": True,
    }


def _record_fetch_failure(reason: str, err: BaseException | None = None) -> None:
    """Log transient GitHub fetch failures quietly until repeated failures occur."""
    failures = int(_release_cache.get("consecutive_failures") or 0) + 1
    _release_cache["consecutive_failures"] = failures
    has_cache = bool(_release_cache.get("version"))
    detail = f": {err}" if err else ""
    if failures < GITHUB_LOG_WARN_THRESHOLD:
        _LOGGER.debug(
            "%s%s (attempt %d/%d, %s)",
            reason,
            detail,
            failures,
            GITHUB_LOG_WARN_THRESHOLD,
            "using cached release data" if has_cache else "no cached release yet",
        )
    else:
        _LOGGER.warning(
            "%s%s after %d consecutive failures (%s)",
            reason,
            detail,
            failures,
            "serving cached release data" if has_cache else "no cached release available",
        )


async def _fetch_latest_version_redirect(
    session: aiohttp.ClientSession,
) -> dict[str, Any] | None:
    """Resolve latest Tasmota release tag via GitHub HTML redirect (no API quota)."""
    try:
        async with asyncio.timeout(GITHUB_FETCH_TIMEOUT):
            async with session.head(
                GITHUB_RELEASE_PAGE, allow_redirects=False
            ) as response:
                location = response.headers.get("Location", "")
                if response.status in (301, 302, 303, 307, 308) and "/tag/" in location:
                    tag = location.rstrip("/").rsplit("/tag/", 1)[-1]
                    version = tag.lstrip("v")
                    if version:
                        _LOGGER.debug(
                            "Resolved latest Tasmota version via redirect: %s", version
                        )
                        same_ver = _release_cache.get("version") == version
                        return {
                            "version": version,
                            "release_url": location,
                            "release_notes": (
                                _release_cache.get("release_notes")
                                if same_ver
                                else None
                            ),
                            "release_summary": (
                                _release_cache.get("release_summary")
                                if same_ver
                                else None
                            ),
                            "etag": (
                                _release_cache.get("etag") if same_ver else None
                            ),
                            "rate_limited": False,
                            "stale": False,
                        }
    except (TimeoutError, aiohttp.ClientError) as err:
        _LOGGER.debug("GitHub redirect fallback failed for Tasmota release: %s", err)
    return None


async def _fetch_latest_release(
    hass: HomeAssistant,
    entry: ConfigEntry | None = None,
) -> dict[str, Any] | None:
    """Fetch latest Tasmota release info from GitHub with retry, backoff, ETag, and cache fallback."""
    session = async_get_clientsession(hass)
    etag = str(_release_cache.get("etag") or "")
    last_error: BaseException | None = None
    last_status: int | None = None

    try:
        for attempt in range(GITHUB_FETCH_MAX_RETRIES + 1):
            try:
                status, data, resp_headers = await async_github_api_get_json(
                    hass,
                    "/repos/arendst/Tasmota/releases/latest",
                    entry=entry,
                    etag=etag,
                    timeout=GITHUB_FETCH_TIMEOUT,
                    session=session,
                )
            except (TimeoutError, aiohttp.ClientError) as err:
                last_error = err
                if attempt < GITHUB_FETCH_MAX_RETRIES:
                    delay = GITHUB_RETRY_BASE_DELAY * (2**attempt)
                    _LOGGER.debug(
                        "Transient error fetching latest Tasmota release (%s); retrying in %.1fs (%d/%d)",
                        type(err).__name__,
                        delay,
                        attempt + 1,
                        GITHUB_FETCH_MAX_RETRIES,
                    )
                    await asyncio.sleep(delay)
                    continue
                raise UpdateFailedUnreachable(
                    f"Timeout or connection error fetching latest Tasmota release: {err}"
                ) from err

            last_status = status
            if status == 304 and _release_cache.get("version"):
                _LOGGER.debug("Tasmota release cache unchanged (HTTP 304)")
                _release_cache["consecutive_failures"] = 0
                return {
                    "version": _release_cache["version"],
                    "release_url": _release_cache.get("release_url"),
                    "release_notes": _release_cache.get("release_notes"),
                    "release_summary": _release_cache.get("release_summary"),
                    "etag": resp_headers.get("etag") or _release_cache.get("etag"),
                    "rate_limited": False,
                    "stale": False,
                }
            if status == 200 and isinstance(data, dict):
                tag = data.get("tag_name", "")
                version = tag.lstrip("v")
                release_url = data.get("html_url", GITHUB_RELEASE_PAGE)
                raw_notes = data.get("body", "")
                release_notes = normalize_release_notes(raw_notes, tag)
                release_summary = build_release_summary(release_notes)
                _release_cache["consecutive_failures"] = 0
                _LOGGER.debug(
                    "Fetched latest Tasmota release: %s (%s)",
                    version,
                    release_url,
                )
                return {
                    "version": version,
                    "release_url": release_url,
                    "release_notes": release_notes,
                    "release_summary": release_summary,
                    "etag": resp_headers.get("etag"),
                    "rate_limited": False,
                    "stale": False,
                }
            if status in (403, 429):
                _LOGGER.debug(
                    "GitHub API rate limit exceeded (status %s) when fetching Tasmota release; using redirect/cache fallback",
                    status,
                )
                redirect_info = await _fetch_latest_version_redirect(session)
                if redirect_info:
                    _release_cache["consecutive_failures"] = 0
                    return redirect_info
                cached = _cached_release_fallback(rate_limited=True)
                if cached is not None:
                    return cached
                return {"rate_limited": True, "stale": True}
            if status in GITHUB_RETRY_STATUSES and attempt < GITHUB_FETCH_MAX_RETRIES:
                delay = GITHUB_RETRY_BASE_DELAY * (2**attempt)
                _LOGGER.debug(
                    "GitHub API returned transient status %s; retrying in %.1fs (%d/%d)",
                    status,
                    delay,
                    attempt + 1,
                    GITHUB_FETCH_MAX_RETRIES,
                )
                await asyncio.sleep(delay)
                continue
            if status in GITHUB_RETRY_STATUSES or status == 0:
                raise UpdateFailedUnreachable(
                    f"GitHub API unreachable (status {status})"
                )

            _record_fetch_failure(
                f"GitHub API returned status {status} when fetching Tasmota release"
            )
            return _cached_release_fallback()
    except UpdateFailedUnreachable as err:
        redirect_info = await _fetch_latest_version_redirect(session)
        if redirect_info:
            _release_cache["consecutive_failures"] = 0
            return redirect_info
        reason = (
            "Timeout fetching latest Tasmota release from GitHub"
            if isinstance(last_error, TimeoutError)
            else f"Unreachable GitHub API while fetching latest Tasmota release (status={last_status})"
        )
        _record_fetch_failure(reason, last_error or err)
        return _cached_release_fallback()
    except Exception:  # noqa: BLE001
        _LOGGER.exception("Unexpected error fetching Tasmota release")
        return _cached_release_fallback()
    return None


def _parse_installed_version(version_str: str) -> str:
    """Parse installed version string, stripping suffixes like '(tasmota)'."""
    if not version_str:
        return ""
    # Version format: "14.3.0(tasmota)" -> "14.3.0"
    match = re.match(r"^([\d.]+)", version_str)
    return match.group(1) if match else version_str


async def async_setup_entry(
    hass: HomeAssistant,
    config_entry: ConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up Tasmota update dynamically through discovery."""

    async def _refresh_latest_release(_now: datetime | None = None) -> None:
        """Refresh the cached release info."""
        release_info = await _fetch_latest_release(hass, config_entry)
        _LOGGER.debug("Refresh latest release info: %s", release_info)
        _release_cache["last_check"] = _now
        if release_info:
            is_stale = bool(release_info.get("stale"))
            if not is_stale:
                prev_etag = _release_cache.get("etag")
                _release_cache.update(
                    {k: v for k, v in release_info.items() if k != "stale"}
                )
                if release_info.get("etag") is None and prev_etag:
                    _release_cache["etag"] = prev_etag
                _release_cache["last_success"] = _now
            else:
                _release_cache["rate_limited"] = bool(
                    release_info.get("rate_limited", False)
                )
            # Notify all update entities to refresh
            async_dispatcher_send(hass, f"{DOMAIN}_release_update", release_info)

    # Schedule initial fetch in background after startup to avoid blocking platform setup
    async def _async_delayed_initial_refresh() -> None:
        if not hass.is_running:
            from homeassistant.const import EVENT_HOMEASSISTANT_STARTED

            started = asyncio.Event()
            unsub = hass.bus.async_listen_once(
                EVENT_HOMEASSISTANT_STARTED, lambda _ev: started.set()
            )
            with suppress(TimeoutError):
                await asyncio.wait_for(started.wait(), timeout=120)
            if not started.is_set():
                unsub()
        await _refresh_latest_release()

    config_entry.async_create_background_task(
        hass,
        _async_delayed_initial_refresh(),
        f"{DOMAIN}_initial_release_fetch",
    )

    # Schedule periodic refresh (every 24 hours) and clean up on unload
    config_entry.async_on_unload(
        async_track_time_interval(hass, _refresh_latest_release, VERSION_CHECK_INTERVAL)
    )
    await async_setup_self_update(hass, config_entry, async_add_entities)

    @callback
    def async_discover(
        tasmota_entity: HATasmotaEntity, discovery_hash: DiscoveryHashType
    ) -> None:
        """Discover and add a Tasmota update."""
        _LOGGER.debug("Discovering Tasmota update entity: %s", discovery_hash)
        async_add_entities(
            [
                TasmotaUpdateEntity(
                    tasmota_entity=tasmota_entity, discovery_hash=discovery_hash
                )
            ]
        )

    hass.data[DATA_REMOVE_DISCOVER_COMPONENT.format(update.DOMAIN)] = (
        async_dispatcher_connect(
            hass,
            TASMOTA_DISCOVERY_ENTITY_NEW.format(update.DOMAIN),
            async_discover,
        )
    )


class TasmotaUpdateEntity(
    _TasmotaUpdateEntityPart1Mixin,
    TasmotaAvailability,
    TasmotaDiscoveryUpdate,
    TasmotaEntity,
    UpdateEntity,
):
    """Representation of a Tasmota update."""

    _tasmota_entity: TasmotaUpdate

    def __init__(self, **kwds: Any) -> None:
        """Initialize."""
        super().__init__(**kwds)
        self._attr_supported_features = (
            UpdateEntityFeature.INSTALL
            | UpdateEntityFeature.PROGRESS
            | UpdateEntityFeature.RELEASE_NOTES
            | UpdateEntityFeature.BACKUP
        )
        self._attr_title = "Tasmota"
        self._attr_installed_version: str | None = None  # type: ignore[assignment]
        self._installed_version_raw: str | None = None  # type: ignore[assignment]
        self._attr_latest_version = _release_cache.get("version")
        self._attr_release_url = _release_cache.get("release_url")
        self._attr_release_summary = _release_cache.get("release_summary")
        self._release_notes: str | None = _release_cache.get("release_notes")
        self._rate_limited: bool = _release_cache.get("rate_limited", False)
        self._update_in_progress: bool = False
        self._update_stage: str | None = None
        self._update_status: str | None = None
        self._update_percentage: int | None = None
        self._update_target_version: str | None = None
        self._saw_offline_during_update: bool = False
        self._saw_minimal_during_update: bool = False
        self._progress_unsub: CALLBACK_TYPE | None = None
        self._version_before_update: str | None = None
        self._suppress_availability_updates: bool = False
        self._update_started: datetime | None = None
        self._unsupported_reason: str | None = None

        # Note: The update process is async on the device side.
        # The device will reboot and come back with the new firmware.
        # _on_state_callback will detect when the device returns with the new version.
