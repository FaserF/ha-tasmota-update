"""Tests for Tasmota firmware update release notes and OTA state machine."""

from __future__ import annotations

import importlib.util
import sys
import types
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch


def _ensure_ha_stubs() -> None:
    """Install minimal homeassistant stubs when running outside a full HA env."""
    root = str(Path(__file__).resolve().parent.parent)
    if root not in sys.path:
        sys.path.insert(0, root)
    if importlib.util.find_spec("homeassistant") is not None:
        return

    def _mod(name: str, attrs: dict[str, object] | None = None) -> types.ModuleType:
        mod = types.ModuleType(name)
        if attrs:
            for k, v in attrs.items():
                setattr(mod, k, v)
        sys.modules[name] = mod
        return mod

    class _Entity:
        pass

    class _UpdateEntity(_Entity):
        @property
        def installed_version(self) -> str | None:
            return getattr(self, "_attr_installed_version", None)

    class _UpdateEntityFeature:
        INSTALL = 1
        PROGRESS = 4
        RELEASE_NOTES = 16

    class _Platform:
        UPDATE = "update"

    _mod("homeassistant")
    _mod("homeassistant.const", {"Platform": _Platform})
    _mod("homeassistant.components")
    _mod(
        "homeassistant.components.mqtt",
        {
            "async_subscribe_connection_status": MagicMock(return_value=MagicMock()),
            "is_connected": MagicMock(return_value=True),
            "ReceiveMessage": object,
        },
    )
    _mod(
        "homeassistant.components.update",
        {
            "DOMAIN": "update",
            "UpdateEntity": _UpdateEntity,
            "UpdateEntityFeature": _UpdateEntityFeature,
        },
    )
    _mod("homeassistant.config_entries", {"ConfigEntry": object})
    _mod(
        "homeassistant.core",
        {
            "CALLBACK_TYPE": object,
            "HomeAssistant": object,
            "callback": lambda fn: fn,
        },
    )
    _mod("homeassistant.helpers")
    _mod(
        "homeassistant.helpers.aiohttp_client", {"async_get_clientsession": MagicMock()}
    )
    _mod(
        "homeassistant.helpers.device_registry",
        {
            "CONNECTION_NETWORK_MAC": "mac",
            "DeviceInfo": dict,
        },
    )
    _mod(
        "homeassistant.helpers.dispatcher",
        {
            "async_dispatcher_connect": MagicMock(return_value=MagicMock()),
            "async_dispatcher_send": MagicMock(),
        },
    )
    _mod("homeassistant.helpers.entity", {"Entity": _Entity})
    _mod(
        "homeassistant.helpers.entity_platform",
        {
            "AddConfigEntryEntitiesCallback": object,
        },
    )
    _mod("homeassistant.helpers.event", {"async_track_time_interval": MagicMock()})
    _mod("homeassistant.util")
    _mod("homeassistant.util.dt", {"utcnow": lambda: datetime.now(UTC)})
    root = str(Path(__file__).resolve().parent.parent)
    if root not in sys.path:
        sys.path.insert(0, root)
    # Minimal package shell for custom_components.tasmota_fwupdate so __init__.py
    # isn't executed when testing update.py/release_notes.py in isolation.
    cc_pkg = _mod("custom_components")
    cc_pkg.__path__ = [str(Path(root) / "custom_components")]
    tf_pkg = _mod("custom_components.tasmota_fwupdate")
    tf_pkg.__path__ = [str(Path(root) / "custom_components" / "tasmota_fwupdate")]
    _mod(
        "custom_components.tasmota_fwupdate.discovery",
        {
            "TASMOTA_DISCOVERY_ENTITY_NEW": "tasmota_new_{}",
            "TASMOTA_DISCOVERY_ENTITY_UPDATED": "tasmota_updated_{}_{}",
            "clear_discovery_hash": MagicMock(),
            "set_discovery_hash": MagicMock(),
        },
    )


_ensure_ha_stubs()

from custom_components.tasmota_fwupdate.hatasmota.update import (  # noqa: E402
    is_minimal_build,
    is_stock_build,
)
from custom_components.tasmota_fwupdate.release_notes import (  # noqa: E402
    build_release_summary,
    normalize_release_notes,
)
from custom_components.tasmota_fwupdate.update import (  # noqa: E402
    UPDATE_TIMEOUT,
    TasmotaUpdateEntity,
)


