"""Home Assistant light node."""
import udi_interface

from ha_core import FORCE_FIRST_READS, LOGGER, light_values, parse_number


class HaLight(udi_interface.Node):
    id = "ha_light"
    drivers = [
        {'driver': 'ST', 'value': 0, 'uom': 51},
        {'driver': 'COLOR_TEMP', 'value': 0, 'uom': 26},
    ]

    def __init__(self, poly, primary, address, name, hub=None, entity_id=''):
        super().__init__(poly, primary, address, name)
        self.hub = hub
        self.entity_id = entity_id
        self._reads = 0
        self._unavailable = False

    def apply_state(self, state_obj):
        vals = light_values(state_obj)
        force = self._reads < FORCE_FIRST_READS
        self._reads += 1
        if not vals['available']:
            if not self._unavailable:
                LOGGER.warning('%s is unavailable in Home Assistant; keeping the last values.', self.entity_id)
                self._unavailable = True
            return
        self._unavailable = False
        self.setDriver('ST', vals['level'], report=True, force=force)
        if vals['kelvin'] is not None:
            self.setDriver('COLOR_TEMP', vals['kelvin'], report=True, force=force)

    def cmd_on(self, command=None):
        data = {'entity_id': self.entity_id}
        level = parse_number(command)
        pct = None
        if level is not None:
            pct = max(1, min(100, int(round(level))))
            data['brightness_pct'] = pct
        if self.hub.call_service('light', 'turn_on', data):
            if pct is not None:
                self.setDriver('ST', pct, report=True)
            self.hub.refresh_later(self)

    def cmd_off(self, command=None):
        if self.hub.call_service('light', 'turn_off', {'entity_id': self.entity_id}):
            self.setDriver('ST', 0, report=True)
            self.hub.refresh_later(self)

    def cmd_set_ct(self, command=None):
        kelvin = parse_number(command)
        if kelvin is None:
            LOGGER.error('Set Color Temp for %s needs a Kelvin value.', self.entity_id)
            return
        kelvin = int(round(kelvin))
        data = {'entity_id': self.entity_id, 'color_temp_kelvin': kelvin}
        if self.hub.call_service('light', 'turn_on', data):
            self.setDriver('COLOR_TEMP', kelvin, report=True)
            self.hub.refresh_later(self)

    def cmd_query(self, command=None):
        self.hub.refresh_node(self)

    commands = {"DON": cmd_on, "DOF": cmd_off, "SET_CT": cmd_set_ct, "QUERY": cmd_query}
