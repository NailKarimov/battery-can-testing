/* Shared helpers: language, a small DOM builder, number formats, and the plain words for the reasons
   the BMS gives for the limits it publishes. */
(function () {
  'use strict';
  var SPEC = window.SPEC_DATA;
  var App = (window.App = { views: {}, lang: 'en', SPEC: SPEC });

  // ---- language ---------------------------------------------------------------------------------

  var langListeners = [];
  App.onLang = function (fn) {
    langListeners.push(fn);
  };
  App.t = function (en, ru) {
    return App.lang === 'ru' ? ru : en;
  };
  App.setLang = function (lang, silent) {
    App.lang = lang === 'ru' ? 'ru' : 'en';
    var html = document.documentElement;
    html.setAttribute('data-lang', App.lang);
    html.setAttribute('lang', App.lang);
    document.getElementById('lang-en').setAttribute('aria-pressed', String(App.lang === 'en'));
    document.getElementById('lang-ru').setAttribute('aria-pressed', String(App.lang === 'ru'));
    try {
      localStorage.setItem('lang', App.lang);
    } catch (e) {
      /* storage is optional */
    }
    if (!silent)
      langListeners.forEach(function (fn) {
        fn();
      });
  };
  App.initialLang = function () {
    var saved = null;
    try {
      saved = localStorage.getItem('lang');
    } catch (e) {
      /* storage is optional */
    }
    if (saved === 'ru' || saved === 'en') return saved;
    return /^ru/i.test(navigator.language || '') ? 'ru' : 'en';
  };

  // ---- DOM ----------------------------------------------------------------------------------------

  App.h = function (tag, attrs, children) {
    var node = document.createElement(tag);
    if (attrs)
      Object.keys(attrs).forEach(function (key) {
        var value = attrs[key];
        if (value === null || value === undefined || value === false) return;
        if (key.slice(0, 2) === 'on') node.addEventListener(key.slice(2), value);
        else if (key === 'html') node.innerHTML = value;
        else node.setAttribute(key, value === true ? '' : value);
      });
    (Array.isArray(children) ? children : children === undefined ? [] : [children]).forEach(function (child) {
      if (child === null || child === undefined || child === false) return;
      node.appendChild(typeof child === 'object' ? child : document.createTextNode(String(child)));
    });
    return node;
  };
  App.clear = function (node) {
    while (node.firstChild) node.removeChild(node.firstChild);
    return node;
  };
  App.both = function (en, ru) {
    var frag = document.createDocumentFragment();
    frag.appendChild(App.h('span', { class: 'en' }, en));
    frag.appendChild(App.h('span', { class: 'ru' }, ru));
    return frag;
  };

  // ---- formats ------------------------------------------------------------------------------------

  App.num = function (value, digits) {
    return Number(value).toLocaleString(App.lang === 'ru' ? 'ru-RU' : 'en-US', {
      minimumFractionDigits: digits || 0,
      maximumFractionDigits: digits || 0,
    });
  };
  App.clock = function (seconds, withSeconds) {
    var s = ((seconds % 86400) + 86400) % 86400;
    var hh = Math.floor(s / 3600);
    var mm = Math.floor((s % 3600) / 60);
    var text = (hh < 10 ? '0' : '') + hh + ':' + (mm < 10 ? '0' : '') + mm;
    if (withSeconds) text += ':' + (s % 60 < 10 ? '0' : '') + (s % 60);
    return text;
  };
  App.amps = function (value, digits) {
    return App.num(value, digits === undefined ? 1 : digits) + ' ' + App.t('A', 'А');
  };
  App.volts = function (value, digits) {
    return App.num(value, digits === undefined ? 2 : digits) + ' ' + App.t('V', 'В');
  };
  App.cellVolts = function (value) {
    return App.num(value, 3) + ' ' + App.t('V', 'В');
  };
  App.millivolts = function (value) {
    return App.num(value, Math.abs(value) < 10 ? 1 : 0) + ' ' + App.t('mV', 'мВ');
  };
  App.ampSeconds = function (value) {
    if (Math.abs(value) >= 1000) return App.num(value / 1000, 1) + ' ' + App.t('kA·s', 'кА·с');
    return App.num(value, Math.abs(value) < 10 ? 1 : 0) + ' ' + App.t('A·s', 'А·с');
  };
  App.wh = function (value) {
    if (Math.abs(value) >= 1000) return App.num(value / 1000, 2) + ' ' + App.t('kWh', 'кВт·ч');
    return App.num(value) + ' ' + App.t('Wh', 'Вт·ч');
  };
  App.degrees = function (value) {
    return App.num(value, 1) + ' °C';
  };
  App.pct = function (value, digits) {
    return App.num(value, digits === undefined ? 0 : digits) + ' %';
  };
  App.hex = function (value, width) {
    var text = Number(value).toString(16).toUpperCase();
    while (text.length < (width || 3)) text = '0' + text;
    return '0x' + text;
  };
  App.bytes = function (data) {
    return Array.prototype.map
      .call(data, function (byte) {
        return (byte < 16 ? '0' : '') + byte.toString(16).toUpperCase();
      })
      .join(' ');
  };

  // ---- what the controller says to itself, in plain words -------------------------------------------

  var WHY = {
    'the pack will take everything on offer': [
      'the pack will take everything on offer',
      'пакет возьмёт всё, что предложат',
    ],
    'tapering: the fullest cell is near its ceiling': [
      'tapering: the fullest cell is near its ceiling',
      'сбавляем: самая полная ячейка подходит к своему потолку',
    ],
    'derating: the pack is warm': ['derating: the pack is warm', 'снижаем: пакет нагрелся'],
    'a cell is full': ['a cell is full, so nothing more', 'ячейка полна — больше ничего'],
    'too cold to charge at all': ['too cold to charge at all', 'слишком холодно, заряжать нельзя вообще'],
    'the sensors have gone quiet': ['the sensors have gone quiet', 'датчики замолчали'],
    'a cell is over its ceiling': ['a cell is over its ceiling', 'ячейка выше своего потолка'],
    'a cell is under its floor': ['a cell is under its floor', 'ячейка ниже своего предела'],
    'the pack is too hot': ['the pack is too hot', 'пакет перегрелся'],
    'more current than the pack is rated for': [
      'more current than the pack is rated for',
      'ток больше, чем пакет рассчитан выдержать',
    ],
    recovered: ['the fault has cleared: closing again', 'авария снята — закрываем снова'],
  };
  App.whyWords = function (why) {
    if (!why) return '';
    var row = WHY[why];
    return row ? App.t(row[0], row[1]) : why;
  };

  var FLAGS = {
    'charge tapering': ['charge tapering', 'заряд сбавляется'],
    'a cell is high': ['a cell is high', 'ячейка высоко'],
    'a cell is low': ['a cell is low', 'ячейка низко'],
    'too warm': ['too warm', 'слишком тепло'],
    'too cold to charge': ['too cold to charge', 'холодно для заряда'],
    'over current': ['over current', 'перегрузка по току'],
    'fault: contactor open': ['fault: contactor open', 'авария: контактор разомкнут'],
    'sensors stale': ['sensors stale', 'данные датчиков устарели'],
  };
  App.flagWords = function (flag) {
    var row = FLAGS[flag];
    return row ? App.t(row[0], row[1]) : flag;
  };

  // ---- test titles and the rest of the Russian --------------------------------------------------------

  var RU = window.RU_DATA || { tests: {}, steps: [], mutants: {}, suites: {}, areas: {} };
  // Exact text first, then as a pattern. Most step texts are plain sentences, and a few of them
  // contain brackets that would otherwise be read as a regular expression group.
  var stepExact = {};
  (RU.steps || []).forEach(function (pair) {
    stepExact[pair[0]] = pair[1];
  });
  var stepPatterns = (RU.steps || []).map(function (pair) {
    return [new RegExp('^' + pair[0] + '$'), pair[1]];
  });
  App.testTitle = function (test) {
    return App.lang === 'ru' && RU.tests[test.name] ? RU.tests[test.name] : test.title;
  };
  App.stepText = function (text) {
    if (App.lang !== 'ru') return text;
    if (stepExact[text]) return stepExact[text];
    for (var i = 0; i < stepPatterns.length; i++) {
      if (stepPatterns[i][0].test(text)) return text.replace(stepPatterns[i][0], stepPatterns[i][1]);
    }
    return text;
  };
  App.suiteName = function (suite) {
    var row = RU.suites[suite];
    return row ? App.t(row[0], row[1]) : suite;
  };
  App.suiteBlurb = function (suite) {
    var row = RU.suites[suite];
    return row ? App.t(row[2], row[3]) : '';
  };
  App.mutantTitle = function (mutant) {
    return App.lang === 'ru' && RU.mutants[mutant.id] ? RU.mutants[mutant.id] : mutant.title;
  };
  App.areaName = function (area) {
    var row = (RU.areas || {})[area];
    return row ? App.t(row[0], row[1]) : area;
  };
  App.runName = function (id) {
    var row = (window.RUN_WORDS || {})[id];
    return row ? App.t(row[0], row[1]) : id;
  };
  App.runBlurb = function (id) {
    var row = (window.RUN_WORDS || {})[id];
    return row ? App.t(row[2], row[3]) : '';
  };
  App.RU = RU;
})();
