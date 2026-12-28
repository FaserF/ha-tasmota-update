<!-- readme:header-start -->
<!-- ha-marketplace:exclude-start -->
<p align="center">
  <img src="https://opengraph.githubassets.com/1/FaserF/ha-tasmota-update" alt="Tasmota Firmware Update Banner" width="100%">
</p>
<!-- ha-marketplace:exclude-end -->

# Tasmota Firmware Update

<!-- ha-marketplace:exclude-start -->
[![CI](https://img.shields.io/github/actions/workflow/status/FaserF/ha-tasmota-update/ci.yml?label=CI&style=flat-square)](https://github.com/FaserF/ha-tasmota-update/actions/workflows/ci.yml)
[![Downloads](https://img.shields.io/github/downloads/FaserF/ha-tasmota-update/latest/tasmota_fwupdate.zip?label=Downloads&style=flat-square)](https://github.com/FaserF/ha-tasmota-update/releases)
[![GitHub Release](https://img.shields.io/github/v/release/FaserF/ha-tasmota-update?style=flat-square)](https://github.com/FaserF/ha-tasmota-update/releases)
[![License](https://img.shields.io/github/license/FaserF/ha-tasmota-update?style=flat-square)](LICENSE)
[![Home Assistant Marketplace](https://img.shields.io/badge/HA-Marketplace-blue?style=flat-square)](https://my.home-assistant.io/redirect/marketplace_repository/?repository=FaserF/ha-tasmota-update&category=integration)
[![Add to Home Assistant](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=tasmota_fwupdate)
[![Documentation](https://img.shields.io/badge/docs-Documentation-blue?style=flat-square)](https://faserf.github.io/ha-tasmota-update/)
<!-- ha-marketplace:exclude-end -->

Tasmota Firmware update custom Homeassistant Integration

## 🧭 Quick Links

[📖 Docs](https://faserf.github.io/ha-tasmota-update/) · [🚀 Quickstart](#-quickstart) · [📦 Installation](#-installation) · [🐛 Issues](https://github.com/FaserF/ha-tasmota-update/issues) · [🏠 All HA Projects](https://faserf.github.io/hassio-addons/store/) · [🤝 Contributing](#-contributing) · [❤️ Support](#-support-this-project) · [📄 License](#-license)
<!-- readme:header-end -->

<!-- readme:docs-start -->
## 📖 Website, Live Demo & Documentation

> Explore the documentation at **[https://faserf.github.io/ha-tasmota-update/](https://faserf.github.io/ha-tasmota-update/)** — configuration guides, usage examples, and troubleshooting.

[🛡️ Security](https://faserf.github.io/ha-tasmota-update/security/)
<!-- readme:docs-end -->

<!-- readme:auto-start -->

## 🏗️ Overview

Tasmota Firmware update custom Homeassistant Integration

- **Home Assistant Domain:** `tasmota_fwupdate` (`local_push`)

## 📋 Prerequisites

- Home Assistant `2025.1.0+`
- HACS / Home Assistant Marketplace (recommended) or manual copy

## 🚀 Quickstart

1. Install via **Home Assistant Marketplace** or copy `custom_components/tasmota_fwupdate` into your HA `/config/custom_components/`.
2. Restart Home Assistant.
3. Go to **Settings → Devices & Services → Add Integration** and select **Tasmota Firmware Update**.

## ⚙️ Configuration

| Key | Scope | Type | Description |
| :--- | :--- | :--- | :--- |
| `discovery_prefix` | `config:user, config:config, config:reconfigure, options:init` | `string/auto` | Discovery prefix |
| `privacy_accepted` | `config:privacy` | `string/auto` | I understand and accept this data processing |
| `sentinel_issues_opt_in` | `config:privacy` | `string/auto` | Optional: Share redacted error & diagnostic reports via HA Sentinel |
| `sentinel_analytics_opt_in` | `config:privacy` | `string/auto` | Optional: Share anonymous usage counters via HA Sentinel |

## 🔌 Services & Endpoints

**Home Assistant Services:** `tasmota_fwupdate.create_backup`

## 🔌 Integrations & Protocols

| Integration | Protocol | Description |
| :--- | :--- | :--- |
| **MQTT Discovery** | `auto-discovery` | Zero-touch MQTT retained announcements (`mqtt-discovery-spec.json`) |

## 🛠️ Troubleshooting

- `cannot_connect`: Failed to connect. Please check host, network, or service availability.
- `invalid_auth`: Invalid authentication credentials.
- `invalid_discovery_topic`: Invalid discovery topic
- `invalid_url`: Invalid URL format.
- `no_results`: No matching results found. Please adjust your search.
- `privacy_required`: Please confirm the data processing notice to continue.
- `timeout`: Connection timed out. Please try again.
- `unknown`: Unexpected error occurred.

<!-- readme:auto-end -->

<!-- readme:install-start -->
<!-- ha-marketplace:exclude-start -->
## 📦 Installation

### Home Assistant Marketplace (fka HACS) (Recommended)

1. Open **Home Assistant Marketplace** (or **HACS**) in Home Assistant.
2. Search for **ha-tasmota-update** (or add `https://github.com/FaserF/ha-tasmota-update` as a custom repository).
3. Download the integration and restart Home Assistant.
4. Add the integration via **Settings → Devices & Services → Add Integration** (`tasmota_fwupdate`).

> 💡 **Browse all FaserF Home Assistant integrations & add-ons:** [https://faserf.github.io/hassio-addons/store/](https://faserf.github.io/hassio-addons/store/)

<!-- ha-marketplace:exclude-end -->
<!-- readme:install-end -->

<!-- readme:ecosystem-start -->
## 🌐 FaserF Ecosystem

Part of the **FaserF Home Assistant Ecosystem** — discover more integrations and Supervisor apps in the **[Unified HA Store](https://faserf.github.io/hassio-addons/store/)**.

[Store Listing](https://faserf.github.io/hassio-addons/store/ha-tasmota-update/) · [Browse All HA Apps & Integrations](https://faserf.github.io/hassio-addons/store/) · [Optional: HA Sentinel Docs](https://faserf.github.io/ha-sentinel/)
<!-- readme:ecosystem-end -->

<!-- readme:support-start -->
## ❤️ Support This Project

> I maintain this project in my **free time** — bug hunting, new features, and testing on real hardware. Every donation helps keep open-source projects independent and 100% free.

<div align="center">

[![GitHub Sponsors](https://img.shields.io/badge/Sponsor%20on-GitHub-%23EA4AAA?style=for-the-badge&logo=github-sponsors&logoColor=white)](https://github.com/sponsors/FaserF)&nbsp;&nbsp;
[![PayPal](https://img.shields.io/badge/Donate%20via-PayPal-%2300457C?style=for-the-badge&logo=paypal&logoColor=white)](https://paypal.me/FaserF)

</div>

More sponsorship options: [https://github.com/sponsors/FaserF](https://github.com/sponsors/FaserF)
<!-- readme:support-end -->

<!-- readme:footer-start -->
## 🤝 Contributing

Contributions, issues, and feature requests are welcome via the [issues page](https://github.com/FaserF/ha-tasmota-update/issues).

## 📄 License

Distributed under the [MIT License](LICENSE).
<!-- readme:footer-end -->
