# Sunology Integration for Home Assistant

![Logo Sunology](sunology.jpg)

[![hacs_badge](https://img.shields.io/badge/HACS-Default-orange.svg?style=for-the-badge)](https://github.com/custom-components/hacs)
[![install_badge](https://img.shields.io/badge/dynamic/json?color=41BDF5&logo=home-assistant&label=integration%20usage&suffix=%20installs&cacheSeconds=15600&url=https://analytics.home-assistant.io/custom_integrations.json&query=$.sunology.total)](https://analytics.home-assistant.io/)

Our website: https://www.sunology.eu

## Description
This component offers you a way to add PV System and EMS to your favorite SmartHome device.

You need to have an Home Assistant and a Sunology STREAM Connect

## Technical add the logo for custom integration:
1. Open a PR on this repo like this one to register the integration
    https://github.com/home-assistant/wheels-custom-integrations/pull/62
2. Open a PR on this repo to add the listed logo
    https://github.com/home-assistant/brands/pull/1643

## Installation
### Flow
- Just follow the integration config steps.

## Features

- **Monitoring**: Monitor the status and performance of your Sunology device.
- **Automation**: Create automations based on the data from your Sunology device.

## Installation

1. **Using HACS (Recommended)**:
   - Ensure you have [HACS](https://hacs.xyz/) installed.
   - Go to HACS > Integrations > Explore & Add Repositories.
   - Add this repository and install the Sunology integration.
   - Restart Home Assistant.

2. **Manual Installation**:
   - Copy the `sunology` directory to your `custom_components` directory.
   - Restart Home Assistant.

## Configuration

1. Go to **Configuration** > **Integrations** > **Add Integration**.
2. Search for "Sunology" and select it.
3. Follow the prompts to configure your Sunology device:
   - Enter the IP address or hostname of your STREAM Connect device.
   - Enter the network port of your STREAM Connect device.

## Battery remote control / Pilotage des batteries

### 🇬🇧 English

Home Assistant can drive your batteries, but only once you take control away from the STREAM Connect:

- **Storey**: set the **working mode** to **Home Assistant**. In any other mode, the Storey ignores the power setpoint sent by Home Assistant.
- **KYP**: turn **Expert mode** off. While it is on, the STREAM Connect drives the KYP and Home Assistant refuses the power setpoint.

Never mix the two: Expert mode and Home Assistant would send conflicting setpoints to the same battery. Switch back to Expert mode (or Suncast for the Storey) when you stop driving the battery from Home Assistant.

Power sign: in Home Assistant, a **negative** power means the battery **charges**, a **positive** power means it **discharges**.

**Support**: remote control from Home Assistant is for advanced users. Sunology customer service is not trained on Home Assistant and cannot help with it. Report any problem in the [GitHub issues](https://github.com/sunology-tech/sunology-ha/issues), not to customer service.

### 🇫🇷 Français

Home Assistant peut piloter vos batteries, à condition de reprendre la main sur le STREAM Connect :

- **Storey** : passez le **mode de fonctionnement** (« working mode ») sur **Home Assistant**. Dans tout autre mode, la Storey ignore la consigne de puissance envoyée par Home Assistant.
- **KYP** : désactivez le **mode Expert** (« Expert mode »). Tant qu'il est actif, le STREAM Connect pilote la KYP et Home Assistant refuse la consigne de puissance.

Ne mélangez jamais les deux : le mode Expert et Home Assistant enverraient des consignes contradictoires à la même batterie. Revenez au mode Expert (ou Suncast pour la Storey) quand vous arrêtez de piloter la batterie depuis Home Assistant.

Signe de la puissance : dans Home Assistant, une puissance **négative** signifie que la batterie **se charge**, une puissance **positive** qu'elle **se décharge**.

**Support** : le pilotage depuis Home Assistant est réservé aux utilisateurs avertis. Le service client Sunology n'est pas formé sur Home Assistant et ne pourra pas vous aider. Signalez tout problème dans les [issues GitHub](https://github.com/sunology-tech/sunology-ha/issues), pas au service client.

## Logging

To enable detailed logging for troubleshooting, you can configure the logger in your `configuration.yaml` file:

