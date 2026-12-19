"""Home Assistant door / window / opening sensor node (read only)."""
import udi_interface

from ha_core import FORCE_FIRST_READS, LOGGER, binary_values


class HaOpening(udi_interface.Node):
    id = "ha_opening"
    # Unit 79: Open = 0, Closed = 100, Unknown = 101.
    drivers = [
        {'driver': 'ST', 'value': 101, 'uom': 79},
    ]

    def __init__(self, poly, primary, address, name, hub=None, entity_id=''):
        super().__init__(poly, primary, address, name)
        self.hub = hub
        self.entity_id = entity_id
        self._reads = 0
        self._unavailable = False

    def apply_state(self, state_obj):
        vals = binary_values(state_obj)
        force = self._reads < FORCE_FIRST_READS
        self._reads += 1
        if not vals['available']:
            if not self._unavailable:
                LOGGER.warning('%s is unavailable in Home Assistant; keeping the last value.', self.entity_id)
                self._unavailable = True
            return
        self._unavailable = False
        # Home Assistant: 'on' means open.
        self.setDriver('ST', 0 if vals['on'] else 100, report=True, force=force)

    def cmd_query(self, command=None):
        self.hub.refresh_node(self)

    commands = {"QUERY": cmd_query}
