"""Regression tests for GitHub release resilience, diagnostics redaction, and split modules."""

from __future__ import annotations

import logging
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from custom_components.tasmota_fwupdate import diagnostics
from custom_components.tasmota_fwupdate.hatasmota import sensor, sensor_maps
from custom_components.tasmota_fwupdate.update import (
    GITHUB_LOG_WARN_THRESHOLD,
    _fetch_latest_release,
    _release_cache,
)


def _reset_cache(**overrides: object) -> None:
    _release_cache.clear()
    _release_cache.update(
        {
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
    )
    _release_cache.update(overrides)


@pytest.mark.asyncio
async def test_fetch_latest_release_retries_transient_timeout_silently(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A single transient timeout should retry and succeed without WARNING logs."""
    _reset_cache()
    hass = MagicMock()
    api_mock = AsyncMock(
        side_effect=[
            TimeoutError("slow github"),
            (
                200,
                {
                    "tag_name": "v16.2.0",
                    "html_url": "https://github.com/arendst/Tasmota/releases/tag/v16.2.0",
                    "body": "Release notes",
                },
                {"etag": '"abc"'},
            ),
        ]
    )
    with (
        caplog.at_level(logging.WARNING),
        patch(
            "custom_components.tasmota_fwupdate.update.async_get_clientsession",
            return_value=MagicMock(),
        ),
        patch(
            "custom_components.tasmota_fwupdate.update.async_github_api_get_json",
            api_mock,
        ),
        patch(
            "custom_components.tasmota_fwupdate.update.asyncio.sleep",
            new_callable=AsyncMock,
        ),
    ):
        result = await _fetch_latest_release(hass)

    assert result is not None
    assert result["version"] == "16.2.0"
    assert result["etag"] == '"abc"'
    assert result["stale"] is False
    assert api_mock.await_count == 2
    assert not [r for r in caplog.records if r.levelno >= logging.WARNING]


@pytest.mark.asyncio
async def test_fetch_latest_release_degrades_to_cache_and_gates_warning(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Repeated timeouts serve cached release data quietly until threshold is met."""
    _reset_cache(
        version="16.1.0",
        release_url="https://github.com/arendst/Tasmota/releases/tag/v16.1.0",
        release_notes="cached notes",
        release_summary="cached summary",
        etag='"etag-1"',
    )
    hass = MagicMock()
    api_mock = AsyncMock(side_effect=TimeoutError("network down"))
    redirect_mock = AsyncMock(return_value=None)

    with (
        caplog.at_level(logging.WARNING),
        patch(
            "custom_components.tasmota_fwupdate.update.async_get_clientsession",
            return_value=MagicMock(),
        ),
        patch(
            "custom_components.tasmota_fwupdate.update.async_github_api_get_json",
            api_mock,
        ),
        patch(
            "custom_components.tasmota_fwupdate.update._fetch_latest_version_redirect",
            redirect_mock,
        ),
        patch(
            "custom_components.tasmota_fwupdate.update.asyncio.sleep",
            new_callable=AsyncMock,
        ),
    ):
        for i in range(1, GITHUB_LOG_WARN_THRESHOLD + 1):
            result = await _fetch_latest_release(hass)
            assert result is not None
            assert result["version"] == "16.1.0"
            assert result["stale"] is True
            assert result["etag"] == '"etag-1"'
            warnings = [r for r in caplog.records if r.levelno >= logging.WARNING]
            if i < GITHUB_LOG_WARN_THRESHOLD:
                assert warnings == []
            else:
                assert len(warnings) == 1
                assert "Timeout fetching latest Tasmota release" in warnings[0].message


@pytest.mark.asyncio
async def test_fetch_latest_release_304_resets_failure_counter() -> None:
    """HTTP 304 keeps cached release data and clears consecutive failure counter."""
    _reset_cache(version="16.1.0", etag='"etag-1"', consecutive_failures=2)
    hass = MagicMock()
    with (
        patch(
            "custom_components.tasmota_fwupdate.update.async_get_clientsession",
            return_value=MagicMock(),
        ),
        patch(
            "custom_components.tasmota_fwupdate.update.async_github_api_get_json",
            AsyncMock(return_value=(304, None, {"etag": '"etag-2"'})),
        ),
    ):
        result = await _fetch_latest_release(hass)

    assert result is not None
    assert result["version"] == "16.1.0"
    assert result["etag"] == '"etag-2"'
    assert result["stale"] is False
    assert _release_cache["consecutive_failures"] == 0


@pytest.mark.asyncio
async def test_diagnostics_redacts_options_and_tokens() -> None:
    """Config entry diagnostics must redact sensitive tokens in data and options."""
    _reset_cache(version="16.1.0")
    hass = MagicMock()
    hass.data = {}
    entry = MagicMock()
    entry.entry_id = "entry-1"
    entry.version = 1
    entry.domain = "tasmota_fwupdate"
    entry.title = "Tasmota"
    entry.data = {"discovery_prefix": "tasmota/discovery", "github_token": "ghp_secret"}
    entry.options = {"github_token": "ghp_opt_secret", "token": "tok_secret"}

    result = await diagnostics.async_get_config_entry_diagnostics(hass, entry)

    assert result["config_entry"]["data"]["github_token"] == "**REDACTED**"
    assert result["config_entry"]["options"]["github_token"] == "**REDACTED**"
    assert result["config_entry"]["options"]["token"] == "**REDACTED**"


def test_sensor_reexports_split_maps() -> None:
    """Splitting hatasmota/sensor.py must preserve all map re-exports."""
    assert sensor.IGNORED_SENSORS is sensor_maps.IGNORED_SENSORS
    assert sensor.SENSOR_UNIT_MAP is sensor_maps.SENSOR_UNIT_MAP
    assert sensor.SENSOR_DYNAMIC_UNIT_MAP is sensor_maps.SENSOR_DYNAMIC_UNIT_MAP
    assert sensor.LAST_RESET_SENSOR_MAP is sensor_maps.LAST_RESET_SENSOR_MAP
