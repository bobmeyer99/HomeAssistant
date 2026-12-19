"""Tests for the 0.3.0 device kinds: binary sensors, locks, thermostats, numeric sensors."""
import json
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import ha_climate  # noqa: E402
import ha_core  # noqa: E402
import ha_lock  # noqa: E402
import ha_motion  # noqa: E402
import ha_opening  # noqa: E402
import ha_sensor  # noqa: E402
from ha_climate import HaClimate  # noqa: E402
from ha_core import (SENSOR_UOMS, HaHub, binary_values, climate_values, entity_address,  # noqa: E402
                     entity_kind, fan_mode_for_index, hvac_mode_for_index, lock_values,
                     sensor_uom, sensor_values, setpoint_data)
from ha_lock import HaLock  # noqa: E402
from ha_motion import HaMotion  # noqa: E402
from ha_opening import HaOpening  # noqa: E402
from ha_sensor import HaSensor  # noqa: E402
from test_ha_core import FakeController, FakeHub, FakeNode, make_hub  # noqa: E402

DEG_F = '\u00b0F'
DEG_C = '\u00b0C'

# A reply shaped like the real thermostat seen in Home Assistant (heat/cool mode, Fahrenheit).
DINING = {'entity_id': 'climate.dining_room', 'state': 'heat_cool', 'attributes': {
    'friendly_name': 'Dining Room', 'hvac_modes': ['heat', 'cool', 'heat_cool', 'off'],
    'temperature_unit': DEG_F, 'min_temp': 50, 'max_temp': 90, 'fan_modes': ['on', 'off'],
    'preset_modes': ['none', 'eco'], 'current_temperature': 65, 'temperature': None,
    'target_temp_high': 83, 'target_temp_low': 66, 'current_humidity': 57.0, 'fan_mode': 'off',
    'hvac_action': 'heating', 'preset_mode': 'none'}}

KIND_STATES = [
    {'entity_id': 'light.kitchen', 'state': 'on', 'attributes': {'friendly_name': 'Kitchen', 'brightness': 128}},
    {'entity_id': 'switch.plug', 'state': 'on', 'attributes': {'friendly_name': 'Plug'}},
    {'entity_id': 'lock.car', 'state': 'locked', 'attributes': {'friendly_name': 'Car Doors'}},
    DINING,
    {'entity_id': 'binary_sensor.front_door', 'state': 'off',
     'attributes': {'friendly_name': 'Front Door', 'device_class': 'door'}},
    {'entity_id': 'binary_sensor.hall_motion', 'state': 'on',
     'attributes': {'friendly_name': 'Hall Motion', 'device_class': 'motion'}},
    {'entity_id': 'binary_sensor.leak', 'state': 'off',
     'attributes': {'friendly_name': 'Leak', 'device_class': 'moisture'}},
    {'entity_id': 'binary_sensor.plain', 'state': 'off', 'attributes': {'friendly_name': 'Plain'}},
    {'entity_id': 'sensor.attic_temp', 'state': '71.5',
     'attributes': {'friendly_name': 'Attic Temperature', 'device_class': 'temperature',
                    'unit_of_measurement': DEG_F}},
    {'entity_id': 'sensor.dew', 'state': '40',
     'attributes': {'friendly_name': 'Dew Point', 'device_class': 'temperature',
                    'unit_of_measurement': DEG_F}},
    {'entity_id': 'sensor.garage_power', 'state': '12',
     'attributes': {'friendly_name': 'Garage Power', 'device_class': 'power', 'unit_of_measurement': 'W'}},
    {'entity_id': 'sensor.broken', 'state': 'unavailable',
     'attributes': {'friendly_name': 'Broken', 'device_class': 'temperature', 'unit_of_measurement': DEG_F}},
    {'entity_id': 'sensor.text', 'state': 'abc',
     'attributes': {'friendly_name': 'Text', 'device_class': 'temperature', 'unit_of_measurement': DEG_F}},
    {'entity_id': 'sensor.nodevice', 'state': '5', 'attributes': {'friendly_name': 'No class'}},
]

