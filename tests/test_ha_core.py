import json
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import ha_core  # noqa: E402
import ha_light  # noqa: E402
import ha_switch  # noqa: E402
from ha_core import (HaApi, HaError, HaHub, entity_address, is_hidden, is_onoff_light,  # noqa: E402
                     light_values, normalize_url, parse_number, split_list, switch_values)
from ha_light import HaLight  # noqa: E402
from ha_switch import HaSwitch  # noqa: E402

TOKEN = 'SECRET-TOKEN-VALUE'


class FakeNotices(dict):
    def delete(self, key):
        self.pop(key, None)


class FakePoly:
    def __init__(self):
        self.Notices = FakeNotices()
        self.added = []

    def getValidName(self, name):
        return name

    def getValidAddress(self, address):
        return address[:14]

    def addNode(self, node):
        self.added.append(node)
        return node


class FakeController:
    address = 'controller'

    def __init__(self):
        self.poly = FakePoly()


class FakeNode:
    def __init__(self, entity_id):
        self.entity_id = entity_id
        self.applied = []

    def apply_state(self, state_obj):
        self.applied.append(state_obj)


class FakeApi:
    """integration may be one list (answer for any name) or a dict name -> list."""

    def __init__(self, states, integration=None, integration_error=None):
        self._states = states
        self._integration = integration
        self._integration_error = integration_error
        self.integration_calls = []
        self.fail = None

    def states(self):
        if self.fail:
            raise self.fail
        return self._states

    def state(self, entity_id):
        return [s for s in self._states if s['entity_id'] == entity_id][0]

    def integration_entities(self, name):
        self.integration_calls.append(name)
        if self._integration_error:
            if isinstance(self._integration_error, dict):
                if name in self._integration_error:
                    raise self._integration_error[name]
            else:
                raise self._integration_error
        if isinstance(self._integration, dict):
            return self._integration.get(name, [])
        return self._integration


def make_hub(states, integration='', api_kwargs=None, hide=''):
    hub = HaHub(FakeController())
    hub.integration = integration
    hub.hide = hide
    hub.api = FakeApi(states, **(api_kwargs or {}))
    hub.make_node_calls = []

    def fake_make_node(domain, address, name, entity_id, onoff_only=False):
        hub.make_node_calls.append((entity_id, onoff_only))
        return FakeNode(entity_id)

    hub.make_node = fake_make_node
    return hub


STATES = [
    {'entity_id': 'light.kitchen', 'state': 'on', 'attributes': {'friendly_name': 'Kitchen', 'brightness': 128}},
    {'entity_id': 'light.hue_lamp', 'state': 'off', 'attributes': {'friendly_name': 'Hue Lamp'}},
    {'entity_id': 'switch.plug', 'state': 'on', 'attributes': {'friendly_name': 'Plug'}},
    {'entity_id': 'sensor.temp', 'state': '20', 'attributes': {}},
]


# ---- helpers ---------------------------------------------------------------

def test_normalize_url():
    assert normalize_url(' http://192.168.0.216:8123/ ') == 'http://192.168.0.216:8123'
    assert normalize_url('192.168.0.216:8123') == 'http://192.168.0.216:8123'
    assert normalize_url('') == ''
    assert normalize_url(None) == ''


def test_parse_number():
    assert parse_number({'value': '50'}) == 50.0
    assert parse_number({'value': None, 'query': {'K': '2700'}}) == 2700.0
    assert parse_number({'query': {'': '30'}}) == 30.0
    assert parse_number({}) is None
    assert parse_number(None) is None
    assert parse_number({'value': 'abc'}) is None


def test_entity_address_is_short_stable_and_distinct():
    a = entity_address('light.kitchen')
    assert a == entity_address('light.kitchen')
    assert len(a) <= 14
    assert a.isalnum()
    assert a != entity_address('light.kitchen2')
    assert a != entity_address('switch.kitchen')


