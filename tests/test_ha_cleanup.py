"""Tests for Show Extra Nodes / Remove Extra Nodes."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from ha_core import HaError, entity_address  # noqa: E402
from test_ha_core import make_hub  # noqa: E402

STATES = [
    {'entity_id': 'switch.cync', 'state': 'on', 'attributes': {'friendly_name': 'Cync'}},
    {'entity_id': 'switch.other', 'state': 'on', 'attributes': {'friendly_name': 'Other'}},
]


def setup(allowed=('switch.cync',)):
    hub = make_hub(STATES, integration='cync_lights', api_kwargs={'integration': list(allowed)})
    removed = []
    db = [{'address': hub.controller.address, 'name': 'Controller'},
          {'address': entity_address('switch.cync'), 'name': 'Cync'},
          {'address': entity_address('switch.other'), 'name': 'Other'},
          {'address': 'n123', 'name': 'Old sensor'}]
    hub.controller.poly.getNodesFromDb = lambda: db
    hub.controller.poly.delNode = removed.append
    hub.remove_delay = 0
    return hub, removed


def test_show_lists_only_extras_and_removes_nothing():
    hub, removed = setup()
    assert sorted(hub.show_extra().values()) == ['Old sensor', 'Other']
    assert removed == []


def test_remove_needs_a_preview_then_removes_only_extras():
    hub, removed = setup()
    assert hub.remove_extra() == 0 and removed == []
    hub.show_extra()
    assert hub.remove_extra() == 2
    assert sorted(removed) == sorted([entity_address('switch.other'), 'n123'])
    assert hub.show_extra() == {}


def test_nothing_is_removed_when_the_filter_finds_nothing():
    hub, removed = setup(allowed=())
    assert hub.show_extra() == {}
    assert hub.remove_extra() == 0 and removed == []


def test_nothing_is_removed_when_home_assistant_fails_after_the_preview():
    hub, removed = setup()
    hub.show_extra()
    hub.api.fail = HaError('network', 'down')
    assert hub.remove_extra() == 0 and removed == []