# The 'domains' value that turns every kind on (the plugin's own default is only light, switch).
ALL_KINDS = 'light, switch, lock, climate, binary_sensor, sensor'

DEFAULT_NODES = ['binary_sensor.front_door', 'binary_sensor.hall_motion', 'climate.dining_room',
                 'light.kitchen', 'lock.car', 'sensor.attic_temp', 'sensor.dew', 'switch.plug']


def state(entity_id, st, **attrs):
    return {'entity_id': entity_id, 'state': st, 'attributes': attrs}


# ---- readers -------------------------------------------------------------------------

def test_binary_values():
    assert binary_values({'state': 'on'}) == {'available': True, 'on': True}
    assert binary_values({'state': 'off'}) == {'available': True, 'on': False}
    assert binary_values({'state': 'unavailable'})['available'] is False
    assert binary_values({'state': 'unknown'})['available'] is False
    assert binary_values(None)['available'] is False


def test_lock_values():
    assert lock_values({'state': 'locked'})['level'] == 100
    assert lock_values({'state': 'unlocked'})['level'] == 0
    assert lock_values({'state': 'open'})['level'] == 0
    assert lock_values({'state': 'jammed'})['level'] == 102
    moving = lock_values({'state': 'locking'})
    assert moving['available'] is True and moving['level'] is None
    assert lock_values({'state': 'unlocking'})['level'] is None
    assert lock_values({'state': 'unavailable'})['available'] is False
    assert lock_values(None)['available'] is False


def test_sensor_uom_and_values():
    assert sensor_uom(state('sensor.a', '1', device_class='temperature', unit_of_measurement=DEG_F)) == 17
    assert sensor_uom(state('sensor.a', '1', device_class='temperature', unit_of_measurement=DEG_C)) == 4
    assert sensor_uom(state('sensor.a', '1', device_class='humidity', unit_of_measurement='%')) == 22
    assert sensor_uom(state('sensor.a', '1', device_class='battery', unit_of_measurement='%')) == 51
    assert sensor_uom(state('sensor.a', '1', device_class='power', unit_of_measurement='W')) == 73
    assert sensor_uom(state('sensor.a', '1', device_class='pressure', unit_of_measurement='psi')) == 138
    assert sensor_uom(state('sensor.a', '1', device_class='temperature', unit_of_measurement='K')) is None
    assert sensor_uom(state('sensor.a', '1', unit_of_measurement='W')) is None
    assert sensor_uom(None) is None
    assert sensor_values({'state': '71.456'}) == {'available': True, 'value': 71.46}
    assert sensor_values({'state': '-3'})['value'] == -3.0
    for bad in ('abc', 'unavailable', 'unknown', 'nan', 'inf', None):
        assert sensor_values({'state': bad})['available'] is False
    assert sensor_values(None)['available'] is False


def test_climate_values_heat_cool_thermostat():
    vals = climate_values(DINING)
    assert vals == {'available': True, 'uom': 17, 'temp': 65, 'sph': 66, 'spc': 83, 'mode': 3,
                    'action': 1, 'humidity': 57, 'fan': 2}


def test_climate_values_single_target_modes():
    heat = climate_values(state('climate.a', 'heat', temperature=68, current_temperature=70,
                                temperature_unit=DEG_F))
    assert heat['sph'] == 68 and heat['spc'] is None and heat['mode'] == 1
    cool = climate_values(state('climate.a', 'cool', temperature=75, temperature_unit=DEG_F))
    assert cool['spc'] == 75 and cool['sph'] is None and cool['mode'] == 2
    auto = climate_values(state('climate.a', 'auto', temperature=72))
    assert auto['sph'] == 72 and auto['spc'] == 72 and auto['mode'] == 3
    off = climate_values(state('climate.a', 'off', temperature=72))
    assert off['sph'] is None and off['spc'] is None and off['mode'] == 0


