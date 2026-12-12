/* The bus faults: the same silence with two different chargers, lost frames, the error counter. */
(function () {
  'use strict';
  var App = window.App;
  var SPEC = window.SPEC_DATA;
  var RUNS = window.RUN_DATA;
  var NS = 'http://www.w3.org/2000/svg';

  var nodes = {};
  var errors = 0;
  var busOff = false;

  function el(name, attrs, text) {
    var node = document.createElementNS(NS, name);
    Object.keys(attrs || {}).forEach(function (key) {
      node.setAttribute(key, attrs[key]);
    });
    if (text !== undefined) node.textContent = text;
    return node;
  }

  function byId(id) {
    for (var i = 0; i < RUNS.length; i++) if (RUNS[i].id === id) return RUNS[i];
    return null;
  }

  function drawCompare() {
    var box = App.clear(nodes.compare);
    [
      ['quiet-bus', 'good', 'A charger that times out', 'Зарядка с таймаутом'],
      ['quiet-bus-reckless', 'bad', 'A charger that does not', 'Зарядка без таймаута'],
    ].forEach(function (row) {
      var entry = byId(row[0]);
      if (!entry) return;
      var totals = entry.totals;
      var panel = App.h('div', { class: 'panel ' + row[1] }, [
        App.h('h4', {}, App.both(row[2], row[3])),
        App.h('div', { class: 'chartbox' }, []),
        App.h('div', { class: 'panelnums' }, [
          App.h('div', {}, [
            App.h('b', {}, App.ampSeconds(totals.overPublished)),
            ' ',
            App.both('over the published limit', 'сверх опубликованного лимита'),
          ]),
          App.h('div', {}, [
            App.h('b', {}, App.millivolts(totals.overshootMv)),
            ' ',
            App.both('past the full line', 'за линию «полна»'),
          ]),
          App.h('div', {}, [
            App.h('b', {}, App.num(totals.ops)),
            ' ',
            App.both('contactor operations', 'срабатываний контактора'),
          ]),
          App.h('div', {}, [
            App.h('b', {}, App.cellVolts(totals.peakCellV)),
            ' ',
            App.both('the fullest cell got to', 'дошла самая полная ячейка'),
          ]),
        ]),
      ]);
      box.appendChild(panel);
      App.runChart(panel.querySelector('.chartbox'), entry, {});
    });
  }

  function drawRules() {
    var box = App.clear(nodes.rules);
    var s = SPEC.consumer;
    [
      [
        'good',
        'Rule: a limit you have not heard for ' + App.num(s.trust_limits_for_s * 1000) + ' ms is not a limit',
        'Правило: лимит, которого не слышно ' + App.num(s.trust_limits_for_s * 1000) + ' мс, — не лимит',
        'The charger falls to zero. The pack stops charging at 93 % and waits. Nothing is damaged and nobody is ' +
          'pleased, which is what safety usually looks like.',
        'Зарядка падает в ноль. Пакет прекращает заряд на 93 % и ждёт. Ничего не повреждено и никто не доволен — ' +
          'обычно безопасность выглядит именно так.',
      ],
      [
        'bad',
        'No rule: keep the last limit you liked',
        'Без правила: держать последний понравившийся лимит',
        'The charger keeps pushing the limit it heard at the 90th second for two and a half minutes. The cells go ' +
          'past their own full line, and the only thing that stops it is the contactor — which also switches the ' +
          'house off. This is not a straw man: it is what a charger does when nobody wrote the timeout.',
        'Зарядка две с половиной минуты толкает лимит, услышанный на 90-й секунде. Ячейки уходят за свою линию ' +
          '«полна», и остановить это может только контактор — который заодно выключает дом. Это не соломенное ' +
          'чучело: именно так ведёт себя зарядка, в которой никто не написал таймаут.',
      ],
    ].forEach(function (row) {
      box.appendChild(
        App.h('div', { class: 'rule ' + row[0] }, [
          App.h('h4', {}, App.both(row[1], row[2])),
          App.h('p', {}, App.both(row[3], row[4])),
        ])
      );
    });
  }

  function drawLossy() {
    var entry = byId('lossy-bus');
    if (!entry) return;
    App.runLegend(nodes.legend);
    App.runChart(nodes.lossy, entry, {});
    var totals = entry.totals;
    var box = App.clear(nodes.lossytotals);
    [
      [
        App.num(totals.dropped) + ' / ' + App.num(totals.sent + totals.dropped),
        'frames of limits that never arrived',
        'кадров с лимитами, которые не дошли',
      ],
      [App.ampSeconds(totals.overPublished), 'over the published limit', 'сверх опубликованного лимита'],
      [App.ampSeconds(totals.overHeard), 'over what the charger had heard', 'сверх услышанного зарядкой'],
      [App.millivolts(totals.overshootMv), 'past the full line', 'за линию «полна»'],
      [App.num(totals.ops), 'contactor operations', 'срабатываний контактора'],
    ].forEach(function (row) {
      box.appendChild(
        App.h('div', { class: 'tile' }, [
          App.h('div', { class: 'tilenum' }, row[0]),
          App.h('div', { class: 'tilelabel' }, App.both(row[1], row[2])),
        ])
      );
    });
    box.appendChild(
      App.h('div', { class: 'tile wide' }, [
        App.h('div', { class: 'tilelabel' }, [
          App.both(
            'The gap between those two amp-second numbers is the price of the wire: current the charger was obeying ' +
              'faithfully, against a limit the BMS had already moved on from.',
            'Разница между этими двумя ампер-секундными числами — цена провода: ток, которому зарядка послушно ' +
              'следовала, против лимита, от которого BMS уже ушла.'
          ),
        ]),
      ])
    );
  }

  function drawGauge() {
    var warn = SPEC.bus.errorWarningAt;
    var off = SPEC.bus.busOffAt;
    var W = 620;
    var H = 92;
    var pad = 20;
    function x(value) {
      return pad + ((W - 2 * pad) * Math.min(value, off + 40)) / (off + 40);
    }
    var svg = el('svg', {
      viewBox: '0 0 ' + W + ' ' + H,
      class: 'gauge',
      role: 'img',
      'aria-label': App.t('The transmit error counter', 'Счётчик ошибок передачи'),
    });
    svg.appendChild(el('rect', { x: pad, y: 34, width: W - 2 * pad, height: 20, class: 'gaugetrack' }));
    svg.appendChild(el('rect', { x: pad, y: 34, width: Math.max(0, x(errors) - pad), height: 20, class: 'gaugefill' + (busOff ? ' off' : errors >= warn ? ' warn' : '') }));
    [
      [warn, App.t('error warning', 'предупреждение')],
      [off, App.t('bus-off', 'bus-off')],
    ].forEach(function (row) {
      svg.appendChild(el('line', { x1: x(row[0]), y1: 26, x2: x(row[0]), y2: 62, class: 'gaugemark' }));
      svg.appendChild(el('text', { x: x(row[0]), y: 20, class: 'tick', 'text-anchor': 'middle' }, row[1] + ' · ' + row[0]));
    });
    svg.appendChild(el('text', { x: x(errors), y: 76, class: 'tick strong', 'text-anchor': 'middle' }, String(errors)));
    App.clear(nodes.gauge).appendChild(svg);

    App.clear(nodes.fail).appendChild(App.both('a transmission fails (+8)', 'передача не удалась (+8)'));
    App.clear(nodes.ok).appendChild(App.both('a transmission succeeds (−1)', 'передача удалась (−1)'));
    App.clear(nodes.reset).appendChild(App.both('reset', 'сбросить'));

    var out = App.clear(nodes.counterout);
    if (busOff) {
      out.appendChild(
        App.h('p', { class: 'verdict bad' }, [
          App.both(
            'Bus-off. This node has stopped transmitting. The BMS can still see its own cells perfectly well and ' +
              'can still open its contactor — but it can no longer tell anyone anything, and a charger on the other ' +
              'end that waits for limits is now hearing silence.',
            'Bus-off. Узел прекратил передачу. BMS по-прежнему прекрасно видит свои ячейки и может разомкнуть ' +
              'контактор — но сказать кому-либо уже ничего не может, а зарядка на другом конце, ждущая лимитов, ' +
              'теперь слышит тишину.'
          ),
        ])
      );
    } else if (errors >= warn) {
      out.appendChild(
        App.h('p', { class: 'verdict warn' }, [
          App.both(
            'Error warning. Still talking, but something is wrong with the wiring, and this is the number a ' +
              'diagnostic tool should be reading before anything else.',
            'Предупреждение об ошибках. Передача идёт, но с проводкой что-то не так, и это первое число, которое ' +
              'должен читать диагностический прибор.'
          ),
        ])
      );
    } else {
      out.appendChild(
        App.h('p', { class: 'verdict good' }, [
          App.both(
            'Healthy. Note how asymmetric the arithmetic is: eight for a failure, one back for a success. Thirty-two ' +
              'clean frames are needed to undo one bad one, which is the standard saying that a bus that is failing ' +
              'is more likely to keep failing.',
            'Здорово. Обратите внимание на асимметрию арифметики: восемь за отказ, один обратно за успех. Чтобы ' +
              'отработать один плохой кадр, нужно тридцать два чистых — так стандарт говорит, что шина, которая ' +
              'сбоит, скорее всего будет сбоить и дальше.'
          ),
        ])
      );
    }
  }

  function drawArbitration() {
    var box = App.clear(nodes.arb);
    var sorted = SPEC.messages.slice().sort(function (a, b) {
      return a.id - b.id;
    });
    var table = App.h('table', { class: 'arbtable' }, [
      App.h('thead', {}, [
        App.h('tr', {}, [
          App.h('th', {}, App.both('order', 'порядок')),
          App.h('th', {}, App.both('identifier', 'идентификатор')),
          App.h('th', {}, App.both('message', 'сообщение')),
          App.h('th', {}, App.both('in binary', 'в двоичном')),
          App.h('th', {}, App.both('published every', 'публикуется каждые')),
        ]),
      ]),
    ]);
    var body = App.h('tbody', {}, []);
    sorted.forEach(function (msg, index) {
      var bits = msg.id.toString(2);
      while (bits.length < 11) bits = '0' + bits;
      body.appendChild(
        App.h('tr', {}, [
          App.h('td', {}, String(index + 1)),
          App.h('td', { class: 'mono' }, App.hex(msg.id)),
          App.h('td', { class: 'mono' }, msg.name),
          App.h('td', { class: 'mono' }, bits),
          App.h('td', {}, msg.cycleMs + ' ' + App.t('ms', 'мс')),
        ])
      );
    });
    table.appendChild(body);
    box.appendChild(table);
    box.appendChild(
      App.h(
        'p',
        { class: 'small muted' },
        App.both(
          'The consumer’s own status frame has the lowest identifier here, so a charger reporting what it is doing ' +
            'beats the BMS publishing its limits. That is a real design smell in a real DBC, and the arbitration ' +
            'test in this project exists to make it visible rather than to defend it.',
          'У кадра состояния самого потребителя здесь наименьший идентификатор, поэтому зарядка, сообщающая, что она ' +
            'делает, обходит BMS, публикующую лимиты. Это настоящий проектный запах настоящего DBC, и тест на ' +
            'арбитраж в проекте существует, чтобы его было видно, а не чтобы его оправдать.'
        )
      )
    );
  }

  function draw() {
    drawCompare();
    drawRules();
    drawLossy();
    drawGauge();
    drawArbitration();
  }

  App.views.bus = {
    init: function () {
      ['compare', 'rules', 'legend', 'lossy', 'lossytotals', 'gauge', 'counterout', 'arb'].forEach(function (key) {
        nodes[key] = document.getElementById('bus-' + key);
      });
      nodes.fail = document.getElementById('bus-fail');
      nodes.ok = document.getElementById('bus-ok');
      nodes.reset = document.getElementById('bus-reset');
      nodes.fail.addEventListener('click', function () {
        if (busOff) return;
        errors += 8;
        if (errors >= SPEC.bus.busOffAt) busOff = true;
        drawGauge();
      });
      nodes.ok.addEventListener('click', function () {
        if (busOff) return;
        errors = Math.max(0, errors - 1);
        drawGauge();
      });
      nodes.reset.addEventListener('click', function () {
        errors = 0;
        busOff = false;
        drawGauge();
      });
      App.onLang(draw);
      draw();
    },
  };
})();
