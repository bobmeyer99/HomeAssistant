"""Shared Home Assistant helpers: REST client, state parsing, discovery and polling.

The device node classes live in ha_light.py, ha_switch.py, ha_opening.py, ha_motion.py,
ha_lock.py, ha_climate.py and ha_sensor.py; plugin.py (the controller) only delegates to
the hub defined here.
"""
import hashlib
import json
import math
import re
import threading
import time
from urllib.parse import quote, urlparse

import requests
import udi_interface

LOGGER = udi_interface.LOGGER

# Domains the Integration setting filters (the original 0.1/0.2 behavior, kept as it was).
DOMAINS = ('light', 'switch')
# Every domain the plugin can turn into nodes. The 'domains' setting picks from these.
ALL_DOMAINS = ('light', 'switch', 'lock', 'climate', 'binary_sensor', 'sensor')
# What the plugin brings in when the 'domains' setting is empty: only lights and switches.
# Every other kind is opt-in, so installing or upgrading never adds nodes the user did not ask for.
DEFAULT_DOMAINS = DOMAINS
UNAVAILABLE = ('unavailable', 'unknown')
FORCE_FIRST_READS = 3
INTEGRATION_RE = re.compile(r'^[A-Za-z0-9 _-]+$')

# binary_sensor device classes the plugin understands, and which node each one gets.
OPENING_CLASSES = ('door', 'window', 'opening', 'garage_door')
MOTION_CLASSES = ('motion', 'occupancy', 'presence')
BINARY_CLASSES = OPENING_CLASSES + MOTION_CLASSES
DEFAULT_BINARY_CLASSES = ('door', 'window', 'opening', 'motion')

# Numeric sensors: device class -> {Home Assistant unit: eisy unit id}.
SENSOR_UOMS = {
    'temperature': {'\u00b0F': 17, '\u00b0C': 4},
    'humidity': {'%': 22},
    'battery': {'%': 51},
    'power': {'W': 73, 'kW': 30},
    'energy': {'kWh': 33, 'Wh': 119},
    'voltage': {'V': 72},
    'current': {'A': 1},
    'pressure': {'psi': 138, 'hPa': 118, 'mbar': 117, 'kPa': 31, 'inHg': 23, 'mmHg': 127},
}
DEFAULT_SENSOR_CLASSES = ('temperature', 'humidity')

# Thermostat value maps (eisy index <-> Home Assistant text).
HVAC_MODE_INDEX = {'off': 0, 'heat': 1, 'cool': 2, 'heat_cool': 3, 'auto': 3, 'fan_only': 6, 'dry': 8}
HVAC_MODE_CHOICES = {0: ('off',), 1: ('heat',), 2: ('cool',), 3: ('heat_cool', 'auto'),
                     6: ('fan_only',), 8: ('dry',)}
HVAC_ACTION_INDEX = {'off': 0, 'idle': 0, 'drying': 0, 'heating': 1, 'preheating': 1,
                     'defrosting': 1, 'cooling': 2, 'fan': 3}
FAN_INDEX = {'auto': 0, 'on': 1, 'off': 2, 'low': 3, 'medium': 4, 'high': 5}
FAN_OTHER = 6
LOCK_LEVELS = {'locked': 100, 'unlocked': 0, 'open': 0, 'jammed': 102}


def split_list(raw):
    """Split a comma-separated setting into trimmed, non-empty items, without repeats."""
    items = []
    for part in str(raw or '').split(','):
        part = part.strip()
        if part and part.lower() not in [i.lower() for i in items]:
            items.append(part)
    return items


def is_hidden(state_obj, words):
    """True if any hide-word appears (ignoring case) in the entity id or friendly name."""
    if not words:
        return False
    entity_id = (state_obj or {}).get('entity_id', '')
    name = ((state_obj or {}).get('attributes') or {}).get('friendly_name') or ''
    haystack = (entity_id + ' ' + str(name)).lower()
    return any(w.lower() in haystack for w in words)


class HaError(Exception):
    """A Home Assistant call failed. kind is one of: config, auth, network, http."""

    def __init__(self, kind, message):
        super().__init__(message)
        self.kind = kind
        self.message = message


def normalize_url(raw):
    url = (raw or '').strip().rstrip('/')
    if not url:
        return ''
    if '://' not in url:
        url = 'http://' + url
    return url


def url_host(url):
    try:
        return (urlparse(url).hostname or '').lower()
    except ValueError:
        return ''


