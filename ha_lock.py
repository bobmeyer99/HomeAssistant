"""Home Assistant lock node.

Lock and Unlock go straight to Home Assistant's lock service. Locks that need a PIN code
are not supported. The node never guesses a result: it shows what Home Assistant reports.
"""
import udi_interface

from ha_core import FORCE_FIRST_READS, LOGGER, lock_values


class HaLock(udi_interface.Node):
    id = "ha_lock"
    # Unit 11: Unlocked = 0, Locked = 100, Unknown = 101, Jammed = 102 (names come from the profile).
    drivers = [
        {'driver': 'ST', 'value': 101, 'uom': 11},
    ]

    def __init__(self, poly, primary, address, name, hub=None, entity_id=''):
        super().__init__(poly, primary, address, name)
        self.hub = hub
        self.entity_id = entity_id
        self._reads = 0
        self._unavailable = False

    def apply_state(self, state_obj):
        vals = lock_values(state_obj)
        force = self._reads < FORCE_FIRST_READS
        self._reads += 1
        if not vals['available']:
            if not self._unavailable:
                LOGGER.warning('%s is unavailable in Home Assistant; keeping the last value.', self.entity_id)
                self._unavailable = True
            return
        self._unavailable = False
        if vals['level'] is None:
            # locking / unlocking / opening: wait for Home Assistant to report the result.
            return
        self.setDriver('ST', vals['level'], report=True, force=force)

    def cmd_lock(self, command=None):
        if self.hub.call_service('lock', 'lock', {'entity_id': self.entity_id}):
            self.hub.refresh_later(self)

    def cmd_unlock(self, command=None):
        if self.hub.call_service('lock', 'unlock', {'entity_id': self.entity_id}):
            self.hub.refresh_later(self)

    def cmd_query(self, command=None):
        self.hub.refresh_node(self)

    commands = {"LOCK": cmd_lock, "UNLOCK": cmd_unlock, "QUERY": cmd_query}
