"""Home Assistant thermostat (climate) node."""
import udi_interface

from ha_core import (FORCE_FIRST_READS, LOGGER, climate_values, fan_mode_for_index,
                     hvac_mode_for_index, parse_number, setpoint_data)


class HaClimate(udi_interface.Node):
    id = "ha_climate"
    # Temperatures are reported in the unit Home Assistant uses (17 = F, 4 = C): every
    # setDriver for them passes uom explicitly.
    drivers = [
        {'driver': 'ST', 'value': 0, 'uom': 17},
        {'driver': 'CLISPH', 'value': 0, 'uom': 17},
        {'driver': 'CLISPC', 'value': 0, 'uom': 17},
        {'driver': 'CLIMD', 'value': 0, 'uom': 67},
        {'driver': 'CLIHCS', 'value': 0, 'uom': 66},
        {'driver': 'CLIHUM', 'value': 0, 'uom': 22},
        {'driver': 'HA_FAN', 'value': 0, 'uom': 25},
    ]

    def __init__(self, poly, primary, address, name, hub=None, entity_id=''):
        super().__init__(poly, primary, address, name)
        self.hub = hub
        self.entity_id = entity_id
        self._reads = 0
        self._unavailable = False
        self._last = None

    def apply_state(self, state_obj):
        vals = climate_values(state_obj)
        force = self._reads < FORCE_FIRST_READS
        self._reads += 1
        if not vals['available']:
            if not self._unavailable:
                LOGGER.warning('%s is unavailable in Home Assistant; keeping the last values.', self.entity_id)
                self._unavailable = True
            return
        self._unavailable = False
        self._last = state_obj
        for driver, key in (('ST', 'temp'), ('CLISPH', 'sph'), ('CLISPC', 'spc')):
            if vals[key] is not None:
                self.setDriver(driver, vals[key], report=True, force=force, uom=vals['uom'])
        for driver, key in (('CLIMD', 'mode'), ('CLIHCS', 'action'), ('CLIHUM', 'humidity'), ('HA_FAN', 'fan')):
            if vals[key] is not None:
                self.setDriver(driver, vals[key], report=True, force=force)

    def _set_point(self, which, command):
        value = parse_number(command)
        if value is None:
            LOGGER.error('The %s setpoint command for %s needs a temperature.', which, self.entity_id)
            return
        data = setpoint_data(self.entity_id, self._last, which, value)
        if data is not None and self.hub.call_service('climate', 'set_temperature', data):
            self.hub.refresh_later(self)

    def cmd_heat_setpoint(self, command=None):
        self._set_point('heat', command)

    def cmd_cool_setpoint(self, command=None):
        self._set_point('cool', command)

    def cmd_mode(self, command=None):
        number = parse_number(command)
        index = None if number is None else int(round(number))
        attrs = (self._last or {}).get('attributes') or {}
        mode = hvac_mode_for_index(index, attrs.get('hvac_modes')) if index is not None else None
        if mode is None:
            LOGGER.error('%s does not offer thermostat mode %s (or has not reported its modes yet).',
                         self.entity_id, index)
            return
        if self.hub.call_service('climate', 'set_hvac_mode', {'entity_id': self.entity_id, 'hvac_mode': mode}):
            self.hub.refresh_later(self)

    def cmd_set_fan(self, command=None):
        number = parse_number(command)
        index = None if number is None else int(round(number))
        attrs = (self._last or {}).get('attributes') or {}
        mode = fan_mode_for_index(index, attrs.get('fan_modes')) if index is not None else None
        if mode is None:
            LOGGER.error('%s does not offer fan setting %s (or has not reported its fan modes yet).',
                         self.entity_id, index)
            return
        if self.hub.call_service('climate', 'set_fan_mode', {'entity_id': self.entity_id, 'fan_mode': mode}):
            self.hub.refresh_later(self)

    def cmd_query(self, command=None):
        self.hub.refresh_node(self)

    commands = {"CLISPH": cmd_heat_setpoint, "CLISPC": cmd_cool_setpoint, "CLIMD": cmd_mode,
                "SET_FAN": cmd_set_fan, "QUERY": cmd_query}
