"""Home Assistant numeric sensor node (read only).

One node class for every supported sensor kind: the unit (F/C, %, W, kWh, V ...) is chosen
per node from the sensor's device class and unit, and passed to setDriver on every read.
"""
import udi_interface

from ha_core import FORCE_FIRST_READS, LOGGER, sensor_uom, sensor_values


class HaSensor(udi_interface.Node):
    id = "ha_sensor"
    drivers = [
        {'driver': 'ST', 'value': 0, 'uom': 17},
    ]

    def __init__(self, poly, primary, address, name, hub=None, entity_id='', uom=None):
        super().__init__(poly, primary, address, name)
        self.uom = uom or 17
        # Node.__init__ copies the unit stored in PG3's database over the class default;
        # make this node's own unit win, and report it when the node is added.
        for drv in self.drivers:
            if drv.get('driver') == 'ST':
                drv['uom'] = self.uom
        self.hub = hub
        self.entity_id = entity_id
        self._reads = 0
        self._unavailable = False

    def apply_state(self, state_obj):
        vals = sensor_values(state_obj)
        force = self._reads < FORCE_FIRST_READS
        self._reads += 1
        if not vals['available']:
            if not self._unavailable:
                LOGGER.warning('%s is unavailable or not a number in Home Assistant; keeping the last value.',
                               self.entity_id)
                self._unavailable = True
            return
        self._unavailable = False
        uom = sensor_uom(state_obj) or self.uom
        self.setDriver('ST', vals['value'], report=True, force=force, uom=uom)

    def cmd_query(self, command=None):
        self.hub.refresh_node(self)

    commands = {"QUERY": cmd_query}
