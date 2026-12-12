/* The frame, bit by bit: pick a signal, type a value, see which bits of which bytes carry it. */
(function () {
  'use strict';
  var App = window.App;
  var Twin = window.Twin;
  var SPEC = window.SPEC_DATA;

  var nodes = {};
  var chosen = SPEC.messages[0].name;
  var highlighted = SPEC.messages[0].signals[0].name;
  var values = {};

  function message() {
    for (var i = 0; i < SPEC.messages.length; i++) {
      if (SPEC.messages[i].name === chosen) return SPEC.messages[i];
    }
    return SPEC.messages[0];
  }

  function defaults(msg) {
    if (values[msg.name]) return values[msg.name];
    var out = {};
    msg.signals.forEach(function (signal) {
      var top = (Math.pow(2, signal.signed ? signal.length - 1 : signal.length) - 1) * signal.scale + signal.offset;
      var guess = signal.unit === 'V' ? 56.8 : signal.unit === 'A' ? 42.5 : signal.unit === '%' ? 62 : 0;
      if (signal.name === 'MinCellVoltage') guess = 3.29;
      if (signal.name === 'MaxCellVoltage') guess = 3.32;
      if (signal.offset === -273) guess = 24;
      if (signal.name === 'AlarmFlags') guess = 3;
      if (signal.name === 'ContactorClosed') guess = 1;
      if (signal.name === 'LimitsHeardAgeMs') guess = 120;
      out[signal.name] = Math.min(guess, top);
    });
    values[msg.name] = out;
    return out;
  }

  function encodeNow() {
    var msg = message();
    return Twin.encode(
      { name: msg.name, length: msg.length, signals: msg.signals },
      defaults(msg)
    );
  }

  function drawPicker() {
    var box = App.clear(nodes.picker);
    SPEC.messages.forEach(function (msg) {
      box.appendChild(
        App.h(
          'button',
          {
            type: 'button',
            class: 'chip' + (msg.name === chosen ? ' on' : ''),
            'aria-pressed': String(msg.name === chosen),
            onclick: function () {
              chosen = msg.name;
              highlighted = msg.signals[0].name;
              draw();
            },
          },
          [App.h('span', { class: 'mono' }, App.hex(msg.id)), ' ' + msg.name]
        )
      );
    });
  }

  function drawHead() {
    var msg = message();
    var order = msg.signals.some(function (signal) {
      return signal.big_endian;
    })
      ? App.t('Motorola, big endian', 'Motorola, big endian')
      : App.t('Intel, little endian', 'Intel, little endian');
    App.clear(nodes.head).appendChild(
      App.h('div', {}, [
        App.h('span', { class: 'pill mono' }, App.hex(msg.id)),
        App.h('span', { class: 'pill' }, msg.length + ' ' + App.t('bytes', 'байт')),
        App.h('span', { class: 'pill' }, App.t('every ', 'каждые ') + msg.cycleMs + ' ' + App.t('ms', 'мс')),
        App.h('span', { class: 'pill' }, order),
        App.h('span', { class: 'pill' }, msg.signals.length + ' ' + App.t('signals', 'сигналов')),
      ])
    );
  }

  function drawSignals() {
    var msg = message();
    var current = defaults(msg);
    var box = App.clear(nodes.signals);
    msg.signals.forEach(function (signal, index) {
      var top = (Math.pow(2, signal.signed ? signal.length - 1 : signal.length) - 1) * signal.scale + signal.offset;
      var low = signal.signed ? -Math.pow(2, signal.length - 1) * signal.scale + signal.offset : signal.offset;
      var field = App.h('input', {
        type: 'number',
        class: 'val mono',
        step: String(signal.scale),
        value: String(current[signal.name]),
        oninput: function (event) {
          var raw = Number(event.target.value);
          current[signal.name] = isNaN(raw) ? 0 : raw;
          highlighted = signal.name;
          drawBits();
          drawSignals();
        },
      });
      box.appendChild(
        App.h(
          'div',
          {
            class: 'signal c' + (index % 6) + (signal.name === highlighted ? ' on' : ''),
            onclick: function () {
              highlighted = signal.name;
              draw();
            },
          },
          [
            App.h('div', { class: 'signame mono' }, signal.name),
            App.h('div', { class: 'sigmeta small muted' }, [
              App.both(
                'bit ' + signal.start + ', ' + signal.length + ' bits, ' + (signal.big_endian ? 'big' : 'little') +
                  ' endian, ' + (signal.signed ? 'signed' : 'unsigned'),
                'бит ' + signal.start + ', ' + signal.length + ' бит, ' + (signal.big_endian ? 'big' : 'little') +
                  ' endian, ' + (signal.signed ? 'со знаком' : 'без знака')
              ),
            ]),
            App.h('div', { class: 'sigmeta small muted' }, [
              App.both(
                '× ' + signal.scale + (signal.offset ? ' + ' + signal.offset : '') + ', range ' +
                  App.num(low, signal.scale < 1 ? 2 : 0) + ' … ' + App.num(top, signal.scale < 1 ? 2 : 0) +
                  (signal.unit ? ' ' + signal.unit : ''),
                '× ' + signal.scale + (signal.offset ? ' + ' + signal.offset : '') + ', диапазон ' +
                  App.num(low, signal.scale < 1 ? 2 : 0) + ' … ' + App.num(top, signal.scale < 1 ? 2 : 0) +
                  (signal.unit ? ' ' + signal.unit : '')
              ),
            ]),
            App.h('label', { class: 'sigval' }, [field, App.h('span', { class: 'unit' }, signal.unit || '')]),
          ]
        )
      );
    });
  }

  function drawBits() {
    var msg = message();
    var data = encodeNow();
    var owner = {};
    msg.signals.forEach(function (signal, index) {
      Twin.positions(signal).forEach(function (position, bitIndex) {
        owner[position] = { signal: signal, index: index, bit: bitIndex };
      });
    });

    var box = App.clear(nodes.bits);
    var header = App.h('div', { class: 'bitrow head' }, [App.h('div', { class: 'bytelabel' }, '')]);
    for (var bit = 7; bit >= 0; bit--) header.appendChild(App.h('div', { class: 'bit label' }, 'b' + bit));
    box.appendChild(header);

    for (var byte = 0; byte < msg.length; byte++) {
      var row = App.h('div', { class: 'bitrow' }, [
        App.h('div', { class: 'bytelabel mono' }, App.t('byte ', 'байт ') + byte),
      ]);
      for (var b = 7; b >= 0; b--) {
        var position = byte * 8 + b;
        var own = owner[position];
        var set = (data[byte] >> b) & 1;
        var classes = ['bit'];
        if (own) {
          classes.push('c' + (own.index % 6));
          if (own.signal.name === highlighted) classes.push('on');
        } else classes.push('empty');
        if (set) classes.push('one');
        row.appendChild(
          App.h(
            'div',
            {
              class: classes.join(' '),
              title: own ? own.signal.name + ' [' + own.bit + ']' : App.t('not used', 'не используется'),
            },
            set ? '1' : '0'
          )
        );
      }
      row.appendChild(App.h('div', { class: 'bytehex mono' }, (data[byte] < 16 ? '0' : '') + data[byte].toString(16).toUpperCase()));
      box.appendChild(row);
    }

    App.clear(nodes.hex).appendChild(
      App.h('div', {}, [
        App.h('span', { class: 'muted small' }, App.t('on the wire: ', 'в шине: ')),
        App.h('span', { class: 'mono big-hex' }, App.bytes(data)),
      ])
    );

    var decoded = Twin.decode({ name: msg.name, length: msg.length, signals: msg.signals }, data);
    var table = App.h('table', { class: 'decodetable' }, [
      App.h('thead', {}, [
        App.h('tr', {}, [
          App.h('th', {}, App.both('signal', 'сигнал')),
          App.h('th', {}, App.both('typed in', 'введено')),
          App.h('th', {}, App.both('read back out', 'прочитано обратно')),
          App.h('th', {}, App.both('lost to the scale', 'потеряно на масштабе')),
        ]),
      ]),
    ]);
    var body = App.h('tbody', {}, []);
    msg.signals.forEach(function (signal) {
      var typed = defaults(msg)[signal.name];
      var back = decoded[signal.name];
      var lost = Math.abs(back - typed);
      body.appendChild(
        App.h('tr', { class: signal.name === highlighted ? 'on' : '' }, [
          App.h('td', { class: 'mono' }, signal.name),
          App.h('td', { class: 'mono' }, App.num(typed, 3)),
          App.h('td', { class: 'mono' }, App.num(back, 3)),
          App.h('td', { class: 'mono ' + (lost > signal.scale / 1.9 ? 'warn' : 'muted') }, App.num(lost, 4)),
        ])
      );
    });
    table.appendChild(body);
    App.clear(nodes.decoded).appendChild(table);
  }

  function drawSaw() {
    var box = App.clear(nodes.saw);
    [
      [false, 'Intel: a 16-bit signal starting at bit 16', 'Intel: 16-битный сигнал со стартом на бите 16'],
      [true, 'Motorola: a 16-bit signal starting at bit 23', 'Motorola: 16-битный сигнал со стартом на бите 23'],
    ].forEach(function (row) {
      var signal = {
        name: 'demo',
        start: row[0] ? 23 : 16,
        length: 16,
        big_endian: row[0],
        signed: false,
        scale: 1,
        offset: 0,
      };
      var order = Twin.positions(signal);
      var wrap = App.h('div', { class: 'sawcase' }, [App.h('h4', {}, App.both(row[1], row[2]))]);
      var grid = App.h('div', { class: 'bitmap small' }, []);
      for (var byte = 0; byte < 8; byte++) {
        var line = App.h('div', { class: 'bitrow' }, [
          App.h('div', { class: 'bytelabel mono' }, App.t('byte ', 'байт ') + byte),
        ]);
        for (var b = 7; b >= 0; b--) {
          var position = byte * 8 + b;
          var at = order.indexOf(position);
          line.appendChild(
            App.h(
              'div',
              { class: 'bit ' + (at < 0 ? 'empty' : at === 0 ? 'c0 on' : 'c0'), title: at < 0 ? '' : 'bit ' + at },
              at < 0 ? '·' : String(at)
            )
          );
        }
        grid.appendChild(line);
      }
      wrap.appendChild(grid);
      wrap.appendChild(
        App.h(
          'p',
          { class: 'small muted' },
          App.both(
            'The number in each cell is which bit of the value lands there: 0 is the least significant. ' +
              'Same signal, same length, two different places on the wire.',
            'Число в клетке — какой бит значения туда попадает: 0 — младший. Один и тот же сигнал той же длины — ' +
              'и два разных места в шине.'
          )
        )
      );
      box.appendChild(wrap);
    });
  }

  function draw() {
    drawPicker();
    drawHead();
    drawSignals();
    drawBits();
    drawSaw();
  }

  App.views.wire = {
    init: function () {
      ['picker', 'head', 'signals', 'bits', 'hex', 'decoded', 'saw'].forEach(function (key) {
        nodes[key] = document.getElementById('wire-' + key);
      });
      App.onLang(draw);
      draw();
    },
  };
})();