def parse_number(command):
    """First usable number in a command's value or named parameters, else None."""
    if not isinstance(command, dict):
        return None
    candidates = [command.get('value')]
    query = command.get('query')
    if isinstance(query, dict):
        candidates.extend(query.values())
    for cand in candidates:
        if cand is None or cand == '':
            continue
        try:
            return float(cand)
        except (TypeError, ValueError):
            continue
    return None


def entity_address(entity_id):
    """Stable node address (13 characters) derived from the Home Assistant entity id."""
    domain = entity_id.split('.', 1)[0]
    prefix = {'light': 'l', 'switch': 's', 'lock': 'k', 'climate': 'c',
              'binary_sensor': 'b', 'sensor': 'n'}.get(domain, 'x')
    return prefix + hashlib.sha1(entity_id.encode('utf-8')).hexdigest()[:12]


def _is_number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def light_values(state_obj):
    """Read a Home Assistant light state into available/on/level(0-100)/kelvin."""
    state_obj = state_obj or {}
    state = state_obj.get('state')
    attrs = state_obj.get('attributes') or {}
    if state is None or state in UNAVAILABLE:
        return {'available': False, 'on': False, 'level': None, 'kelvin': None}
    on = state == 'on'
    level = 0
    if on:
        bri = attrs.get('brightness')
        if _is_number(bri):
            level = max(1, min(100, int(round(bri * 100.0 / 255.0))))
        else:
            level = 100
    kelvin = None
    if on:
        k = attrs.get('color_temp_kelvin')
        mired = attrs.get('color_temp')
        if _is_number(k) and k > 0:
            kelvin = int(round(k))
        elif _is_number(mired) and mired > 0:
            kelvin = int(round(1000000.0 / mired))
    return {'available': True, 'on': on, 'level': level, 'kelvin': kelvin}


def switch_values(state_obj):
    """Read a Home Assistant switch state into available/on/level(0 or 100)."""
    state = (state_obj or {}).get('state')
    if state is None or state in UNAVAILABLE:
        return {'available': False, 'on': False, 'level': None}
    on = state == 'on'
    return {'available': True, 'on': on, 'level': 100 if on else 0}


def is_onoff_light(state_obj):
    """True for a 'light' entity whose only supported mode is plain on/off.

    Home Assistant files some simple on/off devices (for example Cync switches) under
    the light domain. They report supported_color_modes == ['onoff'], with no
    brightness or color. Those get a plain on/off node, not a dimmer node.
    """
    entity_id = (state_obj or {}).get('entity_id', '')
    if entity_id.split('.', 1)[0] != 'light':
        return False
    modes = ((state_obj or {}).get('attributes') or {}).get('supported_color_modes')
    return isinstance(modes, (list, tuple)) and len(modes) > 0 and all(m == 'onoff' for m in modes)


def binary_values(state_obj):
    """Read a Home Assistant binary_sensor into available/on."""
    state = (state_obj or {}).get('state')
    if state is None or state in UNAVAILABLE:
        return {'available': False, 'on': False}
    return {'available': True, 'on': state == 'on'}


def lock_values(state_obj):
    """Read a Home Assistant lock. level: 100 locked, 0 unlocked, 102 jammed, None while moving."""
    state = (state_obj or {}).get('state')
    if state is None or state in UNAVAILABLE:
        return {'available': False, 'level': None, 'state': state}
    return {'available': True, 'level': LOCK_LEVELS.get(state), 'state': state}


def sensor_uom(state_obj):
    """eisy unit id for a numeric sensor from its device class and unit, else None."""
    attrs = (state_obj or {}).get('attributes') or {}
    device_class = str(attrs.get('device_class') or '').lower()
    return SENSOR_UOMS.get(device_class, {}).get(attrs.get('unit_of_measurement'))


def sensor_values(state_obj):
    """Read a Home Assistant sensor state as a number."""
    state = (state_obj or {}).get('state')
    if state is None or state in UNAVAILABLE:
        return {'available': False, 'value': None}
    try:
        value = float(state)
    except (TypeError, ValueError):
        return {'available': False, 'value': None}
    if math.isnan(value) or math.isinf(value):
        return {'available': False, 'value': None}
    return {'available': True, 'value': round(value, 2)}


