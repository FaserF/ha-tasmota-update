"""Support for Tasmota updates."""
# mypy: ignore-errors

from __future__ import annotations

import asyncio
import logging
import re
from datetime import datetime, timedelta
from typing import Any

import aiohttp
from homeassistant.components import update
from homeassistant.components.update import UpdateEntity, UpdateEntityFeature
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

from .const import DATA_REMOVE_DISCOVER_COMPONENT, DOMAIN
from .discovery import TASMOTA_DISCOVERY_ENTITY_NEW
from .entity import TasmotaAvailability, TasmotaDiscoveryUpdate, TasmotaEntity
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
    "rate_limited": False,
}


async def _fetch_latest_version_redirect(
    session: aiohttp.ClientSession,
) -> dict[str, Any] | None:
    """Resolve latest Tasmota release tag via GitHub HTML redirect (no API quota)."""
    try:
        async with asyncio.timeout(10):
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
                        return {
                            "version": version,
                            "release_url": location,
                            "release_notes": _release_cache.get("release_notes"),
                            "release_summary": _release_cache.get("release_summary"),
                            "rate_limited": False,
                        }
    except (TimeoutError, aiohttp.ClientError) as err:
        _LOGGER.debug("GitHub redirect fallback failed for Tasmota release: %s", err)
    return None


async def _fetch_latest_release(hass: HomeAssistant) -> dict[str, Any] | None:
    """Fetch the latest Tasmota release info from GitHub with ETag and redirect fallback.

    Uses Home Assistant's shared aiohttp session for efficiency and proper cleanup.
    """
    try:
        session = async_get_clientsession(hass)
        headers: dict[str, str] = {"Accept": "application/vnd.github.v3+json"}
        if _release_cache.get("etag"):
            headers["If-None-Match"] = str(_release_cache["etag"])
        async with asyncio.timeout(10):
            async with session.get(GITHUB_RELEASES_URL, headers=headers) as response:
                if response.status == 304 and _release_cache.get("version"):
                    _LOGGER.debug("Tasmota release cache unchanged (HTTP 304)")
                    return {
                        "version": _release_cache["version"],
                        "release_url": _release_cache.get("release_url"),
                        "release_notes": _release_cache.get("release_notes"),
                        "release_summary": _release_cache.get("release_summary"),
                        "etag": response.headers.get("ETag")
                        or _release_cache.get("etag"),
                        "rate_limited": False,
                    }
                if response.status == 200:
                    data = await response.json()
                    tag = data.get("tag_name", "")
                    version = tag.lstrip("v")
                    release_url = data.get("html_url", GITHUB_RELEASE_PAGE)
                    raw_notes = data.get("body", "")
                    release_notes = normalize_release_notes(raw_notes, tag)
                    release_summary = build_release_summary(release_notes)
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
                        "etag": response.headers.get("ETag"),
                        "rate_limited": False,
                    }
                if response.status in (403, 429):
                    _LOGGER.debug(
                        "GitHub API rate limit exceeded (status %s) when fetching Tasmota release; using redirect/cache fallback",
                        response.status,
                    )
                    redirect_info = await _fetch_latest_version_redirect(session)
                    if redirect_info:
                        return redirect_info
                    if _release_cache.get("version"):
                        return {
                            **_release_cache,
                            "rate_limited": True,
                        }
                    return {"rate_limited": True}

                _LOGGER.warning(
                    "GitHub API returned status %s when fetching Tasmota release",
                    response.status,
                )
    except TimeoutError:
        _LOGGER.warning("Timeout fetching latest Tasmota release from GitHub")
    except aiohttp.ClientError as err:
        _LOGGER.warning("Error fetching latest Tasmota release: %s", err)
    except Exception:  # noqa: BLE001
        _LOGGER.exception("Unexpected error fetching Tasmota release")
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
        release_info = await _fetch_latest_release(hass)
        _LOGGER.debug("Refresh latest release info: %s", release_info)
        if release_info:
            _release_cache.update(release_info)
            _release_cache["last_check"] = _now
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
            try:
                await asyncio.wait_for(started.wait(), timeout=120)
            except TimeoutError:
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
