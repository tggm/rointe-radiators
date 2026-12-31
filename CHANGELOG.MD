# Changelog

## V3.0.0b1 (not released)

- **Support for Rointe Nexa accounts, in testing.** Choose the app you use, Rointe Connect (or Lite) or Rointe Nexa, when you add the integration. It has not been tested with a real Nexa account yet, so please report your results in #32. On Nexa, for now:
  - No energy sensors, because the meaning of their values is not confirmed
  - The only settings are the comfort and eco temperatures and open window detection
  - Turning off a radiator in auto mode switches it to manual mode, so that the schedule doesn't turn it on again. Turning it on goes back to the schedule, unless Home Assistant was restarted
  - Storage heaters are not supported
- Existing Rointe Connect and Lite accounts keep working as before, with nothing to change
- New **Reconfigure** option in the integration's menu, to use another account, for example after moving yours to Rointe Nexa. Radiators that report the same serial number keep their entities and history, and you see which ones before anything changes
- New Probe offset setting, to correct the temperature the radiator measures. It is not in the Rointe app, and it is disabled by default: change it with care, because it changes the real temperature of the room
- If you choose Rointe Nexa with an account that is still on Rointe Connect, the error says so. The integration never asks Rointe to move your account
- Radiators that are no longer in your account can be deleted from their device page
- Diagnostics hide more private data, such as the Wi-Fi network and serial numbers, and include devices that are not supported
- A radiator that can't be read is logged once, not every 15 seconds
- When Rointe rejects your password, Home Assistant asks for the new one instead of trying the old one forever
- A failed connection to Rointe is no longer reported as a wrong password when adding the integration
- Updated to rointe-sdk 2.0.0b1, which no longer blocks a thread per request

## V2.9.0 (2026-12-30)

- New Panel sound setting, to turn the sounds of the control panel on or off. It only appears on radiators that report it
- New Nominal power diagnostic sensor. The nominal power is also part of the device's model, for example "D-Series Radiator (770 W)"

## V2.8.0 (2026-12-29)

- Support for Rointe Lite accounts, detected automatically when you log in. It has not been tested with a real Lite account yet, so please report your results in tggm/rointe-sdk#11
- New diagnostic sensors that report a problem: Heating error, Weak Wi-Fi and Temperature probe error
- New Schedule period sensor (comfort, eco or off). It shows "Not in use" while the radiator is off or in manual mode
- New settings for the brightness of the display, in use and in standby (0–10)
- New setting for the color of the display, with the ten colors of the Rointe app
- The "Open window detection" switch no longer uses an open window as its icon, which looked like an open window was detected
- The new error sensors and display settings only appear on radiators that report them

## V2.7.1 (2026-12-28)

- The "Open window" sensor is only on while open window detection is on. Radiators can keep reporting an old open window after detection is turned off

## V2.7.0 (2026-12-28)

New settings on each radiator's device page, under Configuration:

- Comfort and eco temperatures, with the same limits as the Rointe app (comfort 19–30 °C, eco 7.5–18.5 °C). They are the temperatures used by auto mode and by the comfort and eco presets
- Panel lock, which can also be unlocked on the radiator, and Remote panel lock, which can only be unlocked from the app or Home Assistant. Neither stops Home Assistant from controlling the radiator
- Anti-frost and open window detection
- User mode, which limits the temperatures that can be set, with its minimum (7–18.5 °C) and maximum (19–30 °C). Like in the app, turning it on moves the target, comfort and eco temperatures into its range

New sensors:

- Heating element: what the radiator's display shows, Idle, Full power, or Fuzzy Logic (FZL, keeping the reached temperature with short heating cycles)
- Open window: on while the radiator detects an open window

Other changes:

- Translations in German, Italian, Portuguese, Spanish and British English
- The serial number is shown on the device page, and radiators are identified by it, in preparation for Rointe Nexa support. Existing entities keep their entity IDs, history and settings
- Diagnostics no longer include the user mode PIN
- Updated rointe-sdk to 1.8.0

## V2.6.1 (2026-12-15)

