/* Two stacked panels over one clock: what the cells were doing, and what current was flowing.

   Drawn by hand in SVG rather than with a library, because the page has to be one file that opens
   from a memory stick. Dual axes on one panel were tried first and were a lie: volts and amps have
   nothing to do with each other, and overlaying them made coincidences look like causes. */
(function () {
  'use strict';
  var App = window.App;
  var SPEC = window.SPEC_DATA;
  var NS = 'http://www.w3.org/2000/svg';

  var W = 980;
  var TOP_H = 190; // the cells
  var BOTTOM_H = 150; // the current
  var GAP = 26;
  var PAD = { left: 62, right: 152, top: 14, bottom: 26 };
  var H = PAD.top + TOP_H + GAP + BOTTOM_H + PAD.bottom;

  function el(name, attrs) {
    var node = document.createElementNS(NS, name);
    Object.keys(attrs || {}).forEach(function (key) {
      node.setAttribute(key, attrs[key]);
    });
    return node;
  }

  function line(points, x, y) {
    var out = '';
    for (var i = 0; i < points.length; i++) {
      out += (i ? 'L' : 'M') + x(points[i][0]).toFixed(1) + ' ' + y(points[i][1]).toFixed(1) + ' ';
    }
    return out.trim();
  }

  function clockLabel(seconds) {
    var mm = Math.floor(seconds / 60);
    var ss = Math.round(seconds % 60);
    return mm + ':' + (ss < 10 ? '0' : '') + ss;
  }

  /* run: one entry of RUN_DATA. options.marker: seconds to point at, or null. */
  App.runChart = function (container, run, options) {
    options = options || {};
    App.clear(container);
    var points = run.points;
    if (!points || !points.length) return null;
    var s = SPEC.settings;
    var t0 = points[0].t;
    var t1 = points[points.length - 1].t;

    var vLow = s.cell_min_v - 0.02;
    var vHigh = s.cell_max_v + 0.02;
    var aPeak = 10;
    points.forEach(function (p) {
      aPeak = Math.max(aPeak, Math.abs(p.a), p.pub, Math.abs(p.heard));
    });
    aPeak = Math.ceil(aPeak / 25) * 25;
    var aLow = 0;
    points.forEach(function (p) {
      aLow = Math.min(aLow, p.a);
    });
    aLow = aLow < 0 ? -aPeak : 0;

    var innerW = W - PAD.left - PAD.right;
    var topY0 = PAD.top;
    var botY0 = PAD.top + TOP_H + GAP;

    function x(t) {
      return PAD.left + (innerW * (t - t0)) / Math.max(1, t1 - t0);
    }
    function yv(v) {
      return topY0 + TOP_H - (TOP_H * (v - vLow)) / (vHigh - vLow);
    }
    function ya(a) {
      return botY0 + BOTTOM_H - (BOTTOM_H * (a - aLow)) / (aPeak - aLow);
    }

    var svg = el('svg', {
      viewBox: '0 0 ' + W + ' ' + H,
      class: 'runchart',
      role: 'img',
      'aria-label': App.t(
        'Two panels over one clock: the fullest and emptiest cell against the voltage window, and the current against the published limit',
        'Две панели по одному времени: самая полная и самая пустая ячейка внутри окна напряжения и ток против опубликованного лимита'
      ),
    });

    // ---- the clock, shared -----------------------------------------------------------------------
    var span = t1 - t0;
    var every = span > 1200 ? 300 : span > 600 ? 120 : span > 240 ? 60 : 30;
    for (var t = Math.ceil(t0 / every) * every; t <= t1; t += every) {
      var tx = x(t);
      svg.appendChild(el('line', { x1: tx, y1: topY0, x2: tx, y2: topY0 + TOP_H, class: 'grid' }));
      svg.appendChild(el('line', { x1: tx, y1: botY0, x2: tx, y2: botY0 + BOTTOM_H, class: 'grid' }));
      var tick = el('text', { x: tx, y: H - PAD.bottom + 16, class: 'tick', 'text-anchor': 'middle' });
      tick.textContent = clockLabel(t);
      svg.appendChild(tick);
    }

    // ---- where the contactor was open ------------------------------------------------------------
    var open = null;
    points.forEach(function (p, index) {
      if (!p.k && open === null) open = p.t;
      if ((p.k || index === points.length - 1) && open !== null) {
        var from = x(open);
        var to = Math.max(from + 1, x(p.t));
        svg.appendChild(
          el('rect', { x: from, y: topY0, width: to - from, height: TOP_H, class: 'openband' })
        );
        svg.appendChild(
          el('rect', { x: from, y: botY0, width: to - from, height: BOTTOM_H, class: 'openband' })
        );
        open = null;
      }
    });

    // ---- the voltage window ----------------------------------------------------------------------
    [
      [s.cell_max_v, 'hard', App.t('hard ceiling', 'жёсткий потолок')],
      [s.cell_full_v, 'law', App.t('full: no more charge', 'полна: заряд в ноль')],
      [s.cell_taper_v, 'soft', App.t('tapering starts', 'начало сбавления')],
      [s.cell_low_v, 'soft', App.t('discharge tapers', 'разряд сбавляется')],
      [s.cell_empty_v, 'law', App.t('empty: no more discharge', 'пуста: разряд в ноль')],
      [s.cell_min_v, 'hard', App.t('hard floor', 'жёсткий предел')],
    ].forEach(function (row) {
      var ly = yv(row[0]);
      if (ly < topY0 - 1 || ly > topY0 + TOP_H + 1) return;
      svg.appendChild(el('line', { x1: PAD.left, y1: ly, x2: W - PAD.right, y2: ly, class: 'limitline ' + row[1] }));
      var label = el('text', { x: W - PAD.right + 5, y: ly + 3, class: 'tick small' });
      label.textContent = row[2];
      svg.appendChild(label);
      var volts = el('text', { x: PAD.left - 8, y: ly + 3, class: 'tick', 'text-anchor': 'end' });
      volts.textContent = row[0].toFixed(3);
      svg.appendChild(volts);
    });

    function series(key, sign) {
      return points.map(function (p) {
        return [p.t, (sign || 1) * p[key]];
      });
    }

    svg.appendChild(el('path', { d: line(series('lo'), x, yv), class: 'ln lo' }));
    svg.appendChild(el('path', { d: line(series('hi'), x, yv), class: 'ln hi' }));

    // ---- the amps ---------------------------------------------------------------------------------
    var aStep = aPeak >= 150 ? 50 : 25;
    for (var a = aLow; a <= aPeak; a += aStep) {
      var ay = ya(a);
      svg.appendChild(
        el('line', { x1: PAD.left, y1: ay, x2: W - PAD.right, y2: ay, class: a === 0 ? 'zero' : 'grid' })
      );
      var alabel = el('text', { x: PAD.left - 8, y: ay + 4, class: 'tick', 'text-anchor': 'end' });
      alabel.textContent = (a > 0 ? '' : a < 0 ? '−' : '') + Math.abs(a) + ' ' + App.t('A', 'А');
      svg.appendChild(alabel);
    }
    // What was heard goes down first, then the current that actually flowed, then what the BMS
    // published on top: where all three agree the published line is the one worth seeing, and where
    // the charger is obeying a limit the BMS has moved on from, the amber line is the one.
    svg.appendChild(el('path', { d: line(series('heard'), x, ya), class: 'ln heard' }));
    svg.appendChild(el('path', { d: line(series('a'), x, ya), class: 'ln flow' }));
    svg.appendChild(el('path', { d: line(series('pub'), x, ya), class: 'ln pub' }));

    // where the current was above what the BMS had published: the amp-seconds, drawn
    var over = [];
    points.forEach(function (p, index) {
      var drawn = Math.abs(p.a);
      // One amp of slack: below that the difference is the sampling interval, not a breach, and
      // shading it would paint stripes across a run whose measured excess is a rounding error.
      if (drawn > p.pub + 1 && p.a >= 0) {
        var previous = points[index - 1] || p;
        over.push([Math.min(previous.t, p.t), p.t]);
      }
    });
    over.forEach(function (pair) {
      var from = x(pair[0]);
      var to = Math.max(from + 1.5, x(pair[1]));
      svg.appendChild(el('rect', { x: from, y: botY0, width: to - from, height: BOTTOM_H, class: 'overband' }));
    });

    if (options.marker !== null && options.marker !== undefined) {
      var mx = x(options.marker);
      svg.appendChild(el('line', { x1: mx, y1: topY0, x2: mx, y2: botY0 + BOTTOM_H, class: 'nowline' }));
    }

    container.appendChild(svg);
    return { x: x, yv: yv, ya: ya };
  };

  App.runLegend = function (container) {
    App.clear(container);
    [
      ['hi', 'the fullest cell', 'самая полная ячейка'],
      ['lo', 'the emptiest cell', 'самая пустая ячейка'],
      ['pub', 'the limit the BMS published', 'лимит, который опубликовала BMS'],
      ['heard', 'the limit the charger had heard', 'лимит, который услышала зарядка'],
      ['flow', 'the current actually flowing', 'ток, который реально течёт'],
      ['openband', 'the contactor was open', 'контактор был разомкнут'],
      ['overband', 'current above the published limit', 'ток выше опубликованного лимита'],
    ].forEach(function (row) {
      container.appendChild(App.h('span', { class: 'key' }, [App.h('i', { class: row[0] }), App.t(row[1], row[2])]));
    });
  };
})();