def test_climate_values_celsius_unknown_values_and_unavailable():
    metric = climate_values(state('climate.a', 'heat', temperature_unit=DEG_C, current_temperature=21.26))
    assert metric['uom'] == 4 and metric['temp'] == 21.3
    odd = climate_values(state('climate.a', 'heat', fan_mode='diffuse', hvac_action='somethingnew'))
    assert odd['fan'] == 6 and odd['action'] is None
    assert climate_values(state('climate.a', 'weird_mode'))['mode'] is None
    assert climate_values(state('climate.a', 'unavailable'))['available'] is False
    assert climate_values(None)['available'] is False


def test_hvac_and_fan_index_lookups():
    modes = ['heat', 'cool', 'heat_cool', 'off']
    assert hvac_mode_for_index(0, modes) == 'off'
    assert hvac_mode_for_index(1, modes) == 'heat'
    assert hvac_mode_for_index(3, modes) == 'heat_cool'
    assert hvac_mode_for_index(3, ['heat', 'auto']) == 'auto'
    assert hvac_mode_for_index(6, modes) is None
    assert hvac_mode_for_index(99, modes) is None
    assert hvac_mode_for_index(1, None) is None
    assert fan_mode_for_index(1, ['on', 'off']) == 'on'
    assert fan_mode_for_index(2, ['on', 'off']) == 'off'
    assert fan_mode_for_index(0, ['on', 'off']) is None
    assert fan_mode_for_index(0, ['Auto', 'On']) == 'Auto'
    assert fan_mode_for_index(6, ['on']) is None


# ---- setpoints --------------------------------------------------------------------------

def test_setpoint_data_range_mode_keeps_the_other_target():
    assert setpoint_data('climate.d', DINING, 'heat', 68) == {
        'entity_id': 'climate.d', 'target_temp_low': 68, 'target_temp_high': 83}
    assert setpoint_data('climate.d', DINING, 'cool', 80.5) == {
        'entity_id': 'climate.d', 'target_temp_low': 66, 'target_temp_high': 80.5}


def test_setpoint_data_is_clamped_to_the_device_limits():
    assert setpoint_data('climate.d', DINING, 'cool', 120)['target_temp_high'] == 90
    assert setpoint_data('climate.d', DINING, 'heat', 10)['target_temp_low'] == 50


def test_setpoint_data_single_target():
    heat = state('climate.a', 'heat', temperature=68, min_temp=45, max_temp=95)
    assert setpoint_data('climate.a', heat, 'heat', 70) == {'entity_id': 'climate.a', 'temperature': 70}
    assert setpoint_data('climate.a', heat, 'cool', 75) is None  # not used in heat mode
    cool = state('climate.a', 'cool', temperature=75)
    assert setpoint_data('climate.a', cool, 'cool', 74) == {'entity_id': 'climate.a', 'temperature': 74}
    assert setpoint_data('climate.a', cool, 'heat', 70) is None
    auto = state('climate.a', 'auto', temperature=72)
    assert setpoint_data('climate.a', auto, 'heat', 70) is not None
    assert setpoint_data('climate.a', auto, 'cool', 74) is not None


def test_setpoint_data_one_range_end_missing_uses_limits():
    half = state('climate.a', 'heat_cool', target_temp_low=66, target_temp_high=None, min_temp=50, max_temp=90)
    assert setpoint_data('climate.a', half, 'heat', 68) == {
        'entity_id': 'climate.a', 'target_temp_low': 68, 'target_temp_high': 90}


def test_setpoint_data_without_a_known_state():
    assert setpoint_data('climate.a', None, 'heat', 70) is None


# ---- which node an entity becomes ---------------------------------------------------------------

