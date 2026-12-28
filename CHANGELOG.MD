# Changelog

## V2.7.0

- Radiators are now identified by their serial number instead of Rointe Connect's internal ID, in preparation for Rointe Nexa support. Existing entities are migrated automatically and keep their entity IDs, history and settings
- The radiator's serial number is shown on its device page
- Added the comfort and eco temperatures of each radiator as settings (on the device page, under Configuration), with the same limits as the Rointe app: comfort 19–30 °C, eco 7.5–18.5 °C. A radiator heating at that preset switches to the new temperature right away
- Added the control panel locks as settings: "Panel lock", which can also be unlocked on the panel, and "Remote panel lock", which can only be unlocked from the app or Home Assistant. Neither stops Home Assistant from controlling the radiator
- Added "Anti-frost" and "User mode" settings, and the user mode's minimum (7–18.5 °C) and maximum (19–30 °C) temperatures. While user mode is on, the comfort and eco temperatures stay within its range
- Added a "Heating element" sensor showing what the control panel shows: Idle, Full power, or Fuzzy Logic (FZL), when the radiator keeps the reached temperature with short heating cycles
- Added an "Open window detection" setting and an "Open window" sensor, which is on while the radiator detects an open window
- Turning user mode on, or changing its limits, also moves the target, eco and comfort temperatures into its range, as the Rointe app does. The radiator limits itself but keeps the old values in the cloud, so the climate card showed a target above the maximum
- While user mode is on, the climate card never shows a target outside its range, even when the range was changed on the control panel
- Translations in German, Italian, Portuguese, Spanish and British English
- Diagnostics no longer include the PIN of the control panel's user mode
- Updated rointe-sdk to 1.8.0
- Going back to an older version after this update creates duplicate entities: restore a backup instead

## V2.6.1

- A radiator turned off while in auto mode now shows the action "Off" instead of "Idle". "Idle" is only shown while it waits for the next schedule slot
- A failed command no longer marks the radiator as unavailable
- A radiator becomes unavailable when Rointe returns no data for it, instead of keeping old values. It recovers by itself on the next valid update

## V2.6.0

- Auto mode now picks the comfort or eco temperature from the schedule at Home Assistant's local time. Before, it used UTC, which was 1–2 hours off outside the UTC time zone (for example in Spain, or in Portugal in summer)
- Hourly energy records are looked up in Home Assistant's time zone
- When signing in with an email that has no Rointe Connect account (for example an account migrated to Rointe Nexa), the error now says so instead of "Invalid email or password"
- Radiators added to the installation now show up without reloading the integration
- A radiator with incomplete data no longer makes all the others unavailable
- If Rointe can't be reached while starting, Home Assistant retries the setup instead of loading the integration without radiators
- Added automated tests
- Updated rointe-sdk to 1.7.0: clearer login errors, and unknown devices or incomplete responses from Rointe are reported instead of causing errors

## V2.5.0

- **Requires Home Assistant 2026.11 or newer**
- Turning a radiator on (or switching a manual radiator to heat) keeps its last target temperature instead of jumping to the comfort temperature; radiators in auto mode go back to auto (#43)
- Turning a radiator off in manual mode no longer sets its target temperature to 20 °C (#43)
- Added diagnostics (Settings → Devices & services → Rointe → ⋮ → Download diagnostics), with credentials and personal data redacted
- Fixed the deprecation warnings logged by Home Assistant for the climate temperature properties
- Target temperatures outside the allowed range are rejected by Home Assistant using the radiator's own limits (including user mode)
- Fixed the radiator state shown right after switching to auto mode
- Uses rointe-sdk 1.6.2: request timeouts, and API errors now show their HTTP status code in the logs
- Energy consumption is shown with 3 decimals: hourly values are often a few Wh, which showed as 0.00 kWh (#33)
- The "Effective power" sensor is now called "Average power (last hour)", since it is the average of the last completed hour, not live power. Entity IDs are unchanged (#33)
- The login screen and the invalid authentication error now say that only Rointe Connect accounts are supported, not Rointe Nexa (#38)
- README: minimum Home Assistant version and a note on how energy data is reported

## V2.4.0

- Removed the firmware update entity. Rointe no longer allows reading the firmware list, so the entity could not work and logged an error every 15 seconds (#40). Existing update entities are removed automatically. The installed firmware version is still shown in the device info
- Added support for `climate.turn_on` and `climate.turn_off` (#31)
- Maximum target temperature is now 30 °C, matching the radiators (was 40 °C)
- Energy consumption and effective power sensors are no longer diagnostic entities, so they show up with the main sensors
- Sensor names are now translatable (entity IDs are unchanged)
- Code cleanups: config entry `runtime_data`, `icons.json`, removed unused constants, removed a deprecated device registry call

## V2.3.0

- Fixed user mode detection (`user_mode_supported` was never called)
- Fixed the device model of unknown devices being a tuple, which breaks on newer Home Assistant versions (#39, thanks @gjohansson-ST)
- Updated rointe-sdk to 1.6.1
- Minimum Home Assistant version is now 2025.1.0
- Removed unused code

## V2.2.2

- Refactor the configuration flow
- Additional debug messages
- Updated the code to the HA 2025.3.0.dev0
- Minor cleanups

## V2.2.1

- Updated the repository name to rointe-radiators

## V2.2.0

- Updated to rointe-sdk 1.6.0
  - Fixes a lot of linting errors on the library
  - Fixes some API responses error handling.

## V2.1.0

- Adds missing oval towel support. (#15)

## v2.0.0

- Updated to HA 2015.01
- Some bug fixes

## v1.4.0

- Support for Oval Towel

## v1.3.0

- Support for sub-zones

## v1.2.7

- Experimental support for Belize/Olympia radiators

## v1.2.6

- Extended debugging during setup.

## v1.2.5

- Bugfixes

## V1.2.4

- Refresh from the main repo.

## V1.2.3

- Debug statements.

## V1.2.0

- Take into account not all firmware upgrades are possible.
- Forces updating the device registry.
- Show device's real name (product name)

## v1.1.0

- Improved code documentation
- Some dead code removed
- Fixed model name capitalization
- Added climate icon
-

## V1.0.10

- Added missing entity descriptors
- Set the devices as unavailable if communication errors occur.
- Configure a scan interval.
- Raise ConfigEntryNotReady if unable to initialize from config.
- Bump rointe-sdk to v1.0.9b1
- Decrease update messages log level and remove excessive error messages.

## V1.0.8

- Authentication refresh fix.
- Setting HVAC mode to Auto now sets the temperature to Comfort.
- Remove excessive logging
