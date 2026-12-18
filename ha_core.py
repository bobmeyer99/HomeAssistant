"""Shared Home Assistant helpers: REST client, state parsing, discovery and polling.

The device node classes live in ha_light.py and ha_switch.py; plugin.py (the controller)
only delegates to the hub defined here.
"""
import hashlib
import json
import re
import threading
from urllib.parse import quote, urlparse

import requests
import udi_interface

LOGGER = udi_interface.LOGGER

DOMAINS = ('light', 'switch')
UNAVAILABLE = ('unavailable', 'unknown')
FORCE_FIRST_READS = 3
INTEGRATION_RE = re.compile(r'^[A-Za-z0-9 _-]+$')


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
    prefix = {'light': 'l', 'switch': 's'}.get(domain, 'x')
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
        self.api = None
        self.nodes = {}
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
        changed = (url, token, integration, hide) != (self.url, self.token, self.integration, self.hide)
        self.url, self.token, self.integration, self.hide = url, token, integration, hide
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
        node = self.make_node(domain, address, name, entity_id, is_onoff_light(state_obj))
        poly.addNode(node)
        self.nodes[entity_id] = node
        node.apply_state(state_obj)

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
            self._notice('filter', filter_note)
            if filter_note:
                LOGGER.warning(filter_note)
            hide_words = split_list(self.hide)
            added = 0
            seen = 0
            hidden = 0
            for state_obj in states:
                entity_id = state_obj.get('entity_id', '')
                if entity_id.split('.', 1)[0] not in DOMAINS:
                    continue
                if allowed is not None and entity_id not in allowed:
                    continue
                if is_hidden(state_obj, hide_words):
                    hidden += 1
                    continue
                seen += 1
                if entity_id in self.nodes:
                    continue
                try:
                    self._add(state_obj)
                    added += 1
                except Exception as exc:
                    LOGGER.error('Could not add %s: %s', entity_id, exc)
            self.discovered = True
            LOGGER.info('Home Assistant: %d light/switch entities matched, %d hidden by the Hide '
                        'setting, %d new nodes added.', seen, hidden, added)
            return True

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