def test_entity_kind():
    kinds = {s['entity_id']: entity_kind(s) for s in KIND_STATES}
    assert kinds == {
        'light.kitchen': 'light', 'switch.plug': 'switch', 'lock.car': 'lock',
        'climate.dining_room': 'climate', 'binary_sensor.front_door': 'opening',
        'binary_sensor.hall_motion': 'motion', 'binary_sensor.leak': None, 'binary_sensor.plain': None,
        'sensor.attic_temp': 'sensor', 'sensor.dew': 'sensor', 'sensor.garage_power': None,
        'sensor.broken': None, 'sensor.text': None, 'sensor.nodevice': None}


def test_entity_kind_follows_the_class_settings():
    power = state('sensor.p', '12', device_class='power', unit_of_measurement='W')
    assert entity_kind(power, sensor_classes=('power',)) == 'sensor'
    assert entity_kind(power, sensor_classes=('temperature',)) is None
    occ = state('binary_sensor.o', 'on', device_class='occupancy')
    assert entity_kind(occ) is None
    assert entity_kind(occ, binary_classes=('occupancy',)) == 'motion'
    garage = state('binary_sensor.g', 'off', device_class='garage_door')
    assert entity_kind(garage, binary_classes=('garage_door',)) == 'opening'
    assert entity_kind(state('cover.x', 'open')) is None
    assert entity_kind(None) is None


def test_entity_address_prefixes_are_distinct_and_short():
    ids = ['light.a', 'switch.a', 'lock.a', 'climate.a', 'binary_sensor.a', 'sensor.a']
    addresses = [entity_address(i) for i in ids]
    assert len(set(addresses)) == len(ids)
    assert all(len(a) <= 14 and a.isalnum() for a in addresses)
    assert [a[0] for a in addresses] == ['l', 's', 'k', 'c', 'b', 'n']


# ---- hub: settings and discovery ----------------------------------------------------------------

def make_kinds_hub(states, integration='', api_kwargs=None, hide='', **settings):
    hub = make_hub(states, integration=integration, api_kwargs=api_kwargs, hide=hide)
    hub.special_calls = []
    settings.setdefault('domains', ALL_KINDS)

    def fake_special(kind, address, name, entity_id, state_obj=None):
        hub.special_calls.append((kind, entity_id))
        return FakeNode(entity_id)

    hub.make_special_node = fake_special
    for key, value in settings.items():
        setattr(hub, key, value)
    return hub


def test_settings_defaults():
    hub = HaHub(FakeController())
    assert hub.enabled_domains() == ('light', 'switch')
    assert hub.binary_class_set() == ('door', 'window', 'opening', 'motion')
    assert hub.sensor_class_set() == ('temperature', 'humidity')


def test_every_kind_is_added_when_domains_lists_them():
    hub = make_kinds_hub(KIND_STATES)
    assert hub.discover() is True
    assert sorted(hub.nodes) == DEFAULT_NODES
    assert dict((e, k) for k, e in hub.special_calls) == {
        'lock.car': 'lock', 'climate.dining_room': 'climate', 'binary_sensor.front_door': 'opening',
        'binary_sensor.hall_motion': 'motion', 'sensor.attic_temp': 'sensor', 'sensor.dew': 'sensor'}
    assert dict(hub.make_node_calls) == {'light.kitchen': False, 'switch.plug': False}


def test_default_discovery_adds_only_lights_and_switches():
    hub = make_kinds_hub(KIND_STATES, domains='')
    assert hub.discover() is True
    assert sorted(hub.nodes) == ['light.kitchen', 'switch.plug']
    assert hub.special_calls == []


def test_every_kind_other_than_lights_and_switches_is_opt_in():
    only_light_switch = {'light', 'switch'}
    assert set(ha_core.DEFAULT_DOMAINS) == only_light_switch
    assert set(ha_core.ALL_DOMAINS) - only_light_switch == {'lock', 'climate', 'binary_sensor', 'sensor'}
    for extra in ('lock', 'climate', 'binary_sensor', 'sensor'):
        hub = make_kinds_hub(KIND_STATES, domains='light, switch, ' + extra)
        hub.discover()
        assert any(kind != 'light' and kind != 'switch' for kind, _ in hub.special_calls), extra


