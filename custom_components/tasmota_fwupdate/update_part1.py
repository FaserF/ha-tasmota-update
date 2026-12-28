"""Extracted methods (part 1) for TasmotaUpdateEntity."""
# mypy: ignore-errors

from __future__ import annotations

import logging
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Any

from homeassistant.components.update import UpdateEntityFeature
from homeassistant.core import callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.dispatcher import (
    async_dispatcher_connect,
)
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.util import dt as dt_util
from packaging.version import InvalidVersion, Version

from .const import DOMAIN
from .hatasmota import is_minimal_build, is_stock_build

_LOGGER = logging.getLogger(__name__)
GITHUB_RELEASES_URL = "https://api.github.com/repos/arendst/Tasmota/releases/latest"
GITHUB_RELEASE_PAGE = "https://github.com/arendst/Tasmota/releases/latest"
VERSION_CHECK_INTERVAL = timedelta(hours=24)
UPDATE_TIMEOUT = timedelta(minutes=8)
UPDATE_PROGRESS_INTERVAL = timedelta(seconds=5)
UPDATE_SAME_VERSION_GRACE = timedelta(seconds=45)
UPDATE_NO_OFFLINE_MAX_WAIT = timedelta(seconds=90)
UPGRADE_STEPS = [
    (Version("3.9.0"), None),  # Very old - manual upgrade required
    (Version("4.0.0"), None),  # Very old - manual upgrade required
    (Version("5.14.0"), "http://ota.tasmota.com/tasmota/release_5.14.0/sonoff.bin"),
    (Version("6.7.1"), "http://ota.tasmota.com/tasmota/release_6.7.1/sonoff.bin"),
    (Version("7.2.0"), "http://ota.tasmota.com/tasmota/release-7.2.0/tasmota.bin"),
    (Version("8.5.1"), "http://ota.tasmota.com/tasmota/release-8.5.1/tasmota.bin"),
    (Version("9.1.0"), "http://ota.tasmota.com/tasmota/release-9.1.0/tasmota.bin.gz"),
]
_release_cache: dict[str, Any] = {
    "version": None,
    "release_url": None,
    "release_summary": None,
    "release_notes": None,
    "last_check": None,
    "rate_limited": False,
}


class _TasmotaUpdateEntityPart1Mixin:
    """Mixin part 1 for TasmotaUpdateEntity."""

    if TYPE_CHECKING:
        _tasmota_entity: Any
        _update_stage: Any
        _update_status: Any
        _update_percentage: Any
        _update_target_version: Any
        _version_before_update: Any
        _update_started: Any
        _progress_unsub: Any
        _in_progress_since: Any
        _last_progress_msg: Any
        _attr_in_progress: Any
        _attr_latest_version: Any
        _attr_installed_version: Any
        _attr_release_summary: Any
        entity_id: Any
        hass: Any
        async_on_remove: Any
        async_write_ha_state: Any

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

    def version_is_newer(self, latest_version: str, installed_version: str) -> bool:
        """Prevent false downgrade prompts when device runs a newer or dev build."""
        from .update_base import version_is_newer as _base_version_is_newer

        return _base_version_is_newer(latest_version, installed_version)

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
        from .update import _parse_installed_version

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
            msg = (
                f"Cannot auto-upgrade from version {self._attr_installed_version} - "
                f"manual upgrade to at least {next_target} required"
            )
            _LOGGER.error(msg)
            raise HomeAssistantError(msg)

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
        self.async_write_ha_state()  # type: ignore[attr-defined]

        _LOGGER.info(
            "Initiating Tasmota firmware update for entity '%s' (Device: %s): Current=%s, Target=%s, OtaUrl=%s",
            self.entity_id,  # type: ignore[attr-defined]
            getattr(self._tasmota_entity, "_cfg", None)  # type: ignore[attr-defined]
            and self._tasmota_entity._cfg.mac,  # type: ignore[attr-defined]
            self._version_before_update,
            next_target or "latest",
            url or "Default (configured on device)",
        )

        # Update firmware with the appropriate URL
        # If url is provided, use it; otherwise use None for default OTA URL
        await self._tasmota_entity.update_firmware(url)  # type: ignore[attr-defined]
