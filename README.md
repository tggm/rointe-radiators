# 🌞 rointe-radiators

A minimal integration for Rointe radiators in Home Assistant. 🏡

**Supported apps**

This integration works with **Rointe Connect** accounts. **Rointe Lite** accounts are also supported, but this has not been tested with a real account yet. **Rointe Nexa** accounts are not supported: if your radiators were migrated to the Nexa app, logging in fails with "Invalid email or password".

**Supported Devices**

- Series-D Radiators
- Belize and Olympia Radiators (experimental)
- Series-D Towel rails
- Oval Towels
- Thermostats

## Features

- Ability to control the temperature
- Provides a sensor with the current temperature, as measured by the device.
- Choose between presets (Eco, Comfort) or Manual Mode
- Energy data (consumed energy and average power, per hour)
- Open window sensor, on while the radiator detects an open window
- Heating element sensor, with the same states as the control panel:
  - **Idle**: the heating element is off
  - **Full power**: the heating element is on all the time, to reach the target temperature
  - **Fuzzy Logic** (FZL on the panel): the target temperature has been reached, and the heating element switches on and off in short cycles to keep it
- Settings for each radiator: comfort and eco temperatures, control panel locks, open window detection, anti-frost, and user mode with its minimum and maximum temperatures

**Note on energy data**: Rointe publishes energy statistics once per hour, after each hour ends. The energy consumption and average power sensors show the last completed hour, so they lag 1–2 hours behind. Average power is the average during that hour, not live power.

## Installation

Requires **Home Assistant 2026.11** or newer.

Please follow these steps:

1. Install HACS. Follow instructios [here](https://www.hacs.xyz/docs/use/download/download/).
2. Add this [repository](https://github.com/tggm/rointe-radiators) as a custom repository in HACS ([see instructions here](https://www.hacs.xyz/docs/faq/custom_repositories/))
3. **Note**: If you're upgrading from a version prior to 2.0.0 you should remove the existing integration.
4. You should now have a new integration available (_Rointe Heaters_) under Settings -> Integrations in Home Assistant.

## Project status

After a long hiatus and with the arrival of winter 🥶, as of December 2026, I'm reactiving the project and will update the code and fix some bugs that have been reported by people that have used the integration

## Upcoming features

- Control screen brightness (for elegible devices)
- Control screen color.

### Support

<a href="https://buymeacoffee.com/tggm" target="_blank"><img src="https://www.buymeacoffee.com/assets/img/custom_images/orange_img.png" alt="Buy Me A Coffee" style="height: 41px !important;width: 174px !important;box-shadow: 0px 3px 2px 0px rgba(190, 190, 190, 0.5) !important;-webkit-box-shadow: 0px 3px 2px 0px rgba(190, 190, 190, 0.5) !important;" ></a>
ETH / ERC20: 0x0165C7afd359B85a6F7f1D22d6EC7FB183f3b446