def test_split_list():
    assert split_list('cync_lights') == ['cync_lights']
    assert split_list(' cync_lights ,tplink,, ') == ['cync_lights', 'tplink']
    assert split_list('tplink, TPLINK, Tplink') == ['tplink']
    assert split_list('') == []
    assert split_list(None) == []
    assert split_list('Living Room Hue Bridge, tplink') == ['Living Room Hue Bridge', 'tplink']


def test_is_hidden():
    state = {'entity_id': 'switch.office_fan', 'attributes': {'friendly_name': 'Desk Heater'}}
    assert is_hidden(state, ['fan']) is True
    assert is_hidden(state, ['FAN']) is True
    assert is_hidden(state, ['heater']) is True
    assert is_hidden(state, ['lamp', 'heater']) is True
    assert is_hidden(state, ['lamp']) is False
    assert is_hidden(state, []) is False
    assert is_hidden({'entity_id': 'light.a'}, ['a']) is True
    assert is_hidden(None, ['a']) is False


def test_light_values():
    assert light_values({'state': 'off', 'attributes': {}}) == {
        'available': True, 'on': False, 'level': 0, 'kelvin': None}
    on = light_values({'state': 'on', 'attributes': {'brightness': 255, 'color_temp_kelvin': 2700}})
    assert on['level'] == 100 and on['kelvin'] == 2700
    assert light_values({'state': 'on', 'attributes': {'brightness': 1}})['level'] == 1
    assert light_values({'state': 'on', 'attributes': {}})['level'] == 100
    assert light_values({'state': 'on', 'attributes': {'color_temp': 250}})['kelvin'] == 4000
    assert light_values({'state': 'unavailable', 'attributes': {}})['available'] is False
    assert light_values(None)['available'] is False


def test_switch_values():
    assert switch_values({'state': 'on'})['level'] == 100
    assert switch_values({'state': 'off'})['level'] == 0
    assert switch_values({'state': 'unknown'})['available'] is False


def test_is_onoff_light():
    def light(modes, entity='light.a'):
        return {'entity_id': entity, 'state': 'off', 'attributes': {'supported_color_modes': modes}}

    assert is_onoff_light(light(['onoff'])) is True
    assert is_onoff_light(light(['brightness'])) is False
    assert is_onoff_light(light(['color_temp', 'xy'])) is False
    assert is_onoff_light(light(['onoff', 'brightness'])) is False
    assert is_onoff_light(light([])) is False
    assert is_onoff_light(light(None)) is False
    assert is_onoff_light({'entity_id': 'light.a', 'state': 'off', 'attributes': {}}) is False
    assert is_onoff_light({'entity_id': 'light.a', 'state': 'off'}) is False
    assert is_onoff_light(light(['onoff'], entity='switch.a')) is False
    assert is_onoff_light(None) is False


# ---- API client --------------------------------------------------------------

class FakeResp:
    def __init__(self, status=200, data=None, text=''):
        self.status_code = status
        self._data = data
        self.text = text

    def json(self):
        if self._data is None:
            raise ValueError('no json')
        return self._data


def test_api_requires_url_and_token():
    with pytest.raises(HaError) as e:
        HaApi('http://x:8123', '').states()
    assert e.value.kind == 'config'


def test_api_sends_bearer_header_and_returns_states(monkeypatch):
    seen = {}

    def fake_request(method, url, headers=None, json=None, timeout=None):
        seen.update(method=method, url=url, headers=headers, timeout=timeout)
        return FakeResp(200, [{'entity_id': 'light.a'}])

    monkeypatch.setattr(ha_core.requests, 'request', fake_request)
    assert HaApi('http://h:8123/', TOKEN).states() == [{'entity_id': 'light.a'}]
    assert seen['url'] == 'http://h:8123/api/states'
    assert seen['headers']['Authorization'] == 'Bearer ' + TOKEN
    assert seen['timeout']