- A radiator turned off while in auto mode now shows the action "Off" instead of "Idle". "Idle" is only shown while it waits for the next schedule slot
- A failed command no longer marks the radiator as unavailable
- A radiator becomes unavailable when Rointe returns no data for it, instead of keeping old values. It recovers by itself on the next valid update

## V2.6.0 (not released on its own, included in 2.6.1)

- Auto mode now picks the comfort or eco temperature from the schedule at Home Assistant's local time. Before, it used UTC, which was 1–2 hours off outside the UTC time zone (for example in Spain, or in Portugal in summer)
- Hourly energy records are looked up in Home Assistant's time zone
- When signing in with an email that has no Rointe Connect account (for example an account migrated to Rointe Nexa), the error now says so instead of "Invalid email or password"
- Radiators added to the installation now show up without reloading the integration
- A radiator with incomplete data no longer makes all the others unavailable
- If Rointe can't be reached while starting, Home Assistant retries the setup instead of loading the integration without radiators
- Added automated tests
- Updated rointe-sdk to 1.7.0: clearer login errors, and unknown devices or incomplete responses from Rointe are reported instead of causing errors

## V2.5.0 (2026-12-14)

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

## V2.4.0 (2026-12-09)

- Removed the firmware update entity. Rointe no longer allows reading the firmware list, so the entity could not work and logged an error every 15 seconds (#40). Existing update entities are removed automatically. The installed firmware version is still shown in the device info
- Added support for `climate.turn_on` and `climate.turn_off` (#31)
- Maximum target temperature is now 30 °C, matching the radiators (was 40 °C)
- Energy consumption and effective power sensors are no longer diagnostic entities, so they show up with the main sensors
- Sensor names are now translatable (entity IDs are unchanged)
- Code cleanups: config entry `runtime_data`, `icons.json`, removed unused constants, removed a deprecated device registry call

## V2.3.0 (2026-12-08)

- Fixed user mode detection (`user_mode_supported` was never called)
- Fixed the device model of unknown devices being a tuple, which breaks on newer Home Assistant versions (#39, thanks @gjohansson-ST)
- Updated rointe-sdk to 1.6.1
- Minimum Home Assistant version is now 2025.1.0
- Removed unused code

## V2.2.2 (2025-02-17)

- Refactor the configuration flow
- Additional debug messages
- Updated the code to the HA 2025.3.0.dev0
- Minor cleanups

## V2.2.1 (2025-01-12)

- Updated the repository name to rointe-radiators

## V2.2.0 (2025-01-12)

- Updated to rointe-sdk 1.6.0
  - Fixes a lot of linting errors on the library
  - Fixes some API responses error handling.

## V2.1.0 (2025-01-10)

- Adds missing oval towel support. (#15)

## v2.0.0 (2025-01-08, as pre-release v2.0.0-1)

- Updated to HA 2015.01
- Some bug fixes

## v1.4.0 (2023-09-25)

- Support for Oval Towel

## v1.3.0 (2022-12-11)

- Support for sub-zones

## v1.2.7 (2022-12-11)

- Experimental support for Belize/Olympia radiators

## v1.2.6 (2022-12-11)

- Extended debugging during setup.

## v1.2.5 (2022-12-10)

- Bugfixes

## V1.2.4

- Refresh from the main repo.

## V1.2.3 (2022-12-05)

- Debug statements.

## V1.2.0 (2022-12-01)

- Take into account not all firmware upgrades are possible.
- Forces updating the device registry.
- Show device's real name (product name)

## v1.1.0

- Improved code documentation
- Some dead code removed
- Fixed model name capitalization
- Added climate icon
-

## V1.0.10 (2022-11-27)

- Added missing entity descriptors
- Set the devices as unavailable if communication errors occur.
- Configure a scan interval.
- Raise ConfigEntryNotReady if unable to initialize from config.
- Bump rointe-sdk to v1.0.9b1
- Decrease update messages log level and remove excessive error messages.

## V1.0.8 (2022-01-24)

- Authentication refresh fix.
- Setting HVAC mode to Auto now sets the temperature to Comfort.
- Remove excessive logging
