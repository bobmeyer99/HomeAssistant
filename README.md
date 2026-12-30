# Home Assistant

# Home Assistant

Brings devices that Home Assistant manages into eisy, so you can see them and control them from the Admin Console, programs and UD Mobile. It was written for Cync lights that are added to Home Assistant through its Cync integration. Out of the box it brings in lights and switches only. You can also turn on door/window and motion sensors, locks, thermostats and numeric sensors (see `domains` below).

The plugin talks only to Home Assistant's own web (REST) API. Home Assistant handles every account, login and emailed code. Nothing in this plugin contacts a device maker directly.

## What you get

- One **Home Assistant** controller node with a Discover button.
- **Lights** (on by default): one node per dimmable light, with brightness in %, color temperature in Kelvin, and the commands On (with an optional level), Off, Set Color Temp and Query. Lights that only support on/off get the simple On/Off node instead (decided from the `supported_color_modes` Home Assistant reports).
- **Switches** (on by default): one node per switch, Off/On, with On, Off and Query.
- **Door/Window sensors** (off by default, `binary_sensor`; `door`, `window`, `opening`, `garage_door` binary sensors): shows Open or Closed. Read only.
- **Motion sensors** (off by default, `binary_sensor`; `motion`, `occupancy`, `presence` binary sensors): shows Clear or Motion. Read only.
- **Locks** (off by default, `lock`): shows Locked, Unlocked, Jammed or Unknown, with the commands Lock, Unlock and Query.
- **Thermostats** (off by default, `climate`; Home Assistant `climate`): current temperature, heat and cool setpoints, mode (Off, Heat, Cool, Auto, Fan Only, Dry), heating/cooling state, humidity and fan setting. Commands: Heat Setpoint, Cool Setpoint, Mode, Set Fan and Query. Temperatures are shown in the unit Home Assistant reports (F or C).
- **Numeric sensors** (off by default, `sensor`): one node per sensor with its value in the right unit (F/C, %RH, %, W, kW, kWh, Wh, V, A, psi, hPa, mbar, kPa, inHg, mmHg). Read only.
- State is read from Home Assistant every 15 seconds, so changes made in Home Assistant or the maker's app show up in eisy within about 15 seconds.
- New devices are picked up automatically about every 5 minutes, or at once when you press Discover.

## Setup

1. In Home Assistant: click your profile name (bottom left), open **Security**, scroll to **Long-lived access tokens**, click **Create token**, name it `eisy` and copy it.
2. In the plugin's settings on eisy:
   - `ha_url`: the address and port of Home Assistant, for example `http://192.168.0.216:8123`. If the eisy cannot reach that address (Home Assistant on Wi-Fi, for example), use your Nabu Casa remote address `https://xxxxxxxx.ui.nabu.casa`. The eisy cannot look up `.local` names such as `homeassistant.local`.
   - `ha_token`: paste the token.
   - `integration`: which Home Assistant integrations to list **lights and switches** from. Leave it as `cync_lights` for the Cync devices only, list several separated by commas (for example `cync_lights, tplink`), or clear it to list every light and switch in Home Assistant. It does not affect the other device kinds.
   - `hide`: optional, comma-separated words. A device whose Home Assistant entity id or name contains one of them is not added (for example `fan, test`).
   - `domains`: which kinds of device to bring in: `light`, `switch`, `lock`, `climate`, `binary_sensor`, `sensor`. The default is `light, switch`, and an empty setting means the same, which is exactly the 0.1 and 0.2 behavior. Locks, thermostats and sensors are opt-in: list the kinds you want, for example `light, switch, lock, climate, binary_sensor, sensor` for everything.
   - `binary_classes`: default `door, window, opening, motion`. Used once `binary_sensor` is in `domains`. Also understood: `garage_door`, `occupancy`, `presence`.
   - `sensor_classes`: default `temperature, humidity`. Used once `sensor` is in `domains`. Also understood: `battery`, `power`, `energy`, `voltage`, `current`, `pressure`.
3. Save. The nodes should appear within a few seconds. Notices at the top of the plugin page explain anything that is wrong (wrong address, rejected token, no devices found, a word in a setting that the plugin does not recognize).

The token lives only in the plugin's settings. Note that the framework's DEBUG log level writes custom settings, including the token, to the plugin's log file; keep the log level at INFO or higher if you share logs.

## Which settings narrow what

- `domains` turns whole kinds of device on or off. Only lights and switches are on by default; locks, thermostats, door/window and motion sensors and numeric sensors are opt-in.
- `integration` narrows only lights and switches, to the Home Assistant integrations you list.
- `binary_classes` and `sensor_classes` choose which binary sensors and which numeric sensors are added (when those kinds are turned on).
- `hide` removes any single device by a word in its id or name, whatever its kind.

A typical Home Assistant has hundreds of sensors. The default `sensor_classes` is therefore only `temperature, humidity`, and many of those temperatures are calculated values (dew point, feels like, heat index, wind chill, wet bulb). Put `dew point, feels like, heat index, wind chill, wet bulb` in `hide` to leave those out. Turn on more classes one at a time, so you can see how many nodes each one adds.

## Locks: read this first

Locks are off until you add `lock` to `domains`. The **Lock** and **Unlock** buttons send the command straight to Home Assistant. Anything in eisy that can press them, including programs and UD Mobile, can lock or unlock that device. Locks that need a PIN code are not supported. While a lock is moving (locking or unlocking) the node keeps showing its last state until Home Assistant reports the result, which can take up to 15 seconds.