def test_domains_setting_limits_kinds():
    hub = make_kinds_hub(KIND_STATES, domains='lock, climate')
    hub.discover()
    assert sorted(hub.nodes) == ['climate.dining_room', 'lock.car']
    legacy = make_kinds_hub(KIND_STATES, domains='light, switch')
    legacy.discover()
    assert sorted(legacy.nodes) == ['light.kitchen', 'switch.plug']
    assert legacy.special_calls == []


def test_class_settings_choose_binary_and_numeric_sensors():
    hub = make_kinds_hub(KIND_STATES, domains='binary_sensor, sensor', binary_classes='motion',
                         sensor_classes='power')
    hub.discover()
    assert sorted(hub.nodes) == ['binary_sensor.hall_motion', 'sensor.garage_power']


def test_hide_applies_to_every_kind():
    hub = make_kinds_hub(KIND_STATES, hide='dew point, car')
    hub.discover()
    assert 'sensor.dew' not in hub.nodes and 'lock.car' not in hub.nodes
    assert 'sensor.attic_temp' in hub.nodes


def test_integration_filter_narrows_only_lights_and_switches():
    hub = make_kinds_hub(KIND_STATES, integration='cync_lights',
                         api_kwargs={'integration': ['light.kitchen']})
    hub.discover()
    assert sorted(hub.nodes) == [e for e in DEFAULT_NODES if e != 'switch.plug']


def test_a_sensor_that_is_unavailable_at_first_is_added_later():
    states = [dict(s) for s in KIND_STATES]
    hub = make_kinds_hub(states)
    hub.discover()
    assert 'sensor.broken' not in hub.nodes
    for s in states:
        if s['entity_id'] == 'sensor.broken':
            s['state'] = '55'
    hub.discover()
    assert 'sensor.broken' in hub.nodes


def test_set_params_reads_the_new_settings_and_a_change_triggers_rediscovery():
    hub = HaHub(FakeController())
    base = {'ha_url': 'http://192.168.0.216:8123', 'ha_token': 'T', 'integration': 'cync_lights'}
    hub.set_params(base)
    assert (hub.domains, hub.binary_classes, hub.sensor_classes) == ('', '', '')
    hub.discovered = True
    hub.set_params(dict(base, domains=' lock ', binary_classes='door', sensor_classes=' power '))
    assert (hub.domains, hub.binary_classes, hub.sensor_classes) == ('lock', 'door', 'power')
    assert hub.discovered is False
    hub.discovered = True
    hub.set_params(dict(base, domains='lock', binary_classes='door', sensor_classes='power'))
    assert hub.discovered is True


def test_unknown_words_in_the_new_settings_raise_a_notice():
    hub = HaHub(FakeController())
    base = {'ha_url': 'http://192.168.0.216:8123', 'ha_token': 'T'}
    hub.set_params(dict(base, domains='lock, fan', binary_classes='door, moisture',
                        sensor_classes='temperature, wind'))
    note = hub.controller.poly.Notices['settings']
    assert 'fan' in note and 'moisture' in note and 'wind' in note
    hub.set_params(dict(base, domains='lock', binary_classes='door', sensor_classes='power'))
    assert 'settings' not in hub.controller.poly.Notices


class Recorder:
    def __init__(self, label):
        self.label = label

    def __call__(self, *args, **kwargs):
        return (self.label, args, kwargs)


@pytest.mark.parametrize('kind,module,attr', [
    ('lock', ha_lock, 'HaLock'), ('climate', ha_climate, 'HaClimate'),
    ('opening', ha_opening, 'HaOpening'), ('motion', ha_motion, 'HaMotion'),
    ('sensor', ha_sensor, 'HaSensor')])