@pytest.mark.parametrize('status,kind', [(401, 'auth'), (403, 'auth'), (500, 'http'), (404, 'http')])
def test_api_http_errors(monkeypatch, status, kind):
    monkeypatch.setattr(ha_core.requests, 'request', lambda *a, **k: FakeResp(status, {}))
    with pytest.raises(HaError) as e:
        HaApi('http://h:8123', TOKEN).states()
    assert e.value.kind == kind
    assert TOKEN not in e.value.message


def test_api_network_error_never_contains_token(monkeypatch):
    def boom(*a, **k):
        raise ha_core.requests.exceptions.ConnectionError('refused ' + TOKEN)

    monkeypatch.setattr(ha_core.requests, 'request', boom)
    with pytest.raises(HaError) as e:
        HaApi('http://h:8123', TOKEN).states()
    assert e.value.kind == 'network'
    assert TOKEN not in e.value.message


def test_api_unexpected_states_shape(monkeypatch):
    monkeypatch.setattr(ha_core.requests, 'request', lambda *a, **k: FakeResp(200, {'a': 1}))
    with pytest.raises(HaError):
        HaApi('http://h:8123', TOKEN).states()


def test_api_integration_entities(monkeypatch):
    seen = {}

    def fake_request(method, url, headers=None, json=None, timeout=None):
        seen.update(url=url, body=json)
        return FakeResp(200, None, text='["light.a", "switch.b"]')

    monkeypatch.setattr(ha_core.requests, 'request', fake_request)
    assert HaApi('http://h:8123', TOKEN).integration_entities('cync_lights') == ['light.a', 'switch.b']
    assert seen['url'].endswith('/api/template')
    assert "integration_entities('cync_lights')" in seen['body']['template']


def test_api_integration_name_is_validated():
    with pytest.raises(HaError) as e:
        HaApi('http://h:8123', TOKEN).integration_entities("x') }}{{ ('")
    assert e.value.kind == 'config'


def test_api_integration_unreadable_reply(monkeypatch):
    monkeypatch.setattr(ha_core.requests, 'request', lambda *a, **k: FakeResp(200, None, text='not json'))
    with pytest.raises(HaError):
        HaApi('http://h:8123', TOKEN).integration_entities('cync_lights')


def test_api_call_service_posts_to_service_path(monkeypatch):
    seen = {}

    def fake_request(method, url, headers=None, json=None, timeout=None):
        seen.update(method=method, url=url, body=json)
        return FakeResp(200, [])

    monkeypatch.setattr(ha_core.requests, 'request', fake_request)
    HaApi('http://h:8123', TOKEN).call_service('light', 'turn_on', {'entity_id': 'light.a'})
    assert seen['method'] == 'POST'
    assert seen['url'] == 'http://h:8123/api/services/light/turn_on'
    assert seen['body'] == {'entity_id': 'light.a'}


# ---- hub: settings ---------------------------------------------------------------

def test_set_params_missing_token_sets_config_notice():
    hub = HaHub(FakeController())
    hub.set_params({'ha_url': 'http://192.168.0.216:8123', 'ha_token': '', 'integration': 'cync_lights'})
    assert 'config' in hub.controller.poly.Notices
    assert hub.api is None


def test_set_params_complete_clears_config_notice():
    hub = HaHub(FakeController())
    hub.set_params({'ha_url': 'http://192.168.0.216:8123', 'ha_token': TOKEN, 'integration': 'cync_lights'})
    assert 'config' not in hub.controller.poly.Notices
    assert hub.api is not None and hub.integration == 'cync_lights'
    assert hub.hide == ''


def test_set_params_reads_hide_and_a_change_triggers_rediscovery():
    hub = HaHub(FakeController())
    base = {'ha_url': 'http://192.168.0.216:8123', 'ha_token': TOKEN, 'integration': 'cync_lights'}
    hub.set_params(base)
    hub.discovered = True
    hub.set_params(dict(base, hide=' fan, test '))
    assert hub.hide == 'fan, test'
    assert hub.discovered is False
    hub.discovered = True
    hub.set_params(dict(base, hide='fan, test'))
    assert hub.discovered is True  # nothing changed


