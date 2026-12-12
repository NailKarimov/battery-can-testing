/* The nine runs: pick one, see the cells and the current, and what the run cost. */
(function () {
  'use strict';
  var App = window.App;
  var RUNS = window.RUN_DATA;

  var nodes = {};
  var chosen = RUNS.length ? RUNS[0].id : null;

  function run() {
    for (var i = 0; i < RUNS.length; i++) if (RUNS[i].id === chosen) return RUNS[i];
    return RUNS[0];
  }

  function drawPicker() {
    var box = App.clear(nodes.picker);
    RUNS.forEach(function (entry) {
      box.appendChild(
        App.h(
          'button',
          {
            type: 'button',
            class: 'chip' + (entry.id === chosen ? ' on' : ''),
            'aria-pressed': String(entry.id === chosen),
            onclick: function () {
              chosen = entry.id;
              draw();
            },
          },
          App.runName(entry.id)
        )
      );
    });
  }

  function tile(value, en, ru, cls) {
    return App.h('div', { class: 'tile' + (cls ? ' ' + cls : '') }, [
      App.h('div', { class: 'tilenum' }, value),
      App.h('div', { class: 'tilelabel' }, App.both(en, ru)),
    ]);
  }

  function drawTotals() {
    var totals = run().totals;
    var box = App.clear(nodes.totals);
    box.appendChild(
      tile(
        App.ampSeconds(totals.overPublished),
        'over the limit the BMS published',
        'сверх лимита, опубликованного BMS',
        totals.overPublished > 100 ? 'bad' : totals.overPublished > 10 ? 'warn' : 'good'
      )
    );
    box.appendChild(
      tile(
        App.ampSeconds(totals.overHeard),
        'over the limit the charger had heard',
        'сверх лимита, услышанного зарядкой',
        totals.overHeard > 100 ? 'bad' : totals.overHeard > 10 ? 'warn' : 'good'
      )
    );
    box.appendChild(
      tile(
        App.millivolts(totals.overshootMv),
        'past the full line, at the worst moment',
        'за линию «полна» в худший момент',
        totals.overshootMv > 20 ? 'bad' : totals.overshootMv > 1 ? 'warn' : 'good'
      )
    );
    box.appendChild(
      tile(
        App.num(totals.ops),
        'contactor operations',
        'срабатываний контактора',
        totals.ops > 10 ? 'bad' : totals.ops ? 'warn' : 'good'
      )
    );
    box.appendChild(tile(App.wh(totals.inWh), 'energy into the pack', 'энергии в пакет'));
    if (totals.outWh > 1) box.appendChild(tile(App.wh(totals.outWh), 'energy out of the pack', 'энергии из пакета'));
    box.appendChild(tile(App.cellVolts(totals.peakCellV), 'the fullest any cell got', 'как полно дошла ячейка'));
    box.appendChild(tile(App.cellVolts(totals.lowestCellV), 'the emptiest any cell got', 'как низко ушла ячейка'));
    box.appendChild(tile(App.degrees(totals.peakTempC), 'the warmest it got', 'как тепло стало'));
    if (totals.dropped) {
      box.appendChild(
        tile(
          App.num(totals.dropped) + ' / ' + App.num(totals.sent + totals.dropped),
          'frames of limits lost on the wire',
          'кадров с лимитами потеряно в шине',
          'warn'
        )
      );
    }
    if (totals.blindS > 0.5) {
      box.appendChild(
        tile(
          App.num(totals.blindS, 1) + ' ' + App.t('s', 'с'),
          'with no limit in force at all',
          'без действующего лимита вообще',
          'warn'
        )
      );
    }
    if (totals.faults && totals.faults.length) {
      box.appendChild(
        App.h('div', { class: 'tile bad wide' }, [
          App.h('div', { class: 'tilelabel' }, App.both('faults that latched', 'аварии, которые зафиксировались')),
          App.h(
            'ul',
            { class: 'plain' },
            totals.faults.map(function (fault) {
              return App.h('li', {}, App.whyWords(fault));
            })
          ),
        ])
      );
    }
  }

  function drawMoments() {
    var entry = run();
    var box = App.clear(nodes.moments);
    var table = App.h('table', { class: 'moments' }, [
      App.h('thead', {}, [
        App.h('tr', {}, [
          App.h('th', {}, App.both('at', 'в')),
          App.h('th', {}, App.both('the limit in force', 'действующий лимит')),
          App.h('th', {}, App.both('the contactor', 'контактор')),
          App.h('th', {}, App.both('the reason the BMS gave', 'причина, которую назвала BMS')),
        ]),
      ]),
    ]);
    var body = App.h('tbody', {}, []);
    entry.moments.forEach(function (moment) {
      var mm = Math.floor(moment.t / 60);
      var ss = Math.round(moment.t % 60);
      body.appendChild(
        App.h('tr', { class: moment.k ? '' : 'open' }, [
          App.h('td', { class: 'mono' }, mm + ':' + (ss < 10 ? '0' : '') + ss),
          App.h('td', { class: 'mono' }, App.amps(moment.pub)),
          App.h(
            'td',
            {},
            moment.k ? App.t('closed', 'замкнут') : App.h('b', {}, App.t('open', 'разомкнут'))
          ),
          App.h('td', {}, App.whyWords(moment.why)),
        ])
      );
    });
    table.appendChild(body);
    box.appendChild(table);
  }

  function draw() {
    drawPicker();
    App.clear(nodes.tells).appendChild(
      App.h('b', {}, App.runName(run().id) + App.t(' — ', ' — '))
    );
    nodes.tells.appendChild(document.createTextNode(App.runBlurb(run().id)));
    App.runLegend(nodes.legend);
    App.runChart(nodes.chart, run(), {});
    drawTotals();
    drawMoments();
  }

  App.views.runs = {
    init: function () {
      ['picker', 'tells', 'legend', 'chart', 'totals', 'moments'].forEach(function (key) {
        nodes[key] = document.getElementById('runs-' + key);
      });
      App.onLang(draw);
      draw();
    },
  };
})();
