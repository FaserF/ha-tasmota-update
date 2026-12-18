"""Embedded HA-UI panel registration for Tasmota Firmware Update."""

from __future__ import annotations

from typing import TYPE_CHECKING, Final

from .panel_loader import async_setup_ha_panel_frontend

if TYPE_CHECKING:
    from homeassistant.core import CALLBACK_TYPE, HomeAssistant

DOMAIN: Final = "tasmota_fwupdate"
PANEL_URL_PATH: Final = "tasmota-fwupdate"
PANEL_TITLE: Final = "Tasmota Firmware Update"
PANEL_ICON: Final = "mdi:puzzle"
PANEL_ELEMENT: Final = "tasmota-fwupdate-panel"
PANEL_ENTRY: Final = "tasmota-fwupdate-panel.js"
DEFAULT_SHOW_IN_SIDEBAR: Final = False


async def async_setup_panel(
    hass: HomeAssistant, *, show_in_sidebar: bool | None = None
) -> CALLBACK_TYPE:
    """Register embedded Tasmota Firmware Update custom panel."""
    sidebar = DEFAULT_SHOW_IN_SIDEBAR if show_in_sidebar is None else show_in_sidebar
    return await async_setup_ha_panel_frontend(
        hass,
        domain=DOMAIN,
        url_path=PANEL_URL_PATH,
        title=PANEL_TITLE,
        icon=PANEL_ICON,
        element=PANEL_ELEMENT,
        entry=PANEL_ENTRY,
        show_in_sidebar=sidebar,
    )