def test_set_params_warns_about_dot_local():
    hub = HaHub(FakeController())
    hub.set_params({'ha_url': 'http://homeassistant.local:8123/', 'ha_token': TOKEN})
    assert '.local' in hub.controller.poly.Notices['url']
    hub.set_params({'ha_url': 'http://192.168.0.216:8123', 'ha_token': TOKEN})
    assert 'url' not in hub.controller.poly.Notices


def test_notices_never_contain_token():
    hub = HaHub(FakeController())
    hub.set_params({'ha_url': 'http://homeassistant.local:8123', 'ha_token': TOKEN})
    assert all(TOKEN not in v for v in hub.controller.poly.Notices.values())


# ---- hub: discovery ----------------------------------------------------------------

def test_discover_without_filter_adds_every_light_and_switch():
    hub = make_hub(STATES)
    assert hub.discover() is True
    assert sorted(hub.nodes) == ['light.hue_lamp', 'light.kitchen', 'switch.plug']
    assert hub.discovered is True
    assert len(hub.controller.poly.added) == 3


def test_discover_with_integration_filter():
    hub = make_hub(STATES, integration='cync_lights', api_kwargs={'integration': ['light.kitchen', 'switch.plug']})
    hub.discover()
    assert sorted(hub.nodes) == ['light.kitchen', 'switch.plug']
    assert 'filter' not in hub.controller.poly.Notices


def test_discover_empty_integration_adds_nothing_and_says_so():
    hub = make_hub(STATES, integration='cync_lights', api_kwargs={'integration': []})
    hub.discover()
    assert hub.nodes == {}
    assert 'cync_lights' in hub.controller.poly.Notices['filter']


def test_discover_filter_failure_falls_back_to_everything_with_notice():
    err = HaError('http', 'Home Assistant answered HTTP 400 for /api/template.')
    hub = make_hub(STATES, integration='cync_lights', api_kwargs={'integration_error': err})
    hub.discover()
    assert len(hub.nodes) == 3
    assert 'Could not filter' in hub.controller.poly.Notices['filter']


def test_discover_with_several_integrations_uses_all_of_them():
    answers = {'cync_lights': ['light.kitchen'], 'tplink': ['switch.plug']}
    hub = make_hub(STATES, integration='cync_lights, tplink', api_kwargs={'integration': answers})
    hub.discover()
    assert sorted(hub.nodes) == ['light.kitchen', 'switch.plug']
    assert hub.api.integration_calls == ['cync_lights', 'tplink']
    assert 'filter' not in hub.controller.poly.Notices


def test_discover_one_empty_integration_still_uses_the_others_and_names_it():
    answers = {'cync_lights': ['light.kitchen']}
    hub = make_hub(STATES, integration='cync_lights, nothere', api_kwargs={'integration': answers})
    hub.discover()
    assert sorted(hub.nodes) == ['light.kitchen']
    note = hub.controller.poly.Notices['filter']
    assert 'nothere' in note and 'cync_lights' not in note


def test_discover_all_integrations_empty_adds_nothing_and_names_them():
    hub = make_hub(STATES, integration='aaa, bbb', api_kwargs={'integration': {}})
    hub.discover()
    assert hub.nodes == {}
    note = hub.controller.poly.Notices['filter']
    assert 'aaa' in note and 'bbb' in note


def test_discover_failure_on_a_later_integration_falls_back_to_everything():
    err = {'tplink': HaError('http', 'Home Assistant answered HTTP 400 for /api/template.')}
    answers = {'cync_lights': ['light.kitchen']}
    hub = make_hub(STATES, integration='cync_lights, tplink',
                   api_kwargs={'integration': answers, 'integration_error': err})
    hub.discover()
    assert len(hub.nodes) == 3
    assert 'Could not filter' in hub.controller.poly.Notices['filter']


