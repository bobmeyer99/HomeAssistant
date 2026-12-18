# Home Assistant

# Home Assistant

Brings the lights and switches that Home Assistant manages into eisy, so you can see them and control them from the Admin Console, programs and UD Mobile. It was written for Cync devices that are added to Home Assistant through its Cync integration, but it works with any Home Assistant light or switch.

The plugin talks only to Home Assistant's own web (REST) API. Home Assistant handles the Cync account, the login and the emailed codes. Nothing in this plugin contacts Cync directly.

## What you get

- One **Home Assistant** controller node with a Discover button.
- One node per dimmable light: brightness in %, color temperature in Kelvin, and the commands On (with an optional level), Off, Set Color Temp and Query.
- One node per switch: Off/On, with the commands On, Off and Query.
- Devices that Home Assistant lists as lights but that only support on/off (no brightness, no color) get the simple On/Off node, not the dimmer node. The plugin decides this from the `supported_color_modes` that Home Assistant reports for the device. Commands still go to Home Assistant's `light` service for those.
- State is read from Home Assistant every 15 seconds, so changes made in the Cync app or in Home Assistant show up in eisy within about 15 seconds.
- New devices are picked up automatically about every 5 minutes, or at once when you press Discover.

## Setup

1. In Home Assistant: click your profile name (bottom left), open **Security**, scroll to **Long-lived access tokens**, click **Create token**, name it `eisy` and copy it.
2. In the plugin's settings on eisy:
   - `ha_url`: the address and port of Home Assistant, for example `http://192.168.0.216:8123`. If the eisy cannot reach that address (Home Assistant on Wi-Fi, for example), use your Nabu Casa remote address `https://xxxxxxxx.ui.nabu.casa`. The eisy cannot look up `.local` names such as `homeassistant.local`.
   - `ha_token`: paste the token.
   - `integration`: which Home Assistant integrations to list. Leave it as `cync_lights` for the Cync devices only, list several separated by commas (for example `cync_lights, tplink`), or clear it to list every light and switch in Home Assistant.
   - `hide`: optional, comma-separated words. A light or switch whose Home Assistant entity id or name contains one of them is not added (for example `fan, test`).
3. Save. The nodes should appear within a few seconds. Notices at the top of the plugin page explain anything that is wrong (wrong address, rejected token, no devices found).

The token lives only in the plugin's settings. Note that the framework's DEBUG log level writes custom settings, including the token, to the plugin's log file; keep the log level at INFO or higher if you share logs.

## Adding other devices, for example Tapo plugs

Add the device to Home Assistant first. Home Assistant's built-in TP-Link integration, whose name is `tplink`, is the one that covers Tapo and Kasa plugs, and plugs appear in Home Assistant as `switch` entities. Then add `tplink` to the plugin's `integration` setting after the existing one, like `cync_lights, tplink`, and press Discover. This has not been tried on real hardware with this plugin. Some newer Tapo firmware may not work with the built-in integration; if Home Assistant itself cannot control the plug, this plugin cannot either.

Any other Home Assistant integration that creates `light` or `switch` entities can be listed the same way, using its Home Assistant integration name.

## Hiding devices

The `hide` setting matches words against the Home Assistant entity id (for example `switch.office_fan`) and the device name, ignoring capitals. It only stops new devices from being added. A node that is already in eisy stays; delete it by hand in the Admin Console if you do not want it.

## If a device shows up as the wrong kind of node

A node's type is chosen when it is first added. If you add devices with an older version (0.1.0 made every Home Assistant light a dimmer node), delete the nodes in the Admin Console and restart the plugin, or press Discover, so they are added again with the right type. Since 0.1.2 the On/Off node always reports its status as Off/On, even if eisy still holds the old dimmer unit (%) from the earlier node record.

## Limits and things to know

- Color: only color temperature is supported. RGB color and light effects are not.
- Scenes: the nodes can be used in programs. They are not set up as native eisy scene members.
- Only Home Assistant `light` and `switch` entities are handled. Sensors, fans, locks and so on are not.
- Devices that Home Assistant reports as unavailable keep their last values in eisy. If a device is unavailable at the moment it is first discovered, its supported modes may be missing and it is treated as a dimmable light.
- Nodes are only added, never removed. If you delete a device in Home Assistant, or start hiding it, delete its node in eisy by hand.
- A dimmable light without color temperature keeps showing 0 K.
- Cync allows only one live connection per account. That limit now applies to Home Assistant's own Cync connection, not to this plugin.

## Files

`plugin.py` is the controller, `ha_light.py` and `ha_switch.py` are the device nodes, and `ha_core.py` holds the Home Assistant client and the discovery and polling logic.

## Status of this version (0.2.0)

Unit tests cover the Home Assistant reply parsing, the integration filter (one name and several names), the hide setting, node discovery, node-type choice, the commands, the settings handling and the On/Off unit fix, using fake Home Assistant replies. On a real eisy, through a Nabu Casa address, version 0.1.2 was confirmed to connect, to find four Cync devices with the `cync_lights` filter, to add nodes for them, and the owner confirmed that the On and Off buttons work on those devices. The several-integrations list and the hide setting are new in 0.2.0 and have been tested only with fake replies so far. Only on/off devices (Cync switches exposed as lights) have been tried on real hardware; dimmable lights, color temperature, real Home Assistant switches and Tapo plugs have not.

## License Notice

This plugin's development referenced the following source(s), whose license is not on the standard permissive allowlist. Review their license terms before relying on or redistributing this plugin:

- [martydingo/homeassistant-api-client-python](https://github.com/martydingo/homeassistant-api-client-python) -- license: unknown
- [GitHub - HallyAus/Tapo: Home Assistant custom integration for TP-Link Tapo and Kasa devices via the cloud · GitHub](https://github.com/HallyAus/Tapo) -- license: GPL-3.0

See LICENSE.md for full third-party attribution.
