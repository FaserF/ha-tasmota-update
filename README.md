<!-- readme:header-start -->
<!-- ha-marketplace:exclude-start -->
<p align="center">
  <img src="https://capsule-render.vercel.app/api?type=waving&color=03a9f4&height=200&section=header&text=Tasmota%20Firmware%20Update&fontSize=44&fontColor=ffffff&fontAlignY=40&desc=Tasmota%20Firmware%20update%20custom%20Homeassistant%20Integration&descAlignY=68&descSize=18" alt="Tasmota Firmware Update Banner" width="100%">
</p>
<!-- ha-marketplace:exclude-end -->

# Tasmota Firmware Update

<!-- ha-marketplace:exclude-start -->
[![CI](https://github.com/FaserF/ha-tasmota-update/actions/workflows/ci.yml/badge.svg)](https://github.com/FaserF/ha-tasmota-update/actions/workflows/ci.yml)
[![Downloads (Current release)](https://img.shields.io/github/downloads/FaserF/ha-tasmota-update/latest/tasmota_fwupdate.zip?label=Downloads%20(Current%20release)&style=flat-square)](https://github.com/FaserF/ha-tasmota-update/releases)
[![GitHub Release](https://img.shields.io/github/v/release/FaserF/ha-tasmota-update?style=flat-square)](https://github.com/FaserF/ha-tasmota-update/releases)
[![License](https://img.shields.io/github/license/FaserF/ha-tasmota-update.svg?style=flat-square)](LICENSE)
[![Home Assistant Marketplace (fka HACS)](https://img.shields.io/badge/HA-Marketplace-blue.svg?style=flat-square)](https://my.home-assistant.io/redirect/marketplace_repository/?repository=FaserF/ha-tasmota-update&category=integration)
[![Add to Home Assistant](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=tasmota_fwupdate)
[![Documentation](https://img.shields.io/badge/docs-Astro_Starlight-blue.svg?style=flat-square)](https://faserf.github.io/ha-tasmota-update/)
<!-- ha-marketplace:exclude-end -->

Tasmota Firmware update custom Homeassistant Integration

## 🧭 Quick Links

| | | | |
| :--- | :--- | :--- | :--- |
| [📖 Docs](https://faserf.github.io/ha-tasmota-update/) | [✨ Features](#-features) | [📦 Installation](#-installation) | [🐛 Issues](https://github.com/FaserF/ha-tasmota-update/issues) |
| [🏠 All HA Projects](https://fabiseitz.de/ha) | [🤝 Contributing](#-contributing) | [❤️ Support](#-support-this-project) | [📄 License](#-license) |
<!-- readme:header-end -->

<!-- readme:docs-start -->
## 📖 Documentation & Guides

> Browse the interactive documentation UI at **[https://faserf.github.io/ha-tasmota-update/](https://faserf.github.io/ha-tasmota-update/)** — featuring full-text search, dark/light mode, configuration guides, and FAQ.

[🛡️ Security](https://faserf.github.io/ha-tasmota-update/security/)
<!-- readme:docs-end -->

<!-- readme:custom-start -->
[![GitHub Release][releases-shield]][releases]
[![License][license-shield]][license]
[![hacs][hacs-shield]][hacs]
[![Maintainability][maintainability-shield]][maintainability]
<!-- ha-marketplace:exclude-end -->

This custom integration provides firmware update functionality for Tasmota devices in Home Assistant. It works alongside the official Tasmota integration and adds an `update` entity to existing Tasmota devices, mapping them via MAC address.

This custom integration is only needed until [this Pull Request has been merged](https://github.com/emontnemery/hatasmota/pull/389).
More information [are available here](https://github.com/emontnemery/hatasmota/issues/151).

---

## ❤️ Support This Project

> I maintain this integration in my **free time alongside my regular job** — bug hunting, new features, and testing on real hardware. Test devices cost money, and every donation helps me stay independent and free up more time for open-source work.
>
> Donations are completely voluntary — but the more support I receive, the less I depend on other income sources and the more time I can realistically invest into these GitHub projects. 💪

<div align="center">

[![GitHub Sponsors](https://img.shields.io/badge/Sponsor%20on-GitHub-%23EA4AAA?style=for-the-badge&logo=github-sponsors&logoColor=white)](https://github.com/sponsors/FaserF)&nbsp;&nbsp;

</div>

---

## 🔌 Recommended Hardware & Ecosystem Links

| Device / Service | Integration Use Case | Link |
| :--- | :--- | :--- |
| **Trade Republic (Zinsen & kostenlose ETF-Sparpläne)** | Kompatibel mit Home Assistant Depot- & Cashflow-Sensoren | [Offizielle Geräte-Seite →](https://fabiseitz.de/go/tr) |
| **Finanzfluss Copilot Dashboard** | Automatische Konto-, Depot- & Freistellungsauftrag-Synchronisation | [Offizielle Geräte-Seite →](https://fabiseitz.de/go/finanzfluss) |

---

## Features

- **Standard Update Entities**: Adds official Home Assistant `update` entities to your Tasmota devices.
- **Staged Upgrades**: Automatically handles Tasmota's staged upgrade path for older firmware versions.
- **Release Notes**: Fetches and displays release notes from the official Tasmota GitHub repository.
- **Coexistence**: Designed to work perfectly with the official Tasmota integration.

### Home Assistant Marketplace (fka HACS) (Recommended)

[![Downloads (Current release)](https://img.shields.io/github/downloads/FaserF/ha-tasmota-update/latest/tasmota_fwupdate.zip?label=Downloads%20(Current%20release)&style=for-the-badge)](https://github.com/FaserF/ha-tasmota-update/releases)

This integration is fully compatible with [HACS](https://hacs.xyz/).


1. Click the button above to add the custom repository to Home Assistant Marketplace (fka HACS).
2. Search for "Tasmota Firmware Update".
3. Install and restart Home Assistant.

### Manual

1. Download the `tasmota_fwupdate` folder from `custom_components` in this repository.
2. Copy it into your Home Assistant `custom_components` directory.
3. Restart Home Assistant.

## Configuration

1. Go to "Settings" -> "Devices & Services".
2. Click "Add Integration" and search for "Tasmota Firmware Update".
3. Follow the instructions. By default, it uses `tasmota/discovery/` as the MQTT discovery prefix.

## Disclaimer & Best Practices

> [!WARNING]
> **Firmware updates always carry inherent risks!**
> While this integration initiates official Tasmota upgrade commands (`OtaUrl` & `Upgrade 1`), the actual download, partition handling, decompression, and flashing are performed by Tasmota itself directly on the hardware.

- **Hardware & Memory Constraints:** Devices with 1MB flash (such as many ESP8266/ESP8285 smart plugs) perform a multi-step update internally (downloading minimal firmware first before fetching the full binary). Network drops, weak Wi-Fi signal, or low free RAM during this stage can trigger Tasmota's native Safeboot / recovery fallback AP (`tasmota-XXXXXX-XXXX`).
- **Test Before Bulk Updating:** Always test the update process on **one single device** before triggering updates across dozens of devices simultaneously.
- **Integration vs. Firmware Failures:** A failed update, bootloop, or safeboot state on an individual device does **not** automatically indicate a bug in this integration. This integration merely triggers Tasmota's official OTA process over MQTT.
- **Safeboot Recovery:** If a device drops offline and enters Safeboot, it will typically broadcast its own temporary Wi-Fi access point (e.g. `tasmota-XXXXXX-XXXX` at `192.168.4.1`). Connect to it to re-apply Wi-Fi settings or complete the OTA firmware flash.

Use this integration at your own risk.

## License

[MIT License](LICENSE)

[releases-shield]: https://img.shields.io/github/v/release/FaserF/ha-tasmota-update?style=for-the-badge
[releases]: https://github.com/FaserF/ha-tasmota-update/releases
[license-shield]: https://img.shields.io/github/license/FaserF/ha-tasmota-update?style=for-the-badge
[license]: LICENSE
[hacs-shield]: https://img.shields.io/badge/HACS-Custom-orange.svg?style=for-the-badge
[hacs]: https://github.com/hacs/integration
[maintainability-shield]: https://img.shields.io/codeclimate/maintainability/FaserF/ha-tasmota-update?style=for-the-badge
[maintainability]: https://codeclimate.com/github/FaserF/ha-tasmota-update
<!-- readme:custom-end -->

<!-- readme:install-start -->
<!-- ha-marketplace:exclude-start -->
## 📦 Installation

### Home Assistant Marketplace (fka HACS) (Recommended)

1. Open **Home Assistant Marketplace** (or **HACS**) in Home Assistant.
2. Search for **ha-tasmota-update** (or add `https://github.com/FaserF/ha-tasmota-update` as a custom repository).
3. Download the integration and restart Home Assistant.
4. Add the integration via **Settings → Devices & Services → Add Integration** (`tasmota_fwupdate`).

> 💡 **Browse all FaserF Home Assistant integrations & add-ons:** [https://fabiseitz.de/ha](https://fabiseitz.de/ha)

<!-- ha-marketplace:exclude-end -->
<!-- readme:install-end -->

<!-- readme:support-start -->
## ❤️ Support This Project

> I maintain this project in my **free time** — bug hunting, new features, and testing on real hardware. Every donation helps keep open-source projects independent and 100% free.

<div align="center">

[![GitHub Sponsors](https://img.shields.io/badge/Sponsor%20on-GitHub-%23EA4AAA?style=for-the-badge&logo=github-sponsors&logoColor=white)](https://github.com/sponsors/FaserF)&nbsp;&nbsp;
[![PayPal](https://img.shields.io/badge/Donate%20via-PayPal-%2300457C?style=for-the-badge&logo=paypal&logoColor=white)](https://paypal.me/FaserF)

</div>

More sponsorship options: [https://fabiseitz.de/sponsor.html](https://fabiseitz.de/sponsor.html)
<!-- readme:support-end -->

<!-- readme:footer-start -->
## 🤖 Autonomous Agent Commands

Interact with `faserf-hermes-agent[bot]` in issues and pull requests:

- `@faserf-hermes-agent review` — Request an on-demand automated code review.
- `@faserf-hermes-agent resolve` — Request autonomous investigation and bugfix PR generation.
- `@faserf-hermes-agent help` — Display supported commands and capabilities.

## 🤝 Contributing

Contributions, issues, and feature requests are welcome via the [issues page](https://github.com/FaserF/ha-tasmota-update/issues).

## 📄 License

Distributed under the [MIT License](LICENSE).
<!-- readme:footer-end -->
