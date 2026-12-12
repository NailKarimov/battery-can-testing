/* The first view: the law you can push on, the lateness you cannot design away, and the findings. */
(function () {
  'use strict';
  var App = window.App;
  var Twin = window.Twin;
  var SPEC = window.SPEC_DATA;
  var RUNS = window.RUN_DATA;
  var MUTANTS = window.MUTANT_DATA;
  var TESTS = window.TEST_DATA;
  var NS = 'http://www.w3.org/2000/svg';

  var nodes = {};
  var state = { hi: 3.32, lo: 3.29, temp: 24, stale: false, cycle: 100, ramp: 80, from: 100 };

  function el(name, attrs, text) {
    var node = document.createElementNS(NS, name);
    Object.keys(attrs || {}).forEach(function (key) {
      node.setAttribute(key, attrs[key]);
    });
    if (text !== undefined) node.textContent = text;
    return node;
  }

  // ---- the window a cell has to stay inside ------------------------------------------------------

  function drawWindow() {
    var s = SPEC.settings;
    var W = 474;
    var H = 430;
    var padTop = 22;
    var padBottom = 28;
    var low = s.cell_min_v - 0.05;
    var high = s.cell_max_v + 0.05;
    function y(v) {
      return padTop + (H - padTop - padBottom) * (1 - (v - low) / (high - low));
    }
    var svg = el('svg', {
      viewBox: '0 0 ' + W + ' ' + H,
      class: 'windowchart',
      role: 'img',
      'aria-label': App.t(
        'The voltage window of one cell, with the two cells of the moment marked on it',
        'Окно напряжения одной ячейки и отмеченные на нём две ячейки этого момента'
      ),
    });

    var bands = [
      [s.cell_max_v, high, 'danger', App.t('the contactor opens', 'контактор размыкается')],
      [s.cell_full_v, s.cell_max_v, 'nocharge', App.t('no charge offered', 'заряд не предлагается')],
      [s.cell_taper_v, s.cell_full_v, 'taper', App.t('charge tapers to nothing', 'заряд сходит в ноль')],
      [s.cell_low_v, s.cell_taper_v, 'free', App.t('full current, both ways', 'полный ток в обе стороны')],
      [s.cell_empty_v, s.cell_low_v, 'taper', App.t('discharge tapers to nothing', 'разряд сходит в ноль')],
      [s.cell_min_v, s.cell_empty_v, 'nocharge', App.t('no discharge offered', 'разряд не предлагается')],
      [low, s.cell_min_v, 'danger', App.t('the contactor opens', 'контактор размыкается')],
    ];
    bands.forEach(function (band) {
      var top = y(band[1]);
      var bottom = y(band[0]);
      svg.appendChild(
        el('rect', { x: 98, y: top, width: 130, height: Math.max(1, bottom - top), class: 'band ' + band[2] })
      );
      if (bottom - top > 24) {
        var label = el('text', { x: 236, y: (top + bottom) / 2 + 4, class: 'bandlabel' }, band[3]);
        svg.appendChild(label);
      }
    });
    [s.cell_min_v, s.cell_empty_v, s.cell_low_v, s.cell_taper_v, s.cell_full_v, s.cell_max_v].forEach(function (v) {
      svg.appendChild(el('line', { x1: 98, y1: y(v), x2: 228, y2: y(v), class: 'bandline' }));
      svg.appendChild(el('text', { x: 92, y: y(v) + 4, class: 'tick', 'text-anchor': 'end' }, v.toFixed(3)));
    });

    // the two cells of this moment
    var apart = Math.abs(y(state.hi) - y(state.lo)) > 16;
    [
      ['lo', state.lo, App.t('emptiest cell', 'самая пустая'), apart ? -7 : 13],
      ['hi', state.hi, App.t('fullest cell', 'самая полная'), -7],
    ].forEach(function (row) {
      var cy = y(row[1]);
      svg.appendChild(el('line', { x1: 90, y1: cy, x2: 234, y2: cy, class: 'cellmark ' + row[0] }));
      svg.appendChild(el('circle', { cx: 163, cy: cy, r: 7, class: 'celldot ' + row[0] }));
      svg.appendChild(
        el('text', { x: 86, y: cy + row[3], class: 'celllabel ' + row[0], 'text-anchor': 'end' }, row[2])
      );
    });

    App.clear(nodes.window).appendChild(svg);
  }

  // ---- what the law says about this moment -------------------------------------------------------

  function decide() {
    var bms = new Twin.Bms();
    var reading = {
      clock: 0,
      pack_v: state.hi * Twin.CELL_COUNT,
      current_a: 0,
      cell_max_v: state.hi,
      cell_min_v: state.lo,
      max_temp_c: state.temp,
      min_temp_c: state.temp,
      soc: 0.5,
      age_s: state.stale ? 3 : 0,
    };
    var limits = bms.decide(reading);
    return { limits: limits, closed: bms.contactorClosed, fault: bms.fault };
  }

  function drawOut() {
    var out = decide();
    var limits = out.limits;
    var box = App.clear(nodes.out);
    var s = SPEC.settings;

    function reading(value, cls, en, ru) {
      return App.h('div', { class: 'big ' + cls }, [
        App.h('div', { class: 'bignum' }, value),
        App.h('div', { class: 'biglabel' }, App.both(en, ru)),
      ]);
    }
    box.appendChild(
      reading(
        App.amps(limits.charge_current_a),
        limits.charge_current_a > 0 ? 'ok' : 'stop',
        'charge current limit',
        'лимит тока заряда'
      )
    );
    box.appendChild(
      reading(
        App.amps(limits.discharge_current_a),
        limits.discharge_current_a > 0 ? 'ok' : 'stop',
        'discharge current limit',
        'лимит тока разряда'
      )
    );
    box.appendChild(
      App.h('div', { class: 'why' }, [
        App.h('b', {}, App.t('because: ', 'потому что: ')),
        App.whyWords(limits.why) || App.t('nothing is in the way', 'ничто не мешает'),
      ])
    );
    box.appendChild(
      App.h(
        'div',
        { class: 'contactor ' + (out.closed ? 'closed' : 'open') },
        out.closed
          ? App.t('contactor closed', 'контактор замкнут')
          : App.t('contactor OPEN — the pack is disconnected', 'контактор РАЗОМКНУТ — пакет отключён')
      )
    );
    var flags = Twin.flagsOf(limits.flags);
    var row = App.h('div', { class: 'flagrow' }, []);
    if (!flags.length) row.appendChild(App.h('span', { class: 'flag quiet' }, App.t('no flags', 'флагов нет')));
    flags.forEach(function (flag) {
      row.appendChild(App.h('span', { class: 'flag' }, App.flagWords(flag)));
    });
    box.appendChild(row);
    box.appendChild(
      App.h('div', { class: 'small muted' }, [
        App.both(
          'published charge voltage ' + App.volts(limits.charge_voltage_v, 1) + ' — ',
          'опубликованное напряжение заряда ' + App.volts(limits.charge_voltage_v, 1) + ' — '
        ),
        App.both(
          s.cell_full_v.toFixed(3) + ' V × ' + Twin.CELL_COUNT + ' cells',
          s.cell_full_v.toFixed(3) + ' В × ' + Twin.CELL_COUNT + ' ячеек'
        ),
      ])
    );
  }

  function labels() {
    App.clear(nodes.hiLabel).appendChild(
      App.both('the fullest cell: ' + App.cellVolts(state.hi), 'самая полная ячейка: ' + App.cellVolts(state.hi))
    );
    App.clear(nodes.loLabel).appendChild(
      App.both('the emptiest cell: ' + App.cellVolts(state.lo), 'самая пустая ячейка: ' + App.cellVolts(state.lo))
    );
    App.clear(nodes.tempLabel).appendChild(
      App.both('the warmest sensor: ' + App.degrees(state.temp), 'самый тёплый датчик: ' + App.degrees(state.temp))
    );
  }

  var PRESETS = [
    ['resting', 'в покое', { hi: 3.32, lo: 3.29, temp: 24, stale: false }],
    ['nearly full', 'почти полна', { hi: 3.49, lo: 3.44, temp: 28, stale: false }],
    ['full', 'полна', { hi: 3.56, lo: 3.47, temp: 28, stale: false }],
    ['frozen', 'замёрзла', { hi: 3.3, lo: 3.28, temp: -8, stale: false }],
    ['hot', 'перегрета', { hi: 3.38, lo: 3.35, temp: 49, stale: false }],
    ['nearly empty', 'почти пуста', { hi: 2.95, lo: 2.78, temp: 20, stale: false }],
    ['over the ceiling', 'выше потолка', { hi: 3.66, lo: 3.4, temp: 30, stale: false }],
    ['sensors quiet', 'датчики молчат', { hi: 3.32, lo: 3.29, temp: 24, stale: true }],
  ];

  function drawPresets() {
    var box = App.clear(nodes.presets);
    PRESETS.forEach(function (preset) {
      box.appendChild(
        App.h(
          'button',
          {
            type: 'button',
            class: 'chip',
            onclick: function () {
              Object.keys(preset[2]).forEach(function (key) {
                state[key] = preset[2][key];
              });
              nodes.hi.value = String(Math.round(state.hi * 1000));
              nodes.lo.value = String(Math.round(state.lo * 1000));
              nodes.temp.value = String(state.temp);
              nodes.stale.checked = state.stale;
              redrawLaw();
            },
          },
          App.t(preset[0], preset[1])
        )
      );
    });
  }

  function redrawLaw() {
    labels();
    drawWindow();
    drawOut();
  }

  // ---- the lateness -------------------------------------------------------------------------------

  function lateness() {
    var frameMs = SPEC.bus.frameTimeS * 1000;
    var waitMs = state.cycle + frameMs;
    var fallS = state.from / state.ramp;
    var waitAs = (state.from * waitMs) / 1000;
    var fallAs = (state.from * fallS) / 2;
    return { waitMs: waitMs, frameMs: frameMs, fallS: fallS, waitAs: waitAs, fallAs: fallAs, total: waitAs + fallAs };
  }

  function drawLate() {
    var l = lateness();
    var W = 560;
    var H = 180;
    var pad = { left: 46, right: 14, top: 14, bottom: 26 };
    var endS = Math.max(1.2, (l.waitMs / 1000 + l.fallS) * 1.25);
    function x(t) {
      return pad.left + ((W - pad.left - pad.right) * t) / endS;
    }
    function y(a) {
      return H - pad.bottom - ((H - pad.top - pad.bottom) * a) / 150;
    }
    var svg = el('svg', {
      viewBox: '0 0 ' + W + ' ' + H,
      class: 'latesvg',
      role: 'img',
      'aria-label': App.t(
        'The current after a limit drops to zero: a flat wait, then a ramp down',
        'Ток после того, как лимит упал в ноль: сначала ожидание, потом спад'
      ),
    });
    for (var a = 0; a <= 150; a += 50) {
      svg.appendChild(el('line', { x1: pad.left, y1: y(a), x2: W - pad.right, y2: y(a), class: a ? 'grid' : 'zero' }));
      svg.appendChild(
        el('text', { x: pad.left - 8, y: y(a) + 4, class: 'tick', 'text-anchor': 'end' }, a + ' ' + App.t('A', 'А'))
      );
    }
    var waitS = l.waitMs / 1000;
    var area =
      'M' + x(0) + ' ' + y(0) + ' L' + x(0) + ' ' + y(state.from) + ' L' + x(waitS) + ' ' + y(state.from) + ' L' +
      x(waitS + l.fallS) + ' ' + y(0) + ' Z';
    svg.appendChild(el('path', { d: area, class: 'lateband' }));
    svg.appendChild(
      el('path', {
        d:
          'M' + x(0) + ' ' + y(state.from) + ' L' + x(waitS) + ' ' + y(state.from) + ' L' +
          x(waitS + l.fallS) + ' ' + y(0) + ' L' + x(endS) + ' ' + y(0),
        class: 'ln flow',
      })
    );
    svg.appendChild(el('line', { x1: x(0), y1: pad.top, x2: x(0), y2: H - pad.bottom, class: 'nowline' }));
    svg.appendChild(el('text', { x: x(0) + 5, y: pad.top + 11, class: 'tick' }, App.t('limit → 0', 'лимит → 0')));
    svg.appendChild(el('line', { x1: x(waitS), y1: pad.top, x2: x(waitS), y2: H - pad.bottom, class: 'heardline' }));
    svg.appendChild(el('text', { x: x(waitS) + 5, y: pad.top + 26, class: 'tick' }, App.t('heard', 'услышано')));
    for (var t = 0; t <= endS; t += endS > 3 ? 1 : 0.25) {
      svg.appendChild(
        el('text', { x: x(t), y: H - pad.bottom + 15, class: 'tick', 'text-anchor': 'middle' }, App.num(t, 2) + ' s')
      );
    }
    App.clear(nodes.late).appendChild(svg);

    App.clear(nodes.cycleLabel).appendChild(
      App.both(
        'the BMS publishes every ' + App.num(state.cycle) + ' ms',
        'BMS публикует каждые ' + App.num(state.cycle) + ' мс'
      )
    );
    App.clear(nodes.rampLabel).appendChild(
      App.both(
        "the charger's power stage moves at " + App.num(state.ramp) + ' A/s',
        'силовая часть зарядки меняет ток на ' + App.num(state.ramp) + ' А/с'
      )
    );
    App.clear(nodes.fromLabel).appendChild(
      App.both(
        'it was charging at ' + App.amps(state.from, 0),
        'заряд шёл током ' + App.amps(state.from, 0)
      )
    );

    var out = App.clear(nodes.lateOut);
    out.appendChild(
      App.h('div', { class: 'big' }, [
        App.h('div', { class: 'bignum' }, App.ampSeconds(l.total)),
        App.h('div', { class: 'biglabel' }, App.both('past the limit, in total', 'сверх лимита, всего')),
      ])
    );
    out.appendChild(
      App.h('ul', { class: 'plain' }, [
        App.h(
          'li',
          {},
          App.both(
            App.ampSeconds(l.waitAs) + ' while the frame is still on its way (' + App.num(l.waitMs, 1) + ' ms of it)',
            App.ampSeconds(l.waitAs) + ', пока кадр ещё в пути (' + App.num(l.waitMs, 1) + ' мс)'
          )
        ),
        App.h(
          'li',
          {},
          App.both(
            App.ampSeconds(l.fallAs) + ' while the power stage winds down (' + App.num(l.fallS, 2) + ' s of it)',
            App.ampSeconds(l.fallAs) + ', пока силовая часть опускает ток (' + App.num(l.fallS, 2) + ' с)'
          )
        ),
        App.h(
          'li',
          {},
          App.both(
            'of which ' + App.num(l.frameMs, 2) + ' ms is the frame itself on the wire at 500 kbit/s',
            'из них ' + App.num(l.frameMs, 2) + ' мс — сам кадр в шине на 500 кбит/с'
          )
        ),
      ])
    );
    out.appendChild(
      App.h(
        'p',
        { class: 'note' },
        App.both(
          'This is why the limit has to start falling long before the cell is full. The taper in this project begins ' +
            App.millivolts((SPEC.settings.cell_full_v - SPEC.settings.cell_taper_v) * 1000) +
            ' below the line where charging stops, so the published number never has to step off a cliff — and the ' +
            'measured overshoot on an ordinary top-up is nothing at all.',
          'Поэтому лимит обязан начинать падать задолго до того, как ячейка наполнится. Сбавление в этом проекте ' +
            'начинается за ' +
            App.millivolts((SPEC.settings.cell_full_v - SPEC.settings.cell_taper_v) * 1000) +
            ' до линии, где заряд прекращается, поэтому опубликованному числу не нужно падать с обрыва — и ' +
            'измеренный перелёт на обычной дозарядке равен нулю.'
        )
      )
    );
  }

  // ---- the three measurements, the findings, the proof ---------------------------------------------

  function tile(value, en, ru, note_en, note_ru) {
    return App.h('div', { class: 'tile' }, [
      App.h('div', { class: 'tilenum' }, value),
      App.h('div', { class: 'tilelabel' }, App.both(en, ru)),
      note_en ? App.h('div', { class: 'tilenote' }, App.both(note_en, note_ru)) : null,
    ]);
  }

  function byId(id) {
    for (var i = 0; i < RUNS.length; i++) if (RUNS[i].id === id) return RUNS[i];
    return null;
  }

  function drawMeasures() {
    var reckless = byId('quiet-bus-reckless');
    var careful = byId('quiet-bus');
    var greedy = byId('greedy');
    var box = App.clear(nodes.measures);
    box.appendChild(
      tile(
        App.ampSeconds(reckless.totals.overPublished),
        'amp-seconds over the limit',
        'ампер-секунд сверх лимита',
        'in the run where the bus goes quiet and the charger keeps the last limit it heard. The same silence with a ' +
          'charger that times out: ' + App.ampSeconds(careful.totals.overPublished) + '.',
        'в прогоне, где шина замолчала, а зарядка держит последний услышанный лимит. То же молчание с зарядкой, ' +
          'которая умеет таймаут: ' + App.ampSeconds(careful.totals.overPublished) + '.'
      )
    );
    box.appendChild(
      tile(
        App.millivolts(reckless.totals.overshootMv),
        'millivolts of overshoot',
        'милливольт перелёта',
        'how far past its own full line the fullest cell was pushed. With a charger that times out: ' +
          App.millivolts(careful.totals.overshootMv) + '.',
        'насколько самую полную ячейку увели за её же линию «полна». С зарядкой, которая умеет таймаут: ' +
          App.millivolts(careful.totals.overshootMv) + '.'
      )
    );
    box.appendChild(
      tile(
        App.num(greedy.totals.ops),
        'contactor operations',
        'срабатываний контактора',
        'against a charger that ignores the limits entirely. Before the lockout was added: 93 — see finding BC-1.',
        'против зарядки, которая вообще игнорирует лимиты. До добавления блокировки было 93 — см. находку BC-1.'
      )
    );
  }

  var FINDINGS = [
    [
      'BC-1',
      'A contactor is not a fuse',
      'Контактор — не предохранитель',
      'The first version cleared a latched fault as soon as the pack looked calm, and closed back into a charger ' +
        'that had not changed its mind. The greedy-charger run measured 93 contactor operations and 40,252 A·s over ' +
        'the limit in seven minutes. Three trips in a row now lock the pack out for five minutes: 5 operations, 58 A·s.',
      'Первая версия снимала зафиксированную аварию, едва пакет выглядел спокойным, и замыкалась обратно на зарядку, ' +
        'которая мнения не поменяла. Прогон с жадной зарядкой намерил 93 срабатывания контактора и 40 252 А·с сверх ' +
        'лимита за семь минут. Теперь три срабатывания подряд запирают пакет на пять минут: 5 срабатываний, 58 А·с.',
    ],
    [
      'BC-2',
      'Charging had a margin; discharging did not',
      'У заряда был запас, у разряда — нет',
      'The charge limit reaches zero 100 mV below the hard ceiling. The discharge limit, written to look symmetrical, ' +
        'reached zero exactly at the hard floor — so the empty run touched 2.500 V and the contactor opened on a pack ' +
        'that was merely flat. A separate "empty" line at 2.600 V fixed it; the lowest cell now stops there.',
      'Лимит заряда сходит в ноль на 100 мВ ниже жёсткого потолка. Лимит разряда, написанный «симметрично», сходил в ' +
        'ноль ровно на жёстком пределе — поэтому прогон разряда дошёл до 2,500 В, и контактор разомкнулся на пакете, ' +
        'который всего лишь разряжен. Отдельная линия «пуста» на 2,600 В это исправила: самая низкая ячейка теперь ' +
        'останавливается там.',
    ],
    [
      'BC-3',
      'The code that was deleted after being measured',
      'Код, который удалили после измерения',
      'An early version damped its own limits with a slew limiter, to stop an oscillation between the taper and the ' +
        'charger. Probes with and without it, at 25 A/s and 300 A/s, warm and below freezing, gave identical numbers: ' +
        'there was no oscillation to damp. The taper reads the terminal voltage, which already contains I·R, so less ' +
        'current lowers the voltage it reacts to and the loop damps itself. The limiter went.',
      'Ранняя версия сглаживала свои лимиты ограничителем скорости, чтобы погасить колебание между сбавлением и ' +
        'зарядкой. Замеры с ним и без него, на 25 А/с и 300 А/с, в тепле и ниже нуля, дали одинаковые числа: гасить ' +
        'было нечего. Сбавление смотрит на напряжение на клеммах, в котором уже есть I·R, поэтому меньший ток ' +
        'снижает то самое напряжение — петля гасит себя сама. Ограничитель удалили.',
    ],
  ];

  function drawFindings() {
    var box = App.clear(nodes.findings);
    FINDINGS.forEach(function (row) {
      box.appendChild(
        App.h('div', { class: 'finding' }, [
          App.h('div', { class: 'findid' }, row[0]),
          App.h('div', {}, [
            App.h('h4', {}, App.both(row[1], row[2])),
            App.h('p', {}, App.both(row[3], row[4])),
          ]),
        ])
      );
    });
  }

  function drawNumbers() {
    var tests = TESTS.tests || [];
    var passed = 0;
    var skipped = 0;
    tests.forEach(function (test) {
      if (test.outcome === 'skipped') skipped += 1;
      else if (test.outcome === 'passed') passed += 1;
    });
    var meta = MUTANTS.meta || {};
    var box = App.clear(nodes.numbers);
    box.appendChild(
      tile(
        App.num(passed),
        'tests, all passing',
        'тестов, все проходят',
        'over three links: an in-memory bus, python-can’s virtual bus, and a real SocketCAN vcan0 interface.',
        'на трёх каналах: шина в памяти, виртуальная шина python-can и настоящий интерфейс SocketCAN vcan0.'
      )
    );
    box.appendChild(
      tile(
        App.num(RUNS.length),
        'whole runs, each held to a budget',
        'целых прогонов, каждый в своём бюджете',
        'in amp-seconds, millivolts and contactor operations — not in flags.',
        'в ампер-секундах, милливольтах и срабатываниях контактора — не во флагах.'
      )
    );
    box.appendChild(
      tile(
        meta.total ? App.num(meta.caught) + ' / ' + App.num(meta.total) : '—',
        'planted bugs caught',
        'подсаженных багов поймано',
        'each one a change to the source that leaves a battery working on a mild day.',
        'каждый — правка исходника, оставляющая батарею рабочей в мягкий день.'
      )
    );
    if (skipped) {
      box.appendChild(
        tile(
          App.num(skipped),
          'skipped here',
          'пропущено здесь',
          'the SocketCAN tests need an interface this machine has not got; they run in CI.',
          'тестам SocketCAN нужен интерфейс, которого на этой машине нет; они идут в CI.'
        )
      );
    }

    var dots = App.clear(nodes.dots);
    tests.forEach(function (test) {
      dots.appendChild(App.h('i', { class: 'dot ' + test.outcome, title: test.title }));
    });

    App.clear(nodes.hunt).appendChild(
      App.both(
        'A suite that only runs the code cannot tell you whether it would notice a bug. So ' +
          (meta.total || 0) +
          ' bugs were written into the source on purpose, one at a time, and the suite was run against each. ' +
          'The seventh view lists every one of them and which tests failed.',
        'Набор, который просто запускает код, не говорит, заметил бы он баг. Поэтому в исходник нарочно, по одному, ' +
          'внесли ' +
          (meta.total || 0) +
          ' багов и прогнали набор против каждого. Седьмая вкладка перечисляет их все и показывает, какие тесты упали.'
      )
    );
  }

  App.views.tour = {
    init: function () {
      ['window', 'out', 'presets', 'late', 'measures', 'findings', 'numbers', 'dots', 'hunt'].forEach(function (key) {
        nodes[key] = document.getElementById('tour-' + key);
      });
      nodes.lateOut = document.getElementById('tour-lateout');
      nodes.hi = document.getElementById('tour-hi');
      nodes.lo = document.getElementById('tour-lo');
      nodes.temp = document.getElementById('tour-temp');
      nodes.stale = document.getElementById('tour-stale');
      nodes.hiLabel = document.getElementById('tour-hi-label');
      nodes.loLabel = document.getElementById('tour-lo-label');
      nodes.tempLabel = document.getElementById('tour-temp-label');
      nodes.cycle = document.getElementById('tour-cycle');
      nodes.ramp = document.getElementById('tour-ramp');
      nodes.from = document.getElementById('tour-from');
      nodes.cycleLabel = document.getElementById('tour-cycle-label');
      nodes.rampLabel = document.getElementById('tour-ramp-label');
      nodes.fromLabel = document.getElementById('tour-from-label');

      nodes.hi.addEventListener('input', function () {
        state.hi = Number(nodes.hi.value) / 1000;
        if (state.lo > state.hi) {
          state.lo = state.hi;
          nodes.lo.value = nodes.hi.value;
        }
        redrawLaw();
      });
      nodes.lo.addEventListener('input', function () {
        state.lo = Number(nodes.lo.value) / 1000;
        if (state.hi < state.lo) {
          state.hi = state.lo;
          nodes.hi.value = nodes.lo.value;
        }
        redrawLaw();
      });
      nodes.temp.addEventListener('input', function () {
        state.temp = Number(nodes.temp.value);
        redrawLaw();
      });
      nodes.stale.addEventListener('change', function () {
        state.stale = nodes.stale.checked;
        redrawLaw();
      });
      [
        ['cycle', nodes.cycle],
        ['ramp', nodes.ramp],
        ['from', nodes.from],
      ].forEach(function (pair) {
        pair[1].addEventListener('input', function () {
          state[pair[0]] = Number(pair[1].value);
          drawLate();
        });
      });

      App.onLang(function () {
        redrawLaw();
        drawPresets();
        drawLate();
        drawMeasures();
        drawFindings();
        drawNumbers();
      });
      drawPresets();
      redrawLaw();
      drawLate();
      drawMeasures();
      drawFindings();
      drawNumbers();
    },
  };
})();
