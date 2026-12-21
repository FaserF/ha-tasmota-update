"""Support for Tasmota updates."""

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
from homeassistant.util import dt as dt_util
from packaging.version import InvalidVersion, Version

from .const import DATA_REMOVE_DISCOVER_COMPONENT, DOMAIN
from .discovery import TASMOTA_DISCOVERY_ENTITY_NEW
from .entity import TasmotaAvailability, TasmotaDiscoveryUpdate, TasmotaEntity
from .hatasmota import TasmotaUpdate, is_minimal_build, is_stock_build
from .hatasmota.entity import TasmotaEntity as HATasmotaEntity
from .hatasmota.models import DiscoveryHashType
from .release_notes import build_release_summary, normalize_release_notes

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
    "last_check": None,
    "rate_limited": False,
}


async def _fetch_latest_release(hass: HomeAssistant) -> dict[str, Any] | None:
    """Fetch the latest Tasmota release info from GitHub.

    Uses Home Assistant's shared aiohttp session for efficiency and proper cleanup.
    """
    try:
        session = async_get_clientsession(hass)
        async with asyncio.timeout(10):
            response = await session.get(
                GITHUB_RELEASES_URL,
                headers={"Accept": "application/vnd.github.v3+json"},
            )
            if response.status == 200:
                data = await response.json()
                tag = data.get("tag_name", "")
                # Strip 'v' prefix if present (e.g., "v14.3.0" -> "14.3.0")
                version = tag.lstrip("v")

                # Get release URL
                release_url = data.get("html_url", GITHUB_RELEASE_PAGE)

                # Get release body (full changelog in Markdown) and fix image URLs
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
                    "rate_limited": False,
                }
            if response.status == 403:
                _LOGGER.warning(
                    "GitHub API rate limit exceeded (status 403) when fetching Tasmota release"
                )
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
        self._attr_installed_version: str | None = None
        self._installed_version_raw: str | None = None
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

    def _get_next_upgrade_target(self) -> tuple[str | None, str | None]:
        """Calculate next upgrade target version and URL (staged path for old FW)."""
        if not self._attr_installed_version:
            return None, None

        try:
            current = Version(self._attr_installed_version)
        except InvalidVersion:
            _LOGGER.warning(
                "Cannot parse installed version: %s", self._attr_installed_version
            )
            return None, None

        for target_version, url in UPGRADE_STEPS:
            if current < target_version:
                return str(target_version), url

        # Version >= 9.1.0: safe to upgrade directly. Do NOT set OtaUrl –
        # let the device use its own stored, architecture-correct OtaUrl.
        return self._attr_latest_version, None

    @property
    def latest_version(self) -> str | None:
        """Return the latest version, considering staged upgrade path for old devices."""
        if not self._attr_installed_version:
            return self._attr_latest_version

        next_target, url = self._get_next_upgrade_target()

        # If next target is different from actual latest, show the intermediate step
        if next_target and next_target != self._attr_latest_version:
            return next_target

        if self._attr_latest_version is None and self._rate_limited:
            return self._attr_installed_version

        return self._attr_latest_version

    @property
    def in_progress(self) -> bool | None:
        """Return if update is in progress."""
        return self._update_in_progress

    @property
    def update_percentage(self) -> int | None:
        """Return approximate update progress percentage while updating."""
        if not self._update_in_progress:
            return None
        return self._update_percentage

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return extra state attributes with live OTA update status."""
        attrs: dict[str, Any] = {}
        if self._update_in_progress:
            attrs["update_stage"] = self._update_stage
            attrs["update_status"] = self._update_status
            if self._update_target_version:
                attrs["update_target_version"] = self._update_target_version
        return attrs

    def _compute_progress_estimate(self) -> tuple[str, str, int]:
        """Compute approximate update stage, status message, and percentage."""
        elapsed = (
            (dt_util.utcnow() - self._update_started).total_seconds()
            if self._update_started
            else 0.0
        )
        if self._update_stage == "verifying":
            return "verifying", "Verifying installed firmware version...", 95
        if self._saw_minimal_during_update:
            if self._saw_offline_during_update and self._update_stage == "rebooting":
                pct = min(92, 78 + int(elapsed / 15))
                return "rebooting", "Device rebooting after full firmware flash...", pct
            pct = min(75, 55 + int(elapsed / 10))
            return (
                "minimal",
                "Minimal firmware installed — downloading full firmware...",
                pct,
            )
        if self._saw_offline_during_update:
            pct = min(90, 70 + int(elapsed / 12))
            return "rebooting", "Device rebooting and reconnecting...", pct
        if elapsed < 10:
            return "starting", "Starting firmware update...", min(15, 5 + int(elapsed))
        pct = min(48, 15 + int((elapsed - 10) * 0.8))
        return "downloading", "Downloading & flashing firmware...", pct

    def _finish_update(self, *, reason: str) -> None:
        """Clear update state, cancel timer, and stop suppressing availability."""
        _LOGGER.debug("Finishing OTA update state (%s)", reason)
        self._update_in_progress = False
        self._suppress_availability_updates = False
        self._update_stage = None
        self._update_status = None
        self._update_percentage = None
        self._update_target_version = None
        self._saw_offline_during_update = False
        self._saw_minimal_during_update = False
        self._version_before_update = None
        self._update_started = None
        if self._progress_unsub is not None:
            self._progress_unsub()
            self._progress_unsub = None

    @callback
    def _on_progress_tick(self, _now: datetime | None = None) -> None:
        """Advance approximate progress and enforce timeout during update."""
        if not self._update_in_progress or not self._update_started:
            return
        if dt_util.utcnow() - self._update_started > UPDATE_TIMEOUT:
            _LOGGER.warning("Firmware update timed out after %s", UPDATE_TIMEOUT)
            self._finish_update(reason="timeout")
            self.async_write_ha_state()
            return
        self._update_stage, self._update_status, self._update_percentage = (
            self._compute_progress_estimate()
        )
        self.async_write_ha_state()

    @property
    def supported_features(self) -> UpdateEntityFeature:
        """Return supported features."""
        features = UpdateEntityFeature.RELEASE_NOTES | UpdateEntityFeature.PROGRESS
        if self._unsupported_reason is None:
            features |= UpdateEntityFeature.INSTALL
        return features

    @property
    def available(self) -> bool:
        """Return True if entity is available."""
        # During update, stay available even if device is temporarily offline
        if self._update_in_progress:
            return True
        return super().available

    async def availability_updated(self, available: bool) -> None:
        """Handle updated availability, suppressing flaps while polling on reconnect."""
        if self._suppress_availability_updates:
            self._available = available
            if not available:
                self._saw_offline_during_update = True
                self._update_stage = "rebooting"
                self._update_stage, self._update_status, self._update_percentage = (
                    self._compute_progress_estimate()
                )
                _LOGGER.debug(
                    "Device went offline during firmware update; keeping entity available"
                )
                self.async_write_ha_state()
            else:
                _LOGGER.debug(
                    "Device reconnected during firmware update; polling Status 2"
                )
                if self._saw_offline_during_update:
                    self._update_stage = "verifying"
                    self._update_status = "Verifying installed firmware version..."
                    self._update_percentage = 95
                    self.async_write_ha_state()
                await self._tasmota_entity.poll_status()
            return
        await super().availability_updated(available)

    async def async_release_notes(self) -> str | None:
        """Return the release notes (changelog) from GitHub.

        If a staged upgrade is required or if the update is unsupported,
        prepend a warning.
        """
        notes = self._release_notes or ""
        warning = ""

        if self._unsupported_reason:
            warning = f"⚠️ **Update disabled**\n\n{self._unsupported_reason}\n\n---\n\n"
        elif self._attr_installed_version:
            next_target, url = self._get_next_upgrade_target()
            if next_target and next_target != self._attr_latest_version:
                if url is None:
                    # Very old firmware - manual upgrade required
                    warning = (
                        f"⚠️ **Manual upgrade required!**\n\n"
                        f"Your current firmware ({self._attr_installed_version}) is too old "
                        f"for automatic OTA updates. Please upgrade manually to at least "
                        f"version {next_target} before using this update feature.\n\n"
                        f"---\n\n"
                    )
                else:
                    # Staged upgrade
                    warning = (
                        f"ℹ️ **Staged upgrade required**\n\n"
                        f"Your firmware ({self._attr_installed_version}) requires a staged "
                        f"upgrade path. This update will first upgrade to version {next_target}. "
                        f"You will need to run the update multiple times to reach the latest version.\n\n"
                        f"---\n\n"
                    )

        return warning + notes

    async def async_added_to_hass(self) -> None:
        """Subscribe to Tasmota updates."""
        await super().async_added_to_hass()
        self._tasmota_entity.set_on_state_callback(self._on_state_callback)
        await self._tasmota_entity.poll_status()

        # Subscribe to release updates
        self.async_on_remove(
            async_dispatcher_connect(
                self.hass,
                f"{DOMAIN}_release_update",
                self._on_release_update,
            )
        )

    async def async_will_remove_from_hass(self) -> None:
        """Clean up progress timer when removed."""
        if self._progress_unsub is not None:
            self._progress_unsub()
            self._progress_unsub = None
        await super().async_will_remove_from_hass()

    @callback
    def _on_release_update(self, release_info: dict[str, Any]) -> None:
        """Handle release info update from coordinator."""
        if "version" in release_info:
            self._attr_latest_version = release_info.get("version")
        if "release_url" in release_info:
            self._attr_release_url = release_info.get("release_url")
        if "release_summary" in release_info:
            self._attr_release_summary = release_info.get("release_summary")
        if "release_notes" in release_info:
            self._release_notes = release_info.get("release_notes")
        self._rate_limited = release_info.get("rate_limited", False)
        self.async_write_ha_state()

    @callback
    def _on_state_callback(self, version: str) -> None:
        """Update the version while keeping intermediate OTA stages stable."""
        self._installed_version_raw = version
        new_version = _parse_installed_version(version)

        # Check for update timeout
        if self._update_in_progress and self._update_started:
            elapsed = dt_util.utcnow() - self._update_started
            if elapsed > UPDATE_TIMEOUT:
                _LOGGER.warning("Firmware update timed out after %s", UPDATE_TIMEOUT)
                self._finish_update(reason="timeout")
            elif is_minimal_build(version):
                # Intermediate minimal firmware: keep update running and do not flap
                # to "unavailable" or "Custom firmware detected".
                self._saw_minimal_during_update = True
                self._saw_offline_during_update = False
                self._update_stage = "minimal"
                self._update_stage, self._update_status, self._update_percentage = (
                    self._compute_progress_estimate()
                )
                _LOGGER.info(
                    "Tasmota '%s' booted minimal image (%s); continuing OTA",
                    self.entity_id,
                    version,
                )
                self.async_write_ha_state()
                return
            elif new_version and new_version != self._version_before_update:
                _LOGGER.info(
                    "Tasmota firmware update completed: %s -> %s",
                    self._version_before_update,
                    new_version,
                )
                self._finish_update(reason="completed")
            elif new_version:
                # Ignore stale/pre-reboot Status 2 echo matching old version.
                if elapsed < UPDATE_SAME_VERSION_GRACE or (
                    not self._saw_offline_during_update
                    and not self._saw_minimal_during_update
                    and elapsed < UPDATE_NO_OFFLINE_MAX_WAIT
                ):
                    _LOGGER.debug(
                        "Ignoring pre-reboot Status 2 echo (%s) during active update",
                        version,
                    )
                    self.async_write_ha_state()
                    return
                _LOGGER.warning(
                    "Device back online after update with unchanged version: %s",
                    new_version,
                )
                self._finish_update(reason="unchanged_version")

        self._attr_installed_version = new_version

        # Evaluate support status using raw version (contains variant info).
        self._unsupported_reason = None
        if version and not self._update_in_progress:
            if not is_stock_build(version):
                self._unsupported_reason = (
                    "Automatic updates are only supported for official Tasmota builds. "
                    "Custom firmware detected."
                )
            elif new_version:
                next_target, url = self._get_next_upgrade_target()
                if (
                    next_target
                    and url is None
                    and next_target != self._attr_latest_version
                ):
                    self._unsupported_reason = (
                        f"Your current firmware ({new_version}) is too old for automatic OTA updates. "
                        f"Manual upgrade to at least version {next_target} required."
                    )

        self.async_write_ha_state()

    async def async_install(
        self, version: str | None, backup: bool, **kwargs: Any
    ) -> None:
        """Install an update with staged upgrade support for old firmware."""
        if self._update_in_progress:
            _LOGGER.debug(
                "Update already in progress for '%s'; ignoring duplicate request",
                self.entity_id,
            )
            return

        # Get the appropriate upgrade target and URL
        next_target, url = self._get_next_upgrade_target()

        # Block if firmware is too old for auto-OTA (staged step with no URL = manual required).
        # This does NOT apply to current firmware (>= 9.1.0) where url=None intentionally means
        # "send Upgrade 1 only, let device use its own OtaUrl".
        if url is None and next_target and next_target != self._attr_latest_version:
            _LOGGER.error(
                "Cannot auto-upgrade from version %s - manual upgrade to at least %s required",
                self._attr_installed_version,
                next_target,
            )
            return

        if next_target and next_target != self._attr_latest_version:
            _LOGGER.info(
                "Staged upgrade: updating from %s to intermediate version %s",
                self._attr_installed_version,
                next_target,
            )

        # Store current version and start smooth progress tracking
        self._version_before_update = self._attr_installed_version
        self._update_target_version = next_target or self._attr_latest_version
        self._update_in_progress = True
        self._suppress_availability_updates = True
        self._saw_offline_during_update = False
        self._saw_minimal_during_update = False
        self._update_started = dt_util.utcnow()
        self._update_stage = "starting"
        self._update_status = "Starting firmware update..."
        self._update_percentage = 5
        if self._progress_unsub is not None:
            self._progress_unsub()
        self._progress_unsub = async_track_time_interval(
            self.hass, self._on_progress_tick, UPDATE_PROGRESS_INTERVAL
        )
        self.async_write_ha_state()

        _LOGGER.info(
            "Initiating Tasmota firmware update for entity '%s' (Device: %s): Current=%s, Target=%s, OtaUrl=%s",
            self.entity_id,
            getattr(self._tasmota_entity, "_cfg", None)
            and self._tasmota_entity._cfg.mac,
            self._version_before_update,
            next_target or "latest",
            url or "Default (configured on device)",
        )

        # Update firmware with the appropriate URL
        # If url is provided, use it; otherwise use None for default OTA URL
        await self._tasmota_entity.update_firmware(url)

        # Note: The update process is async on the device side.
        # The device will reboot and come back with the new firmware.
        # _on_state_callback will detect when the device returns with the new version.