def climate_values(state_obj):
    """Read a Home Assistant climate entity into eisy thermostat values.

    temp/sph/spc are in the unit named by uom (17 = F, 4 = C). mode/action/fan are eisy
    list indexes (None when Home Assistant reports something the plugin has no index for).
    """
    state_obj = state_obj or {}
    state = state_obj.get('state')
    attrs = state_obj.get('attributes') or {}
    out = {'available': False, 'uom': 17, 'temp': None, 'sph': None, 'spc': None,
           'mode': None, 'action': None, 'humidity': None, 'fan': None}
    if state is None or state in UNAVAILABLE:
        return out
    out['available'] = True
    out['uom'] = 4 if attrs.get('temperature_unit') == '\u00b0C' else 17
    current = attrs.get('current_temperature')
    if _is_number(current):
        out['temp'] = round(current, 1)
    low, high, single = attrs.get('target_temp_low'), attrs.get('target_temp_high'), attrs.get('temperature')
    if _is_number(low):
        out['sph'] = round(low, 1)
    elif _is_number(single) and state in ('heat', 'auto'):
        out['sph'] = round(single, 1)
    if _is_number(high):
        out['spc'] = round(high, 1)
    elif _is_number(single) and state in ('cool', 'auto'):
        out['spc'] = round(single, 1)
    out['mode'] = HVAC_MODE_INDEX.get(state)
    action = attrs.get('hvac_action')
    if action is not None:
        out['action'] = HVAC_ACTION_INDEX.get(str(action).lower())
    humidity = attrs.get('current_humidity')
    if _is_number(humidity):
        out['humidity'] = int(round(humidity))
    fan = attrs.get('fan_mode')
    if fan is not None:
        out['fan'] = FAN_INDEX.get(str(fan).lower(), FAN_OTHER)
    return out


def hvac_mode_for_index(index, modes):
    """Home Assistant hvac_mode text for an eisy mode index, if the thermostat offers one."""
    available = [str(m).lower() for m in (modes or [])]
    for candidate in HVAC_MODE_CHOICES.get(index, ()):
        if candidate in available:
            return candidate
    return None


def fan_mode_for_index(index, modes):
    """Home Assistant fan_mode text for an eisy fan index, if the thermostat offers one."""
    for name, number in FAN_INDEX.items():
        if number == index:
            for mode in (modes or []):
                if str(mode).lower() == name:
                    return mode
    return None


def setpoint_data(entity_id, state_obj, which, value):
    """Build the climate.set_temperature data for a heat or cool setpoint, or None.

    Thermostats in heat/cool (range) mode take both a low and a high target, so the other
    one is sent back unchanged. Single-target thermostats take one temperature, and a cool
    setpoint is refused while they are in heat mode (and the other way round).
    """
    if not state_obj:
        LOGGER.error('Cannot set a setpoint for %s: its state has not been read yet.', entity_id)
        return None
    attrs = state_obj.get('attributes') or {}
    mode = state_obj.get('state')
    lowest, highest = attrs.get('min_temp'), attrs.get('max_temp')
    if _is_number(lowest):
        value = max(value, lowest)
    if _is_number(highest):
        value = min(value, highest)
    if float(value).is_integer():
        value = int(value)
    low, high = attrs.get('target_temp_low'), attrs.get('target_temp_high')
    if low is not None or high is not None:
        if not _is_number(low):
            low = lowest if _is_number(lowest) else value
        if not _is_number(high):
            high = highest if _is_number(highest) else value
        return {'entity_id': entity_id,
                'target_temp_low': value if which == 'heat' else low,
                'target_temp_high': value if which == 'cool' else high}
    if (which == 'cool' and mode == 'heat') or (which == 'heat' and mode == 'cool'):
        LOGGER.warning('%s is in %s mode; the %s setpoint is not used there, so it was not changed.',
                       entity_id, mode, which)
        return None
    return {'entity_id': entity_id, 'temperature': value}


def entity_kind(state_obj, binary_classes=DEFAULT_BINARY_CLASSES, sensor_classes=DEFAULT_SENSOR_CLASSES):
    """Which node an entity becomes: light, switch, lock, climate, opening, motion, sensor, or None."""
    entity_id = (state_obj or {}).get('entity_id', '')
    domain = entity_id.split('.', 1)[0]
    attrs = (state_obj or {}).get('attributes') or {}
    device_class = str(attrs.get('device_class') or '').lower()
    if domain in ('light', 'switch', 'lock', 'climate'):
        return domain
    if domain == 'binary_sensor':
        if device_class not in binary_classes:
            return None
        if device_class in OPENING_CLASSES:
            return 'opening'
        if device_class in MOTION_CLASSES:
            return 'motion'
        return None
    if domain == 'sensor':
        if device_class not in sensor_classes or sensor_uom(state_obj) is None:
            return None
        if not sensor_values(state_obj)['available']:
            return None
        return 'sensor'
    return None


