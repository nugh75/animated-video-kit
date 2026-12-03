/* Wrapper SCORM 1.2 per Moodle con fallback localStorage in anteprima locale */
(function (global) {
  'use strict';

  var STORAGE_KEY = __STORAGE_KEY__;
  var api = null;
  var initialized = false;
  var finished = false;
  var startTime = Date.now();
  var interactionCount = 0;

  function findAPI(win) {
    var tries = 0;
    while (win && tries < 10) {
      try {
        if (win.API && typeof win.API.LMSInitialize === 'function') {
          return win.API;
        }
      } catch (e) {
        break;
      }
      if (win.parent === win) break;
      win = win.parent;
      tries++;
    }
    return null;
  }

  function locateAPI() {
    var found = findAPI(window);
    if (!found && window.opener) {
      try {
        found = findAPI(window.opener);
      } catch (e) {
        found = null;
      }
    }
    return found;
  }

  function formatDuration(ms) {
    var totalSec = Math.max(0, Math.floor(ms / 1000));
    var h = Math.floor(totalSec / 3600);
    var m = Math.floor((totalSec % 3600) / 60);
    var s = totalSec % 60;
    var pad = function (n) { return (n < 10 ? '0' : '') + n; };
    return pad(h) + ':' + pad(m) + ':' + pad(s);
  }

  function formatClockNow() {
    var d = new Date();
    var pad = function (n) { return (n < 10 ? '0' : '') + n; };
    return pad(d.getHours()) + ':' + pad(d.getMinutes()) + ':' + pad(d.getSeconds());
  }

  var ScormBridge = {
    isConnected: false,

    init: function () {
      if (initialized) return this.isConnected;
      api = locateAPI();
      if (api) {
        var res = api.LMSInitialize('');
        if (res === 'true' || res === true) {
          initialized = true;
          this.isConnected = true;
          var st = this.get('cmi.core.lesson_status');
          if (!st || st === 'not attempted') {
            this.set('cmi.core.lesson_status', 'incomplete');
          }
          var cnt = parseInt(this.get('cmi.interactions._count'), 10);
          if (!isNaN(cnt) && cnt >= 0) interactionCount = cnt;
          this.commit();
        }
      }
      return this.isConnected;
    },

    get: function (key) {
      if (this.isConnected && api) {
        try {
          return String(api.LMSGetValue(key) || '');
        } catch (e) {
          return '';
        }
      }
      return '';
    },

    set: function (key, val) {
      if (this.isConnected && api) {
        try {
          api.LMSSetValue(key, String(val));
          return true;
        } catch (e) {
          return false;
        }
      }
      return false;
    },

    commit: function () {
      if (this.isConnected && api) {
        try {
          api.LMSCommit('');
        } catch (e) {
          // ignore
        }
      }
    },

    loadState: function () {
      var raw = '';
      if (this.isConnected) {
        raw = this.get('cmi.suspend_data');
      } else {
        try {
          raw = localStorage.getItem(STORAGE_KEY) || '';
        } catch (e) {
          raw = '';
        }
      }
      if (!raw) return null;
      try {
        return JSON.parse(raw);
      } catch (e) {
        return null;
      }
    },

    saveState: function (stateObj, locationSec) {
      var payload = JSON.stringify(stateObj);
      // Limite SCORM 1.2 cmi.suspend_data = 4096 caratteri
      if (payload.length > 3900 && stateObj.riflessioni) {
        var trimmed = Object.assign({}, stateObj, { riflessioni: {} });
        Object.keys(stateObj.riflessioni).forEach(function (k) {
          trimmed.riflessioni[k] = String(stateObj.riflessioni[k]).slice(0, 120);
        });
        payload = JSON.stringify(trimmed);
      }
      if (this.isConnected) {
        this.set('cmi.suspend_data', payload);
        if (typeof locationSec === 'number' && !isNaN(locationSec)) {
          this.set('cmi.core.lesson_location', String(Math.floor(locationSec)));
        }
        this.commit();
      } else {
        try {
          localStorage.setItem(STORAGE_KEY, payload);
        } catch (e) {
          // ignore
        }
      }
    },

    getSavedLocation: function () {
      if (this.isConnected) {
        var loc = parseFloat(this.get('cmi.core.lesson_location'));
        return isNaN(loc) ? 0 : loc;
      }
      var st = this.loadState();
      return st && typeof st.lastTime === 'number' ? st.lastTime : 0;
    },

    recordInteraction: function (id, type, response, result) {
      if (!this.isConnected) return;
      var idx = interactionCount++;
      var cleanId = String(id).replace(/[^A-Za-z0-9_.-]/g, '_').slice(0, 64);
      var cleanResp = String(response).slice(0, 250);
      this.set('cmi.interactions.' + idx + '.id', cleanId);
      this.set('cmi.interactions.' + idx + '.type', type);
      this.set('cmi.interactions.' + idx + '.time', formatClockNow());
      this.set('cmi.interactions.' + idx + '.student_response', cleanResp);
      this.set('cmi.interactions.' + idx + '.result', result);
      this.commit();
    },

    updateScoreAndStatus: function (rawPercent, allDone, masteryScore, hasGraded) {
      var score = Math.max(0, Math.min(100, Math.round(rawPercent)));
      if (!this.isConnected) return;
      this.set('cmi.core.score.min', '0');
      this.set('cmi.core.score.max', '100');
      this.set('cmi.core.score.raw', String(score));
      if (allDone) {
        if (hasGraded === false) {
          this.set('cmi.core.lesson_status', 'completed');
        } else {
          this.set('cmi.core.lesson_status', score >= masteryScore ? 'passed' : 'failed');
        }
      } else {
        this.set('cmi.core.lesson_status', 'incomplete');
      }
      this.commit();
    },

    finish: function () {
      if (finished || !this.isConnected || !api) return;
      finished = true;
      try {
        this.set('cmi.core.session_time', formatDuration(Date.now() - startTime));
        this.set('cmi.core.exit', 'suspend');
        api.LMSCommit('');
        api.LMSFinish('');
      } catch (e) {
        // ignore
      }
    }
  };

  window.addEventListener('beforeunload', function () { ScormBridge.finish(); });
  window.addEventListener('pagehide', function () { ScormBridge.finish(); });

  global.ScormBridge = ScormBridge;
})(window);