def test_is_minimal_build() -> None:
    """Detect all Tasmota intermediate minimal build variants."""
    assert is_minimal_build("16.1.0(minimal)") is True
    assert is_minimal_build("16.1.0(release-minimal)") is True
    assert is_minimal_build("15.6.0(tasmota-minimal)") is True
    assert is_minimal_build("15.6.0(tasmota32-minimal)") is True
    assert is_minimal_build("16.1.0(tasmota)") is False
    assert is_minimal_build("16.1.0(release-tasmota)") is False
    assert is_minimal_build("16.1.0(tasmota-DE)") is False
    assert is_minimal_build("custom-build") is False
    assert is_stock_build("16.1.0(minimal)") is False


def test_normalize_release_notes_picture_and_relative_images() -> None:
    """Convert <picture> blocks and relative URLs to raw GitHub image links."""
    raw = (
        "<picture>\n"
        '  <source media="(prefers-color-scheme: dark)" '
        'srcset="./tools/logo/TASMOTA_FullLogo_Vector_White.svg">\n'
        '  <img alt="Logo" src="./tools/logo/TASMOTA_FullLogo_Vector.svg" '
        'align="right" height="76">\n'
        "</picture>\n\n"
        "# RELEASE NOTES\n\n"
        "Inline relative: ![Diagram](./docs/img/diagram.png)\n"
        "HTML img: <img alt='Photo' src='tools/photo.png'>\n"
        "Absolute: ![Badge](https://example.com/badge.svg)\n"
    )
    result = normalize_release_notes(raw, "v16.1.0")
    assert "<picture" not in result
    assert "<source" not in result
    assert (
        "![Logo](https://raw.githubusercontent.com/arendst/Tasmota/v16.1.0/"
        "tools/logo/TASMOTA_FullLogo_Vector.svg)" in result
    )
    assert (
        "![Diagram](https://raw.githubusercontent.com/arendst/Tasmota/v16.1.0/"
        "docs/img/diagram.png)" in result
    )
    assert (
        "![Photo](https://raw.githubusercontent.com/arendst/Tasmota/v16.1.0/"
        "tools/photo.png)" in result
    )
    assert "![Badge](https://example.com/badge.svg)" in result

    summary = build_release_summary(result)
    assert summary.startswith("RELEASE NOTES")
    assert "<picture" not in summary


def _make_entity() -> TasmotaUpdateEntity:
    """Create a TasmotaUpdateEntity with mocked HA and MQTT dependencies."""
    tasmota_entity = MagicMock()
    tasmota_entity.unique_id = "AABBCCDDEEFF_update"
    tasmota_entity.mac = "AA:BB:CC:DD:EE:FF"
    tasmota_entity.name = "Firmware"
    tasmota_entity.deep_sleep_enabled = False
    tasmota_entity.poll_status = AsyncMock()
    tasmota_entity.update_firmware = AsyncMock()
    tasmota_entity._cfg = MagicMock(mac="AA:BB:CC:DD:EE:FF")

    entity = TasmotaUpdateEntity(
        tasmota_entity=tasmota_entity,
        discovery_hash=("tasmota", "AABBCCDDEEFF", "update"),
    )
    entity.hass = MagicMock()
    entity.entity_id = "update.test_tasmota"
    entity.async_write_ha_state = MagicMock()
    entity._attr_latest_version = "16.1.0"
    entity._available = True
    entity._on_state_callback("15.6.0(tasmota)")
    return entity