def test_discover_hide_by_entity_id_and_by_name():
    hub = make_hub(STATES, hide='hue, PLUG')
    hub.discover()
    assert sorted(hub.nodes) == ['light.kitchen']
    hub2 = make_hub(STATES, hide='kitchen')  # matches the friendly name 'Kitchen' and the id
    hub2.discover()
    assert sorted(hub2.nodes) == ['light.hue_lamp', 'switch.plug']


def test_discover_hide_combines_with_integration_filter():
    hub = make_hub(STATES, integration='cync_lights', hide='kitchen',
                   api_kwargs={'integration': ['light.kitchen', 'switch.plug']})
    hub.discover()
    assert sorted(hub.nodes) == ['switch.plug']


def test_hide_does_not_remove_a_node_that_already_exists():
    hub = make_hub(STATES)
    hub.discover()
    assert 'light.kitchen' in hub.nodes
    hub.hide = 'kitchen'
    hub.discover()
    assert 'light.kitchen' in hub.nodes
    assert len(hub.controller.poly.added) == 3


def test_discover_twice_does_not_duplicate():
    hub = make_hub(STATES)
    hub.discover()
    first = dict(hub.nodes)
    hub.discover()
    assert hub.nodes == first
    assert len(hub.controller.poly.added) == 3


def test_discover_failure_sets_notice_and_keeps_undiscovered():
    hub = make_hub(STATES)
    hub.api.fail = HaError('auth', 'Home Assistant rejected the access token (HTTP 401).')
    assert hub.discover() is False
    assert hub.discovered is False
    assert 'rejected' in hub.controller.poly.Notices['ha']
    hub.api.fail = None
    assert hub.discover() is True
    assert 'ha' not in hub.controller.poly.Notices


def test_discover_flags_onoff_only_lights():
    states = [
        {'entity_id': 'light.bedroom', 'state': 'off',
         'attributes': {'friendly_name': 'Bedroom', 'supported_color_modes': ['onoff'], 'color_mode': None}},
        {'entity_id': 'light.dimmer', 'state': 'on',
         'attributes': {'friendly_name': 'Dimmer', 'supported_color_modes': ['brightness'], 'brightness': 10}},
        {'entity_id': 'switch.plug', 'state': 'on', 'attributes': {'friendly_name': 'Plug'}},
    ]
    hub = make_hub(states)
    hub.discover()
    assert dict(hub.make_node_calls) == {'light.bedroom': True, 'light.dimmer': False, 'switch.plug': False}


# ---- hub: node class choice -----------------------------------------------------------------

class Recorder:
    def __init__(self, label):
        self.label = label

    def __call__(self, *args, **kwargs):
        return (self.label, args, kwargs)


def _real_make_node(monkeypatch, domain, onoff_only):
    monkeypatch.setattr(ha_switch, 'HaSwitch', Recorder('switch'))
    monkeypatch.setattr(ha_light, 'HaLight', Recorder('light'))
    hub = HaHub(FakeController())
    return hub.make_node(domain, 'addr', 'Name', domain + '.x', onoff_only)


def test_make_node_dimmable_light_gets_light_class(monkeypatch):
    assert _real_make_node(monkeypatch, 'light', False)[0] == 'light'


def test_make_node_real_switch_gets_switch_class(monkeypatch):
    label, _args, kwargs = _real_make_node(monkeypatch, 'switch', False)
    assert label == 'switch'
    assert kwargs['service_domain'] == 'switch'


def test_make_node_onoff_light_gets_switch_class_with_light_service(monkeypatch):
    label, _args, kwargs = _real_make_node(monkeypatch, 'light', True)
    assert label == 'switch'
    assert kwargs['service_domain'] == 'light'