class HaApi:
    """Minimal Home Assistant REST client. The token is only ever sent as a header, never logged."""

    def __init__(self, base_url, token, timeout=10):
        self.base_url = normalize_url(base_url)
        self.token = (token or '').strip()
        self.timeout = timeout

    def _request(self, method, path, payload=None):
        if not self.base_url or not self.token:
            raise HaError('config', 'Home Assistant address or token is missing.')
        headers = {'Authorization': 'Bearer ' + self.token, 'Content-Type': 'application/json'}
        try:
            resp = requests.request(method, self.base_url + path, headers=headers,
                                    json=payload, timeout=self.timeout)
        except requests.exceptions.RequestException as exc:
            raise HaError('network', 'Cannot reach Home Assistant at %s (%s).'
                          % (self.base_url, exc.__class__.__name__))
        if resp.status_code in (401, 403):
            raise HaError('auth', 'Home Assistant rejected the access token (HTTP %s). Create a new '
                                  'long-lived access token and enter it in the plugin settings.'
                          % resp.status_code)
        if resp.status_code >= 400:
            raise HaError('http', 'Home Assistant answered HTTP %s for %s.' % (resp.status_code, path))
        return resp

    def states(self):
        resp = self._request('GET', '/api/states')
        try:
            data = resp.json()
        except ValueError:
            raise HaError('http', 'Home Assistant sent an unreadable reply to /api/states.')
        if not isinstance(data, list):
            raise HaError('http', 'Home Assistant sent an unexpected reply to /api/states.')
        return data

    def state(self, entity_id):
        resp = self._request('GET', '/api/states/' + quote(entity_id, safe='.'))
        try:
            data = resp.json()
        except ValueError:
            raise HaError('http', 'Home Assistant sent an unreadable state for %s.' % entity_id)
        if not isinstance(data, dict):
            raise HaError('http', 'Home Assistant sent an unexpected state for %s.' % entity_id)
        return data

    def call_service(self, domain, service, data):
        self._request('POST', '/api/services/%s/%s' % (domain, service), data)
        return True

    def integration_entities(self, integration):
        """Entity ids Home Assistant ties to an integration (or one config entry title)."""
        if not INTEGRATION_RE.match(integration or ''):
            raise HaError('config', "The Integration setting may only contain letters, digits, "
                                    "spaces, '_' and '-'.")
        template = "{{ integration_entities('%s') | tojson }}" % integration
        resp = self._request('POST', '/api/template', {'template': template})
        try:
            data = json.loads(resp.text)
        except ValueError:
            raise HaError('http', 'Home Assistant sent an unreadable reply to the integration filter.')
        if not isinstance(data, list):
            raise HaError('http', 'Home Assistant sent an unexpected reply to the integration filter.')
        return [e for e in data if isinstance(e, str)]