## Thermostats

Thermostats are off until you add `climate` to `domains`.

- In heat/cool (range) mode Home Assistant keeps a low and a high target. Heat Setpoint changes the low one and Cool Setpoint changes the high one; the other is sent back unchanged.
- A thermostat with a single target temperature accepts the Heat Setpoint in Heat mode and the Cool Setpoint in Cool mode. A Cool Setpoint sent in Heat mode (and the reverse) is ignored and a warning is logged.
- Setpoints are limited to the minimum and maximum Home Assistant reports for the thermostat.
- Mode: Auto sends `heat_cool` when the thermostat offers it, otherwise `auto`. A mode the thermostat does not offer is ignored and logged.
- Fan: Auto, On, Off, Low, Medium and High are understood. Any other fan mode shows as Other and cannot be set from eisy.
- Preset modes (Home Assistant's eco, away and so on) are not supported yet.
- The command values are taken in the temperature unit Home Assistant uses for that thermostat.

## Adding other devices, for example Tapo plugs

Add the device to Home Assistant first. Home Assistant's built-in TP-Link integration, whose name is `tplink`, is the one that covers Tapo and Kasa plugs, and plugs appear in Home Assistant as `switch` entities. Then add `tplink` to the plugin's `integration` setting after the existing one, like `cync_lights, tplink`, and press Discover. This has not been tried on real hardware with this plugin. Some newer Tapo firmware may not work with the built-in integration; if Home Assistant itself cannot control the plug, this plugin cannot either.

## Hiding devices

The `hide` setting matches words against the Home Assistant entity id (for example `switch.office_fan`) and the device name, ignoring capitals. It only stops new devices from being added. A node that is already in eisy stays; delete it by hand in the Admin Console if you do not want it.

## Removing extra nodes

If the settings were once wider, or a device was deleted in Home Assistant, eisy still has its node. On the Home Assistant controller node press **Show Extra Nodes**: the plugin page lists the nodes your current settings no longer ask for, and nothing is changed. Check the list, then press **Remove Extra Nodes** to remove exactly those. Programs, scenes and favorites that use a removed node stop working for it. Nothing is removed if Home Assistant cannot be reached or the integration filter returns nothing.

## If a device shows up as the wrong kind of node

A node's type is chosen when it is first added. If you add devices with an older version (0.1.0 made every Home Assistant light a dimmer node), delete the nodes in the Admin Console and restart the plugin, or press Discover, so they are added again with the right type. Since 0.1.2 the On/Off node always reports its status as Off/On, even if eisy still holds the old dimmer unit (%) from the earlier node record.

## Limits and things to know

- Color: only color temperature is supported. RGB color and light effects are not.
- Scenes: the nodes can be used in programs. They are not set up as native eisy scene members.
- Not handled yet: covers, fans, vacuums, media players, cameras, alarm panels, binary sensors of other classes (moisture, smoke, gas, battery, problem), non-numeric sensors, and sensors without a known unit.
- Devices that Home Assistant reports as unavailable keep their last values in eisy. A numeric sensor that is unavailable (or not a number) at the moment of discovery is skipped, and is added by a later discovery once it has a value.
- If a light is unavailable at the moment it is first discovered, its supported modes may be missing and it is treated as a dimmable light.
- Nodes are never removed automatically. See **Removing extra nodes** below.
- A dimmable light without color temperature keeps showing 0 K.
- A sensor's unit is fixed when its node is added; if its unit in Home Assistant changes later, delete the node and press Discover.
- Cync allows only one live connection per account. That limit applies to Home Assistant's own Cync connection, not to this plugin.

## Files

`plugin.py` is the controller. `ha_light.py`, `ha_switch.py`, `ha_opening.py`, `ha_motion.py`, `ha_lock.py`, `ha_climate.py` and `ha_sensor.py` are the device nodes. `ha_core.py` holds the Home Assistant client, the state readers and the discovery and polling logic.

## Status of this version (0.4.0)

0.4.0 adds the Show Extra Nodes and Remove Extra Nodes buttons.

Unit tests cover the Home Assistant reply parsing for every device kind, the device-kind choice, the settings (including the lights-and-switches-only default), discovery, the commands (using fake Home Assistant replies) and the match between the code and the profile. The thermostat tests use a reply copied from a real Home Assistant thermostat (heat/cool mode, Fahrenheit).

On a real eisy through a Nabu Casa address, version 0.1.2 was confirmed to connect, find four Cync devices, add nodes and turn them on and off. For 0.3.0, nodes of the new kinds were created on a real eisy and some of them read values, but no command has been sent to a real lock or thermostat, and everything else added in 0.3.0 is tested only with fake replies. Dimmable lights, color temperature, real Home Assistant switches and Tapo plugs have not been tried on real hardware either.

## License Notice

This plugin's development referenced the following source(s), whose license is not on the standard permissive allowlist. Review their license terms before relying on or redistributing this plugin:

- [martydingo/homeassistant-api-client-python](https://github.com/martydingo/homeassistant-api-client-python) -- license: unknown
- [GitHub - HallyAus/Tapo: Home Assistant custom integration for TP-Link Tapo and Kasa devices via the cloud · GitHub](https://github.com/HallyAus/Tapo) -- license: GPL-3.0

See LICENSE.md for full third-party attribution.