# ---- hub: refresh -------------------------------------------------------------------

def test_refresh_applies_states_to_known_nodes():
    hub = make_hub(STATES)
    hub.discover()
    for node in hub.nodes.values():
        node.applied.clear()
    hub.refresh()
    assert all(len(n.applied) == 1 for n in hub.nodes.values())


def test_refresh_before_discovery_runs_discovery():
    hub = make_hub(STATES)
    hub.refresh()
    assert hub.discovered is True and len(hub.nodes) == 3


def test_refresh_failure_sets_notice_then_recovers():
    hub = make_hub(STATES)
    hub.discover()
    hub.api.fail = HaError('network', 'Cannot reach Home Assistant at http://x (ConnectionError).')
    hub.refresh()
    hub.refresh()
    assert 'ha' in hub.controller.poly.Notices
    hub.api.fail = None
    hub.refresh()
    assert 'ha' not in hub.controller.poly.Notices


# ---- node commands ---------------------------------------------------------------------

class FakeHub:
    def __init__(self, ok=True):
        self.ok = ok
        self.calls = []
        self.later = []

    def call_service(self, domain, service, data):
        self.calls.append((domain, service, data))
        return self.ok

    def refresh_later(self, node, delay=2.0):
        self.later.append(node)

    def refresh_node(self, node):
        self.later.append(node)


def make_node(cls, entity_id, hub):
    node = cls.__new__(cls)
    node.hub = hub
    node.entity_id = entity_id
    node._reads = 0
    node._unavailable = False
    node.drivers_set = []
    node.setDriver = lambda *a, **k: node.drivers_set.append((a, k))
    return node


def test_light_on_with_level():
    hub = FakeHub()
    node = make_node(HaLight, 'light.kitchen', hub)
    HaLight.commands['DON'](node, {'cmd': 'DON', 'value': '50'})
    assert hub.calls == [('light', 'turn_on', {'entity_id': 'light.kitchen', 'brightness_pct': 50})]
    assert node.drivers_set[0][0] == ('ST', 50)


def test_light_on_without_level_does_not_guess_brightness():
    hub = FakeHub()
    node = make_node(HaLight, 'light.kitchen', hub)
    HaLight.commands['DON'](node, {'cmd': 'DON'})
    assert hub.calls == [('light', 'turn_on', {'entity_id': 'light.kitchen'})]
    assert node.drivers_set == []
    assert hub.later == [node]


def test_light_level_is_clamped():
    hub = FakeHub()
    node = make_node(HaLight, 'light.kitchen', hub)
    HaLight.commands['DON'](node, {'value': '250'})
    HaLight.commands['DON'](node, {'value': '0'})
    assert hub.calls[0][2]['brightness_pct'] == 100
    assert hub.calls[1][2]['brightness_pct'] == 1


def test_light_off_and_failure_leaves_driver_alone():
    hub = FakeHub()
    node = make_node(HaLight, 'light.kitchen', hub)
    HaLight.commands['DOF'](node, {'cmd': 'DOF'})
    assert hub.calls == [('light', 'turn_off', {'entity_id': 'light.kitchen'})]
    assert node.drivers_set[0][0] == ('ST', 0)
    bad = make_node(HaLight, 'light.kitchen', FakeHub(ok=False))
    HaLight.commands['DOF'](bad, {'cmd': 'DOF'})
    assert bad.drivers_set == []


def test_light_set_color_temp():
    hub = FakeHub()
    node = make_node(HaLight, 'light.kitchen', hub)
    HaLight.commands['SET_CT'](node, {'cmd': 'SET_CT', 'query': {'K': '2700'}})
    assert hub.calls == [('light', 'turn_on', {'entity_id': 'light.kitchen', 'color_temp_kelvin': 2700})]
    HaLight.commands['SET_CT'](node, {'cmd': 'SET_CT'})
    assert len(hub.calls) == 1