class HaHub:
    """Holds the connection settings, the discovered nodes and the polling logic."""

    def __init__(self, controller):
        self.controller = controller
        self.lock = threading.RLock()
        self.url = ''
        self.token = ''
        self.integration = ''
        self.hide = ''
        self.domains = ''
        self.binary_classes = ''
        self.sensor_classes = ''
        self.api = None
        self.nodes = {}
        self.pending = {}
        self.removed = set()
        self.remove_delay = 0.1
        self.started = False
        self.discovered = False
        self._last_error = None

    def _notice(self, key, text):
        try:
            notices = self.controller.poly.Notices
            if text:
                notices[key] = text
            else:
                notices.delete(key)
        except Exception as exc:
            LOGGER.debug('Notice %s not updated: %s', key, exc)

    def set_params(self, params):
        params = params or {}
        url = normalize_url(params.get('ha_url'))
        token = (params.get('ha_token') or '').strip()
        integration = (params.get('integration') or '').strip()
        hide = (params.get('hide') or '').strip()
        domains = (params.get('domains') or '').strip()
        binary_classes = (params.get('binary_classes') or '').strip()
        sensor_classes = (params.get('sensor_classes') or '').strip()
        new = (url, token, integration, hide, domains, binary_classes, sensor_classes)
        old = (self.url, self.token, self.integration, self.hide, self.domains,
               self.binary_classes, self.sensor_classes)
        changed = new != old
        (self.url, self.token, self.integration, self.hide, self.domains,
         self.binary_classes, self.sensor_classes) = new
        self._check_settings()
        self.api = HaApi(url, token) if (url and token) else None
        if changed:
            self.discovered = False
            self._last_error = None
        if not url or not token:
            self._notice('config', 'Enter the Home Assistant address (ha_url) and a long-lived access '
                                   'token (ha_token) in the plugin settings.')
        else:
            self._notice('config', '')
        if url_host(url).endswith('.local'):
            self._notice('url', 'The eisy cannot look up .local names. Use the IP address of Home '
                                'Assistant in ha_url, for example http://192.168.0.216:8123.')
        else:
            self._notice('url', '')
        if changed and self.started and self.api is not None:
            threading.Thread(target=self.discover, daemon=True).start()

    def start(self):
        self.started = True
        if self.api is not None:
            self.discover()

    def stop(self):
        self.started = False

    def _ha_failed(self, exc):
        if exc.message != self._last_error:
            LOGGER.error('Home Assistant: %s', exc.message)
            self._last_error = exc.message
        self._notice('ha', exc.message)

    def _ha_ok(self):
        if self._last_error is not None:
            LOGGER.info('Home Assistant is reachable again.')
            self._last_error = None
        self._notice('ha', '')

    @staticmethod
    def _words(raw, default):
        items = [i.lower() for i in split_list(raw)]
        return tuple(items) if items else tuple(default)

    def enabled_domains(self):
        return tuple(d for d in self._words(self.domains, DEFAULT_DOMAINS) if d in ALL_DOMAINS)

    def binary_class_set(self):
        return self._words(self.binary_classes, DEFAULT_BINARY_CLASSES)

    def sensor_class_set(self):
        return self._words(self.sensor_classes, DEFAULT_SENSOR_CLASSES)

    def _check_settings(self):
        """Tell the user about words in domains / binary_classes / sensor_classes that do nothing."""
        problems = []
        bad = [w for w in split_list(self.domains) if w.lower() not in ALL_DOMAINS]
        if bad:
            problems.append("Unknown domains: %s. Use any of: %s." % (', '.join(bad), ', '.join(ALL_DOMAINS)))
        bad = [w for w in split_list(self.binary_classes) if w.lower() not in BINARY_CLASSES]
        if bad:
            problems.append("Unsupported binary sensor classes: %s. Supported: %s."
                            % (', '.join(bad), ', '.join(BINARY_CLASSES)))
        bad = [w for w in split_list(self.sensor_classes) if w.lower() not in SENSOR_UOMS]
        if bad:
            problems.append("Unsupported sensor classes: %s. Supported: %s."
                            % (', '.join(bad), ', '.join(SENSOR_UOMS)))
        self._notice('settings', ' '.join(problems))

    def make_special_node(self, kind, address, name, entity_id, state_obj=None):
        """Nodes for the 0.3 device kinds (everything except light and switch)."""
        poly = self.controller.poly
        primary = self.controller.address
        if kind == 'lock':
            from ha_lock import HaLock
            return HaLock(poly, primary, address, name, self, entity_id)
        if kind == 'climate':
            from ha_climate import HaClimate
            return HaClimate(poly, primary, address, name, self, entity_id)
        if kind == 'opening':
            from ha_opening import HaOpening
            return HaOpening(poly, primary, address, name, self, entity_id)
        if kind == 'motion':
            from ha_motion import HaMotion
            return HaMotion(poly, primary, address, name, self, entity_id)
        if kind == 'sensor':
            from ha_sensor import HaSensor
            return HaSensor(poly, primary, address, name, self, entity_id, uom=sensor_uom(state_obj))
        raise ValueError('Unknown node kind %r' % (kind,))

    def make_node(self, domain, address, name, entity_id, onoff_only=False):
        primary = self.controller.address
        if domain == 'switch' or onoff_only:
            from ha_switch import HaSwitch
            # An on/off 'light' entity must still be commanded through its own domain.
            return HaSwitch(self.controller.poly, primary, address, name, self, entity_id,
                            service_domain=domain)
        from ha_light import HaLight
        return HaLight(self.controller.poly, primary, address, name, self, entity_id)

    def _add(self, state_obj):
        entity_id = state_obj.get('entity_id', '')
        domain = entity_id.split('.', 1)[0]
        attrs = state_obj.get('attributes') or {}
        poly = self.controller.poly
        name = poly.getValidName(str(attrs.get('friendly_name') or entity_id))
        address = poly.getValidAddress(entity_address(entity_id))
        kind = entity_kind(state_obj, self.binary_class_set(), self.sensor_class_set())
        if kind in ('light', 'switch'):
            node = self.make_node(domain, address, name, entity_id, is_onoff_light(state_obj))
        else:
            node = self.make_special_node(kind, address, name, entity_id, state_obj)
        poly.addNode(node)
        self.removed.discard(address)
        self.nodes[entity_id] = node
        node.apply_state(state_obj)

    def _matching(self, api, states):
        """Which entities the settings currently ask for.

        Returns (matched state objects, number hidden, filter problem text or '').
        """
        allowed = None
        filter_note = ''
        names = split_list(self.integration)
        if names:
            try:
                allowed = set()
                empty = []
                for name in names:
                    found = api.integration_entities(name)
                    if not found:
                        empty.append(name)
                    allowed.update(found)
                if not allowed:
                    filter_note = ("Home Assistant lists no entities for the integration '%s'. Clear "
                                   "the Integration setting to list every light and switch."
                                   % "', '".join(names))
                elif empty:
                    filter_note = ("Home Assistant lists no entities for the integration '%s'. The "
                                   "other integrations in the setting were used." % "', '".join(empty))
            except HaError as exc:
                allowed = None
                filter_note = ("Could not filter by the integration '%s' (%s) Showing every light "
                               "and switch." % ("', '".join(names), exc.message))
        hide_words = split_list(self.hide)
        enabled = self.enabled_domains()
        binary_classes = self.binary_class_set()
        sensor_classes = self.sensor_class_set()
        matched = []
        hidden = 0
        for state_obj in states:
            entity_id = state_obj.get('entity_id', '')
            domain = entity_id.split('.', 1)[0]
            if domain not in enabled:
                continue
            if entity_kind(state_obj, binary_classes, sensor_classes) is None:
                continue
            # The Integration setting only narrows lights and switches, as in 0.2.
            if domain in DOMAINS and allowed is not None and entity_id not in allowed:
                continue
            if is_hidden(state_obj, hide_words):
                hidden += 1
                continue
            matched.append(state_obj)
        return matched, hidden, filter_note

    def discover(self):
        with self.lock:
            api = self.api
            if api is None:
                return False
            try:
                states = api.states()
            except HaError as exc:
                self._ha_failed(exc)
                return False
            self._ha_ok()
            matched, hidden, filter_note = self._matching(api, states)
            self._notice('filter', filter_note)
            if filter_note:
                LOGGER.warning(filter_note)
            added = 0
            for state_obj in matched:
                entity_id = state_obj.get('entity_id', '')
                if entity_id in self.nodes:
                    continue
                try:
                    self._add(state_obj)
                    added += 1
                except Exception as exc:
                    LOGGER.error('Could not add %s: %s', entity_id, exc)
            self.discovered = True
            LOGGER.info('Home Assistant: %d entities matched, %d hidden by the Hide setting, '
                        '%d new nodes added.', len(matched), hidden, added)
            return True

    def _find_extras(self):
        """Nodes this plugin has in eisy that the settings no longer ask for.

        Returns (extras as {address: name}, kept names, reason why it cannot tell or '').
        """
        api = self.api
        if api is None:
            return {}, [], 'Home Assistant is not configured.'
        try:
            states = api.states()
            matched, _, filter_note = self._matching(api, states)
        except HaError as exc:
            return {}, [], exc.message
        if filter_note:
            return {}, [], filter_note
        if not matched:
            return {}, [], 'No Home Assistant devices match the settings right now.'
        keep = {entity_address(s.get('entity_id', '')) for s in matched}
        # A device that is only unavailable for the moment is not an extra one.
        enabled = self.enabled_domains()
        hide_words = split_list(self.hide)
        for s in states:
            entity_id = s.get('entity_id', '')
            if (s.get('state') in UNAVAILABLE and entity_id.split('.', 1)[0] in enabled
                    and not is_hidden(s, hide_words) and entity_id in self.nodes
                    and entity_id.split('.', 1)[0] not in DOMAINS):
                keep.add(entity_address(entity_id))
        extras = {}
        kept = []
        for node in self.controller.poly.getNodesFromDb() or []:
            address = node.get('address')
            if not address or address == self.controller.address or address in self.removed:
                continue
            if address in keep:
                kept.append(node.get('name') or address)
            else:
                extras[address] = node.get('name') or address
        return extras, kept, ''

    def log_extras(self):
        with self.lock:
            extras, kept, problem = self._find_extras()
        if problem:
            LOGGER.info('Extra node check skipped: %s', problem)
            return
        LOGGER.info('Extra node check: %d to keep, %d extra.', len(kept), len(extras))
        for name in sorted(kept):
            LOGGER.info('  keep: %s', name)
        for address, name in sorted(extras.items(), key=lambda i: i[1].lower()):
            LOGGER.info('  extra: %s (%s)', name, address)

    def show_extra(self):
        """List the extra nodes. Changes nothing."""
        with self.lock:
            extras, kept, problem = self._find_extras()
            self.pending = extras
        if problem:
            self._notice('cleanup', 'Cleanup: nothing was checked. %s' % problem)
            return {}
        if not extras:
            self._notice('cleanup', 'Cleanup: there are no extra nodes.')
            return {}
        names = sorted(extras.values(), key=str.lower)
        shown = ', '.join(names[:40])
        if len(names) > 40:
            shown += ' and %d more (all are in the plugin log)' % (len(names) - 40)
        self._notice('cleanup', 'Cleanup: %d extra nodes would be removed and %d kept (%s). Extra: %s. '
                                'Press Remove Extra Nodes on the controller to remove them.'
                     % (len(extras), len(kept), ', '.join(sorted(kept)), shown))
        LOGGER.info('Cleanup preview: %d extra, %d kept.', len(extras), len(kept))
        for address, name in extras.items():
            LOGGER.info('  extra: %s (%s)', name, address)
        return extras

    def remove_extra(self):
        """Remove the nodes the last Show Extra Nodes listed. Returns how many."""
        with self.lock:
            if not self.pending:
                self._notice('cleanup', 'Cleanup: press Show Extra Nodes first and check the list.')
                return 0
            extras, _, problem = self._find_extras()
            if problem:
                self._notice('cleanup', 'Cleanup: nothing was removed. %s' % problem)
                return 0
            count = 0
            for address in list(self.pending):
                if address not in extras:
                    continue
                self.controller.poly.delNode(address)
                self.removed.add(address)
                for entity_id, node in list(self.nodes.items()):
                    if entity_address(entity_id) == address:
                        del self.nodes[entity_id]
                count += 1
                time.sleep(self.remove_delay)
            self.pending = {}
        LOGGER.info('Cleanup removed %d nodes.', count)
        self._notice('cleanup', 'Cleanup: removed %d extra nodes.' % count)
        return count

    def refresh(self):
        if not self.lock.acquire(False):
            return
        try:
            api = self.api
            if api is None:
                return
            if not self.discovered:
                self.discover()
                return
            try:
                states = api.states()
            except HaError as exc:
                self._ha_failed(exc)
                return
            self._ha_ok()
            by_id = {s.get('entity_id'): s for s in states}
            for entity_id, node in list(self.nodes.items()):
                state_obj = by_id.get(entity_id)
                if state_obj is not None:
                    node.apply_state(state_obj)
        finally:
            self.lock.release()

    def refresh_node(self, node):
        api = self.api
        if api is None:
            return
        try:
            node.apply_state(api.state(node.entity_id))
        except HaError as exc:
            LOGGER.error('Could not read %s: %s', node.entity_id, exc.message)

    def refresh_later(self, node, delay=2.0):
        timer = threading.Timer(delay, self.refresh_node, args=(node,))
        timer.daemon = True
        timer.start()

    def call_service(self, domain, service, data):
        api = self.api
        if api is None:
            LOGGER.error('Home Assistant is not configured; cannot call %s.%s', domain, service)
            return False
        try:
            api.call_service(domain, service, data)
        except HaError as exc:
            LOGGER.error('Home Assistant %s.%s failed: %s', domain, service, exc.message)
            return False
        return True


def get_hub(controller):
    hub = getattr(controller, '_ha_hub', None)
    if hub is None:
        hub = HaHub(controller)
        controller._ha_hub = hub
    return hub
