"""Home Assistant on/off node.

Used for real switches and also for 'light' entities that only support on/off.
Commands go to the entity's own Home Assistant domain (switch or light).
"""
import udi_interface

from ha_core import FORCE_FIRST_READS, LOGGER, switch_values


class HaSwitch(udi_interface.Node):
    id = "ha_switch"
    drivers = [
        {'driver': 'ST', 'value': 0, 'uom': 78},
    ]
    service_domain = 'switch'

    def __init__(self, poly, primary, address, name, hub=None, entity_id='', service_domain='switch'):
        super().__init__(poly, primary, address, name)
        # udi_interface's Node.__init__ copies the value AND unit stored in
        # PG3's database over the class defaults. A node that was first added
        # as a dimmer (unit 51, %) would keep that unit forever, so put the
        # units this class declares back.
        for drv in self.drivers:
            for declared in type(self).drivers:
                if drv.get('driver') == declared['driver']:
                    drv['uom'] = declared['uom']
        self.hub = hub
        self.entity_id = entity_id
        self.service_domain = service_domain
        self._reads = 0
        self._unavailable = False

    def apply_state(self, state_obj):
        vals = switch_values(state_obj)
        force = self._reads < FORCE_FIRST_READS
        self._reads += 1
        if not vals['available']:
            if not self._unavailable:
                LOGGER.warning('%s is unavailable in Home Assistant; keeping the last value.', self.entity_id)
                self._unavailable = True
            return
        self._unavailable = False
        self.setDriver('ST', vals['level'], report=True, force=force)

    def cmd_on(self, command=None):
        if self.hub.call_service(self.service_domain, 'turn_on', {'entity_id': self.entity_id}):
            self.setDriver('ST', 100, report=True)
            self.hub.refresh_later(self)

    def cmd_off(self, command=None):
        if self.hub.call_service(self.service_domain, 'turn_off', {'entity_id': self.entity_id}):
            self.setDriver('ST', 0, report=True)
            self.hub.refresh_later(self)

    def cmd_query(self, command=None):
        self.hub.refresh_node(self)

    commands = {"DON": cmd_on, "DOF": cmd_off, "QUERY": cmd_query}