def test_light_apply_state_sets_drivers_and_skips_unavailable():
    node = make_node(HaLight, 'light.kitchen', FakeHub())
    node.apply_state({'state': 'on', 'attributes': {'brightness': 128, 'color_temp_kelvin': 3000}})
    names = [a[0][0] for a in node.drivers_set]
    assert names == ['ST', 'COLOR_TEMP']
    assert node.drivers_set[0][0][1] == 50
    assert node.drivers_set[0][1]['force'] is True  # first reads are forced
    node.drivers_set.clear()
    node.apply_state({'state': 'unavailable', 'attributes': {}})
    assert node.drivers_set == []


def test_switch_commands():
    hub = FakeHub()
    node = make_node(HaSwitch, 'switch.plug', hub)
    HaSwitch.commands['DON'](node, {'cmd': 'DON'})
    HaSwitch.commands['DOF'](node, {'cmd': 'DOF'})
    assert hub.calls == [('switch', 'turn_on', {'entity_id': 'switch.plug'}),
                         ('switch', 'turn_off', {'entity_id': 'switch.plug'})]
    assert [a[0][1] for a in node.drivers_set] == [100, 0]


def test_onoff_light_switch_node_commands_use_light_service():
    hub = FakeHub()
    node = make_node(HaSwitch, 'light.bedroom', hub)
    node.service_domain = 'light'
    HaSwitch.commands['DON'](node, {'cmd': 'DON'})
    HaSwitch.commands['DOF'](node, {'cmd': 'DOF'})
    assert hub.calls == [('light', 'turn_on', {'entity_id': 'light.bedroom'}),
                         ('light', 'turn_off', {'entity_id': 'light.bedroom'})]
    assert [a[0][1] for a in node.drivers_set] == [100, 0]


def test_switch_failure_leaves_driver_alone():
    node = make_node(HaSwitch, 'light.bedroom', FakeHub(ok=False))
    node.service_domain = 'light'
    HaSwitch.commands['DON'](node, {'cmd': 'DON'})
    assert node.drivers_set == []


def test_switch_apply_state():
    node = make_node(HaSwitch, 'switch.plug', FakeHub())
    node.apply_state({'state': 'on'})
    assert node.drivers_set[0][0] == ('ST', 100)


class StoredDriversPoly:
    """Fake poly whose database still holds the OLD dimmer unit (51) for the node."""

    def db_getNodeDrivers(self, address):
        return [{'driver': 'ST', 'value': 0, 'uom': 51}]


def test_switch_node_keeps_onoff_unit_when_database_holds_old_dimmer_unit():
    node = HaSwitch(StoredDriversPoly(), 'controller', 'l10b5da759d5', 'Bedroom',
                    hub=FakeHub(), entity_id='light.bedroom', service_domain='light')
    assert [d['uom'] for d in node.drivers if d['driver'] == 'ST'] == [78]
    # the class-level default must not have been changed by the instance
    assert HaSwitch.drivers[0]['uom'] == 78
    assert node.service_domain == 'light'


# ---- profile consistency -----------------------------------------------------------------

def _profile():
    with open(os.path.join(ROOT, 'profile.json')) as handle:
        return json.load(handle)


@pytest.mark.parametrize('cls', [HaLight, HaSwitch])
def test_node_class_matches_profile(cls):
    nodedef = [n for n in _profile()['nodedefs'] if n['id'] == cls.id][0]
    assert {p['id'] for p in nodedef['properties']} == {d['driver'] for d in cls.drivers}
    accepted = {c['id'] for c in nodedef['cmds']['accepts']}
    assert accepted == set(cls.commands)
    for d in cls.drivers:
        prop = [p for p in nodedef['properties'] if p['id'] == d['driver']][0]
        editor = [e for e in _profile()['editors'] if e['id'] == prop['editor']][0]
        assert int(editor['ranges'][0]['uom']) == d['uom']