def test_make_special_node_picks_the_right_class(monkeypatch, kind, module, attr):
    monkeypatch.setattr(module, attr, Recorder(kind))
    hub = HaHub(FakeController())
    sensor = state('sensor.p', '12', device_class='power', unit_of_measurement='W')
    label, args, kwargs = hub.make_special_node(kind, 'addr', 'Name', 'x.y', sensor)
    assert label == kind
    assert args[2:4] == ('addr', 'Name')
    if kind == 'sensor':
        assert kwargs['uom'] == 73


def test_make_special_node_rejects_an_unknown_kind():
    with pytest.raises(ValueError):
        HaHub(FakeController()).make_special_node('fan', 'a', 'n', 'fan.x')


def test_refresh_reaches_the_new_nodes():
    hub = make_kinds_hub(KIND_STATES)
    hub.discover()
    for node in hub.nodes.values():
        node.applied.clear()
    hub.refresh()
    assert all(len(n.applied) == 1 for n in hub.nodes.values())


# ---- nodes ----------------------------------------------------------------------------------------

def new_node(cls, entity_id, hub=None):
    node = cls.__new__(cls)
    node.hub = hub if hub is not None else FakeHub()
    node.entity_id = entity_id
    node._reads = 0
    node._unavailable = False
    node._last = None
    node.uom = 17
    node.drivers_set = []
    node.setDriver = lambda *a, **k: node.drivers_set.append((a, k))
    return node


def test_opening_node():
    node = new_node(HaOpening, 'binary_sensor.front_door')
    node.apply_state({'state': 'on'})
    node.apply_state({'state': 'off'})
    node.apply_state({'state': 'unavailable'})
    assert [a for a, _ in node.drivers_set] == [('ST', 0), ('ST', 100)]
    assert node.drivers_set[0][1]['force'] is True


def test_motion_node():
    node = new_node(HaMotion, 'binary_sensor.hall_motion')
    node.apply_state({'state': 'on'})
    node.apply_state({'state': 'off'})
    node.apply_state({'state': 'unknown'})
    assert [a for a, _ in node.drivers_set] == [('ST', 100), ('ST', 0)]


def test_read_only_nodes_only_accept_query():
    assert set(HaOpening.commands) == {'QUERY'} and set(HaMotion.commands) == {'QUERY'}
    hub = FakeHub()
    node = new_node(HaMotion, 'binary_sensor.hall_motion', hub)
    HaMotion.commands['QUERY'](node, {'cmd': 'QUERY'})
    assert hub.later == [node] and hub.calls == []


def test_lock_node_reports_only_settled_states():
    node = new_node(HaLock, 'lock.car')
    for st in ('locked', 'locking', 'unlocked', 'unlocking', 'jammed', 'unavailable'):
        node.apply_state({'state': st})
    assert [a for a, _ in node.drivers_set] == [('ST', 100), ('ST', 0), ('ST', 102)]


def test_lock_commands_call_the_lock_service_and_never_guess_the_result():
    hub = FakeHub()
    node = new_node(HaLock, 'lock.car', hub)
    HaLock.commands['LOCK'](node, {'cmd': 'LOCK'})
    HaLock.commands['UNLOCK'](node, {'cmd': 'UNLOCK'})
    assert hub.calls == [('lock', 'lock', {'entity_id': 'lock.car'}),
                         ('lock', 'unlock', {'entity_id': 'lock.car'})]
    assert node.drivers_set == []
    assert hub.later == [node, node]


def test_lock_command_failure_does_nothing_more():
    hub = FakeHub(ok=False)
    node = new_node(HaLock, 'lock.car', hub)
    HaLock.commands['UNLOCK'](node, {'cmd': 'UNLOCK'})
    assert len(hub.calls) == 1 and hub.later == []


