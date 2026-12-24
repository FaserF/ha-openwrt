/* Browser-side interactive Mock Hass runtime for /preview/ha-host.html */
(function (globalScope) {
  'use strict';

  function deepClone(v) {
    return JSON.parse(JSON.stringify(v == null ? null : v));
  }

  function normalizeIds(data) {
    if (!data) return [];
    if (typeof data.entity_id === 'string') return [data.entity_id];
    if (Array.isArray(data.entity_id)) return data.entity_id.filter(function (x) { return typeof x === 'string'; });
    return [];
  }

  function createBrowserMockHass(fixture, onLog) {
    var base = deepClone(fixture || {});
    var stateMap = {};
    var devices = [];
    var entities = [];
    var configEntries = [];
    var optionsFlow = null;
    var wsResponses = {};
    var translations = {};

    function loadBase() {
      var snap = deepClone(base);
      stateMap = snap.states || {};
      devices = snap.devices || [];
      entities = snap.entities || [];
      configEntries = (snap.config_entries && snap.config_entries.length)
        ? snap.config_entries
        : [{ entry_id: (snap.domain || 'demo') + '_demo_entry', domain: snap.domain || 'demo', title: snap.integration_name || snap.domain || 'Demo', state: 'loaded', supports_options: true }];
      optionsFlow = snap.options_flow || null;
      wsResponses = snap.ws_responses || {};
      translations = snap.translations || {};
    }

    loadBase();

    function emit(kind, target, summary) {
      if (typeof onLog === 'function') {
        onLog({ kind: kind, target: target, summary: summary, timestamp: new Date().toISOString() });
      }
    }

    var hass = {
      states: stateMap,
      user: { id: 'demo_user', name: 'Demo User', is_admin: true },
      locale: { language: 'en' },
      language: 'en',
      callWS: function (msg) {
        var t = String((msg && msg.type) || '');
        if (t === 'config/entity_registry/list') {
          emit('ws', t, 'Returned ' + entities.length + ' entities');
          return Promise.resolve(deepClone(entities));
        }
        if (t === 'config/device_registry/list') {
          emit('ws', t, 'Returned ' + devices.length + ' devices');
          return Promise.resolve(deepClone(devices));
        }
        if (t === 'frontend/get_translations') {
          emit('ws', t, 'Loaded translations');
          return Promise.resolve({ resources: deepClone(translations) });
        }
        if (Object.prototype.hasOwnProperty.call(wsResponses, t)) {
          emit('ws', t, 'Served mock WS payload');
          return Promise.resolve(deepClone(wsResponses[t]));
        }
        emit('ws', t, 'Mock WS empty reply');
        return Promise.resolve({});
      },
      callApi: function (method, apiPath, data) {
        var verb = String(method || 'GET').toUpperCase();
        var clean = String(apiPath || '').replace(/^\/+/, '');
        if (verb === 'GET' && clean.indexOf('config/config_entries/entry') === 0) {
          emit('api', verb + ' ' + clean, 'Returned ' + configEntries.length + ' entries');
          return Promise.resolve(deepClone(configEntries));
        }
        if (verb === 'POST' && clean === 'config/config_entries/options/flow') {
          emit('api', verb + ' ' + clean, 'Opened options flow');
          return Promise.resolve(deepClone(optionsFlow || { flow_id: 'demo_flow', type: 'form', step_id: 'init', data_schema: [] }));
        }
        if (verb === 'POST' && clean.indexOf('config/config_entries/options/flow/') === 0) {
          if (optionsFlow && Array.isArray(optionsFlow.data_schema) && data) {
            optionsFlow.data_schema.forEach(function (f) {
              if (data[f.name] !== undefined) {
                f.description = Object.assign({}, f.description || {}, { suggested_value: data[f.name] });
              }
            });
          }
          emit('api', verb + ' ' + clean, 'Saved options');
          return Promise.resolve({ flow_id: 'demo_flow', type: 'create_entry', title: base.integration_name || 'Demo', result: deepClone(data || {}) });
        }
        if (verb === 'POST' && /config\/config_entries\/entry\/[^/]+\/reload$/.test(clean)) {
          emit('api', verb + ' ' + clean, 'Reloaded entry');
          return Promise.resolve({ require_restart: false });
        }
        emit('api', verb + ' ' + clean, 'OK');
        return Promise.resolve({ ok: true });
      },
      callService: function (domain, service, data) {
        var ids = normalizeIds(data);
        var nowIso = new Date().toISOString();
        ids.forEach(function (eid) {
          var cur = stateMap[eid];
          if (!cur) return;
          var next = Object.assign({}, cur, { attributes: Object.assign({}, cur.attributes || {}), last_updated: nowIso });
          if (service === 'turn_on') { next.state = 'on'; next.last_changed = nowIso; }
          else if (service === 'turn_off') { next.state = 'off'; next.last_changed = nowIso; }
          else if (service === 'toggle') { next.state = cur.state === 'on' ? 'off' : 'on'; next.last_changed = nowIso; }
          else if (service === 'press') { next.state = nowIso; next.last_changed = nowIso; }
          else if (service === 'select_option' && data && data.option !== undefined) { next.state = String(data.option); next.last_changed = nowIso; }
          else if (service === 'set_value' && data && data.value !== undefined) { next.state = String(data.value); next.last_changed = nowIso; }
          stateMap[eid] = next;
        });
        hass.states = Object.assign({}, stateMap);
        emit('service', domain + '.' + service, ids.join(', ') || 'called');
        return Promise.resolve({ ok: true, entity_ids: ids });
      },
    };

    function reset() {
      loadBase();
      hass.states = Object.assign({}, stateMap);
      emit('reset', base.domain || 'demo', 'Reset demo states');
    }

    function applyScenario(id) {
      var patch = base.scenarios && base.scenarios[id];
      if (!patch) return false;
      loadBase();
      var nowIso = new Date().toISOString();
      if (patch.states) {
        Object.keys(patch.states).forEach(function (eid) {
          var existing = stateMap[eid] || { entity_id: eid, state: 'unknown', attributes: {} };
          var ov = patch.states[eid];
          stateMap[eid] = Object.assign({}, existing, ov, {
            entity_id: eid,
            attributes: Object.assign({}, existing.attributes || {}, ov.attributes || {}),
            last_changed: nowIso,
            last_updated: nowIso,
          });
        });
      }
      if (patch.ws_responses) {
        wsResponses = Object.assign({}, wsResponses, deepClone(patch.ws_responses));
      }
      hass.states = Object.assign({}, stateMap);
      emit('scenario', id, patch.label || id);
      return true;
    }

    return { hass: hass, reset: reset, applyScenario: applyScenario };
  }

  globalScope.FaserfHaMockRuntime = { createBrowserMockHass: createBrowserMockHass };
})(window);