async def test_two_stage_ota_stays_available_through_minimal() -> None:
    """Entity must not flap unavailable/unsupported across minimal intermediate reboot."""
    entity = _make_entity()
    t0 = datetime(2026, 12, 19, 12, 0, 0, tzinfo=UTC)
    unsub = MagicMock()

    with (
        patch(
            "custom_components.tasmota_fwupdate.update_part1.async_track_time_interval",
            return_value=unsub,
        ),
        patch(
            "custom_components.tasmota_fwupdate.update_part1.dt_util.utcnow",
            return_value=t0,
        ),
    ):
        await entity.async_install("16.1.0", False)

        assert entity.in_progress is True
        assert entity.available is True
        assert entity.update_percentage == 5
        assert entity.extra_state_attributes["update_stage"] == "starting"
        entity._tasmota_entity.update_firmware.assert_awaited_once_with(None)

        # Duplicate install click ignored
        await entity.async_install("16.1.0", False)
        assert entity._tasmota_entity.update_firmware.await_count == 1

    # Early stale Status 2 echo right after Upgrade 1
    with patch(
        "custom_components.tasmota_fwupdate.update_part1.dt_util.utcnow",
        return_value=t0 + timedelta(seconds=10),
    ):
        entity._on_state_callback("15.6.0(tasmota)")
        assert entity.in_progress is True
        assert entity.available is True

    # Device goes offline for first reboot -> stays available
    with patch(
        "custom_components.tasmota_fwupdate.update_part1.dt_util.utcnow",
        return_value=t0 + timedelta(seconds=30),
    ):
        await entity.availability_updated(False)
        assert entity.available is True
        assert entity.in_progress is True
        assert entity.extra_state_attributes["update_stage"] == "rebooting"

    # Device reconnects -> MUST poll Status 2
    with patch(
        "custom_components.tasmota_fwupdate.update_part1.dt_util.utcnow",
        return_value=t0 + timedelta(seconds=55),
    ):
        await entity.availability_updated(True)
        entity._tasmota_entity.poll_status.assert_awaited_once()
        assert entity.available is True
        assert entity.extra_state_attributes["update_stage"] == "verifying"

    # Device reports minimal intermediate image -> stays in_progress, available, no error
    with patch(
        "custom_components.tasmota_fwupdate.update_part1.dt_util.utcnow",
        return_value=t0 + timedelta(seconds=60),
    ):
        entity._on_state_callback("16.1.0(minimal)")
        assert entity.in_progress is True
        assert entity.available is True
        assert entity._unsupported_reason is None
        assert entity.installed_version == "15.6.0"
        assert entity.extra_state_attributes["update_stage"] == "minimal"
        assert "minimal" in entity.extra_state_attributes["update_status"].lower()

    # Second reboot (minimal -> full)
    with patch(
        "custom_components.tasmota_fwupdate.update_part1.dt_util.utcnow",
        return_value=t0 + timedelta(seconds=95),
    ):
        await entity.availability_updated(False)
        assert entity.available is True
        assert entity.in_progress is True

    with patch(
        "custom_components.tasmota_fwupdate.update_part1.dt_util.utcnow",
        return_value=t0 + timedelta(seconds=120),
    ):
        await entity.availability_updated(True)
        assert entity._tasmota_entity.poll_status.await_count == 2

    # Final full firmware arrives -> clean completion
    with patch(
        "custom_components.tasmota_fwupdate.update_part1.dt_util.utcnow",
        return_value=t0 + timedelta(seconds=125),
    ):
        entity._on_state_callback("16.1.0(tasmota)")
        assert entity.in_progress is False
        assert entity.update_percentage is None
        assert entity.installed_version == "16.1.0"
        assert entity._unsupported_reason is None
        assert entity.available is True
        assert entity.extra_state_attributes == {}
        unsub.assert_called_once()


async def test_update_timeout_clears_state_and_restores_availability() -> None:
    """Progress tick timeout clears update state and restores real availability."""
    entity = _make_entity()
    t0 = datetime(2026, 12, 19, 12, 0, 0, tzinfo=UTC)
    unsub = MagicMock()

    with (
        patch(
            "custom_components.tasmota_fwupdate.update_part1.async_track_time_interval",
            return_value=unsub,
        ),
        patch(
            "custom_components.tasmota_fwupdate.update_part1.dt_util.utcnow",
            return_value=t0,
        ),
    ):
        await entity.async_install("16.1.0", False)

    # Device goes offline and never returns
    with patch(
        "custom_components.tasmota_fwupdate.update_part1.dt_util.utcnow",
        return_value=t0 + timedelta(seconds=20),
    ):
        await entity.availability_updated(False)
        assert entity.available is True

    # After UPDATE_TIMEOUT, progress tick finishes update and reveals real availability
    with patch(
        "custom_components.tasmota_fwupdate.update_part1.dt_util.utcnow",
        return_value=t0 + UPDATE_TIMEOUT + timedelta(seconds=5),
    ):
        entity._on_progress_tick()
        assert entity.in_progress is False
        assert entity.available is False
        assert entity.update_percentage is None
        unsub.assert_called_once()