def test_climate_apply_state_sets_every_driver_with_the_units():
    node = new_node(HaClimate, 'climate.dining_room')
    node.apply_state(DINING)
    got = {a[0]: (a[1], k) for a, k in node.drivers_set}
    assert {name: value for name, (value, _) in got.items()} == {
        'ST': 65, 'CLISPH': 66, 'CLISPC': 83, 'CLIMD': 3, 'CLIHCS': 1, 'CLIHUM': 57, 'HA_FAN': 2}
    for name in ('ST', 'CLISPH', 'CLISPC'):
        assert got[name][1]['uom'] == 17
    assert 'uom' not in got['CLIMD'][1]
    assert node._last is DINING
    node.drivers_set.clear()
    node.apply_state({'state': 'unavailable', 'attributes': {}})
    assert node.drivers_set == []
    assert node._last is DINING  # an unavailable reply must not wipe the last good state


def test_climate_celsius_thermostat_reports_unit_4():
    node = new_node(HaClimate, 'climate.metric')
    node.apply_state(state('climate.metric', 'heat', temperature_unit=DEG_C, current_temperature=20.5,
                           temperature=21))
    got = {a[0]: k for a, k in node.drivers_set}
    assert got['ST']['uom'] == 4 and got['CLISPH']['uom'] == 4


def test_climate_setpoint_commands():
    hub = FakeHub()
    node = new_node(HaClimate, 'climate.dining_room', hub)
    node.apply_state(DINING)
    HaClimate.commands['CLISPH'](node, {'cmd': 'CLISPH', 'value': '68'})
    HaClimate.commands['CLISPC'](node, {'cmd': 'CLISPC', 'value': '95'})
    assert hub.calls == [
        ('climate', 'set_temperature',
         {'entity_id': 'climate.dining_room', 'target_temp_low': 68, 'target_temp_high': 83}),
        ('climate', 'set_temperature',
         {'entity_id': 'climate.dining_room', 'target_temp_low': 66, 'target_temp_high': 90})]
    assert hub.later == [node, node]


def test_climate_setpoint_without_a_number_or_a_state_is_refused():
    hub = FakeHub()
    node = new_node(HaClimate, 'climate.dining_room', hub)
    HaClimate.commands['CLISPH'](node, {'cmd': 'CLISPH', 'value': '68'})  # state not read yet
    node.apply_state(DINING)
    HaClimate.commands['CLISPH'](node, {'cmd': 'CLISPH'})  # no number
    assert hub.calls == []


def test_climate_mode_command():
    hub = FakeHub()
    node = new_node(HaClimate, 'climate.dining_room', hub)
    HaClimate.commands['CLIMD'](node, {'value': '1'})  # state not read yet: modes unknown
    node.apply_state(DINING)
    HaClimate.commands['CLIMD'](node, {'value': '1'})
    HaClimate.commands['CLIMD'](node, {'value': '3'})
    HaClimate.commands['CLIMD'](node, {'value': '0'})
    HaClimate.commands['CLIMD'](node, {'value': '8'})  # dry: not offered
    HaClimate.commands['CLIMD'](node, {})  # no value
    assert [(c[1], c[2]['hvac_mode']) for c in hub.calls] == [
        ('set_hvac_mode', 'heat'), ('set_hvac_mode', 'heat_cool'), ('set_hvac_mode', 'off')]
    assert all(c[0] == 'climate' and c[2]['entity_id'] == 'climate.dining_room' for c in hub.calls)


def test_climate_fan_command():
    hub = FakeHub()
    node = new_node(HaClimate, 'climate.dining_room', hub)
    node.apply_state(DINING)
    HaClimate.commands['SET_FAN'](node, {'value': '1'})
    HaClimate.commands['SET_FAN'](node, {'value': '2'})
    HaClimate.commands['SET_FAN'](node, {'value': '3'})  # low: not offered
    assert [(c[1], c[2]['fan_mode']) for c in hub.calls] == [
        ('set_fan_mode', 'on'), ('set_fan_mode', 'off')]


def test_climate_command_failure_does_not_refresh():
    hub = FakeHub(ok=False)
    node = new_node(HaClimate, 'climate.dining_room', hub)
    node.apply_state(DINING)
    HaClimate.commands['CLIMD'](node, {'value': '1'})
    assert len(hub.calls) == 1 and hub.later == []


def test_sensor_node_reports_value_and_unit():
    node = new_node(HaSensor, 'sensor.garage_power')
    node.uom = 73
    node.apply_state(state('sensor.garage_power', '12.345', device_class='power', unit_of_measurement='W'))
    (args, kwargs), = node.drivers_set
    assert args == ('ST', 12.35) and kwargs['uom'] == 73 and kwargs['force'] is True
    node.drivers_set.clear()
    node.apply_state(state('sensor.garage_power', 'unavailable', device_class='power'))
    node.apply_state(state('sensor.garage_power', 'abc', device_class='power'))
    assert node.drivers_set == []


def test_sensor_node_follows_a_changed_unit_and_falls_back_to_its_own():
    node = new_node(HaSensor, 'sensor.t')
    node.uom = 17
    node.apply_state(state('sensor.t', '21', device_class='temperature', unit_of_measurement=DEG_C))
    node.apply_state(state('sensor.t', '22'))  # no unit in the reply: keep this node's own unit
    assert [k['uom'] for _, k in node.drivers_set] == [4, 17]


class StoredDriversPoly:
    """Fake poly whose database holds some other unit for the node."""

    def db_getNodeDrivers(self, address):
        return [{'driver': 'ST', 'value': 0, 'uom': 51}]


def test_sensor_node_uses_its_own_unit_whatever_the_database_holds():
    node = HaSensor(StoredDriversPoly(), 'controller', 'n1', 'Garage Power', hub=FakeHub(),
                    entity_id='sensor.garage_power', uom=73)
    assert [d['uom'] for d in node.drivers if d['driver'] == 'ST'] == [73]
    assert HaSensor.drivers[0]['uom'] == 17  # the class default is untouched
    default = HaSensor(StoredDriversPoly(), 'controller', 'n2', 'Other', hub=FakeHub(), entity_id='sensor.x')
    assert [d['uom'] for d in default.drivers] == [17]


# ---- profile consistency ----------------------------------------------------------------------------

def _profile():
    with open(os.path.join(ROOT, 'profile.json')) as handle:
        return json.load(handle)


NEW_CLASSES = [HaOpening, HaMotion, HaLock, HaClimate, HaSensor]


@pytest.mark.parametrize('cls', NEW_CLASSES)
def test_new_node_class_matches_profile(cls):
    profile = _profile()
    nodedef = [n for n in profile['nodedefs'] if n['id'] == cls.id][0]
    assert {p['id'] for p in nodedef['properties']} == {d['driver'] for d in cls.drivers}
    assert {c['id'] for c in nodedef['cmds']['accepts']} == set(cls.commands)
    for d in cls.drivers:
        prop = [p for p in nodedef['properties'] if p['id'] == d['driver']][0]
        editor = [e for e in profile['editors'] if e['id'] == prop['editor']][0]
        assert int(editor['ranges'][0]['uom']) == d['uom']


def test_sensor_editor_declares_every_supported_unit():
    editor = [e for e in _profile()['editors'] if e['id'] == 'ed_sensor'][0]
    declared = {int(r['uom']) for r in editor['ranges']}
    needed = {uom for units in SENSOR_UOMS.values() for uom in units.values()}
    assert needed <= declared


def test_temperature_editors_offer_fahrenheit_and_celsius():
    for editor_id in ('ed_temp', 'ed_setpoint'):
        editor = [e for e in _profile()['editors'] if e['id'] == editor_id][0]
        assert [int(r['uom']) for r in editor['ranges']] == [17, 4]


def test_every_node_class_in_the_profile_has_a_nodedef():
    ids = {n['id'] for n in _profile()['nodedefs']}
    assert {c.id for c in NEW_CLASSES} <= ids
