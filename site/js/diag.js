/* A working UDS tester: press a question, read the answer, watch the lock and the clock. */
(function () {
  'use strict';
  var App = window.App;
  var Twin = window.Twin;
  var SPEC = window.SPEC_DATA;

  var nodes = {};
  var server = null;
  var clock = 0;
  var log = [];
  var faults = {};

  var LIVE = { pack_v: 53.1, soc: 0.62, max_cell_mv: 3320, max_temp_c: 24 };

  function fresh() {
    server = new Twin.Server();
    server.observe(LIVE, '');
    clock = 0;
    log = [];
    faults = {};
  }

  function nrcName(code) {
    var text = Twin.NRC[code];
    if (!text) return App.hex(code, 2);
    return text;
  }

  function serviceName(code) {
    var found = null;
    SPEC.uds.services.forEach(function (row) {
      if (row[0] === code) found = row[1];
    });
    return found || App.hex(code, 2);
  }

  function didName(did) {
    var found = null;
    SPEC.uds.dids.forEach(function (row) {
      if (row[0] === did) found = row[1];
    });
    return found;
  }

  function explain(ask, say) {
    if (!say.length) {
      return App.t('nothing: the tester asked for silence', 'ничего: сканер попросил молчать');
    }
    if (say[0] === Twin.UDS.NEGATIVE) {
      return (
        App.t('refused — ', 'отказ — ') +
        serviceName(say[1]) +
        ': ' +
        nrcName(say[2])
      );
    }
    var service = say[0] - 0x40;
    if (service === Twin.UDS.READ_DID) {
      var did = (say[1] << 8) | say[2];
      var body = say.slice(3);
      var value;
      if (did === Twin.DID.SERIAL) {
        value = body
          .map(function (byte) {
            return String.fromCharCode(byte);
          })
          .join('');
      } else {
        var raw = (body[0] << 8) | body[1];
        if (did === Twin.DID.PACK_VOLTAGE) value = App.volts(raw / 100);
        else if (did === Twin.DID.SOC) value = App.pct(raw);
        else if (did === Twin.DID.MAX_CELL_MV) value = App.millivolts(raw);
        else if (did === Twin.DID.MAX_TEMP) value = App.degrees(raw - 273);
        else if (did === Twin.DID.CHARGE_CAP_A) value = App.amps(raw / 10);
        else value = String(raw);
      }
      return App.hex(did, 4) + ' ' + (didName(did) || '') + ' = ' + value;
    }
    if (service === Twin.UDS.SESSION) {
      return say[1] === Twin.UDS.EXTENDED_SESSION
        ? App.t('extended session open', 'расширенная сессия открыта')
        : App.t('back to the default session', 'обратно в сессию по умолчанию');
    }
    if (service === Twin.UDS.SECURITY) {
      if (say.length > 2) {
        var seed = (say[2] << 8) | say[3];
        return (
          App.t('seed ', 'зерно ') +
          App.hex(seed, 4) +
          App.t(' — the key for it is ', ' — ключ к нему ') +
          App.hex(Twin.keyFromSeed(seed), 4)
        );
      }
      return App.t('unlocked', 'разблокировано');
    }
    if (service === Twin.UDS.READ_DTC) {
      var count = Math.floor((say.length - 3) / 4);
      if (!count) return App.t('no stored fault codes', 'сохранённых кодов нет');
      var codes = [];
      for (var i = 0; i < count; i++) {
        var at = 3 + i * 4;
        var code = (say[at] << 16) | (say[at + 1] << 8) | say[at + 2];
        codes.push(App.hex(code, 6));
      }
      return App.t('stored: ', 'сохранено: ') + codes.join(', ');
    }
    if (service === Twin.UDS.CLEAR_DTC) return App.t('codes cleared', 'коды стёрты');
    if (service === Twin.UDS.WRITE_DID) return App.t('written', 'записано');
    if (service === Twin.UDS.TESTER_PRESENT) return App.t('still here', 'я ещё здесь');
    return '';
  }

  function send(ask, label, step) {
    clock += step === undefined ? 0.1 : step;
    var say = server.request(ask, clock);
    log.push({ t: clock, ask: ask, say: say, label: label, text: explain(ask, say) });
    if (log.length > 40) log.shift();
    draw();
  }

  function asks() {
    var seed = server.session.seed;
    return [
      ['read', 'pack voltage', 'напряжение пакета', [0x22, 0x01, 0x00]],
      ['read', 'state of charge', 'заряд в процентах', [0x22, 0x01, 0x01]],
      ['read', 'the fullest cell', 'самая полная ячейка', [0x22, 0x01, 0x02]],
      ['read', 'the warmest sensor', 'самый тёплый датчик', [0x22, 0x01, 0x03]],
      ['read', 'the charge cap', 'предел тока заряда', [0x22, 0x02, 0x00]],
      ['read', 'serial number (12 bytes)', 'серийный номер (12 байт)', [0x22, 0xf1, 0x90]],
      ['read', 'an identifier that does not exist', 'идентификатор, которого нет', [0x22, 0x99, 0x99]],
      ['session', 'open the extended session', 'открыть расширенную сессию', [0x10, 0x03]],
      ['session', 'back to the default session', 'вернуться в сессию по умолчанию', [0x10, 0x01]],
      ['session', 'tester present', 'сканер на связи', [0x3e, 0x00]],
      ['lock', 'ask for a seed', 'запросить зерно', [0x27, 0x01]],
      [
        'lock',
        'send the right key',
        'отправить верный ключ',
        seed === null ? [0x27, 0x02, 0x00, 0x00] : [0x27, 0x02, (Twin.keyFromSeed(seed) >> 8) & 0xff, Twin.keyFromSeed(seed) & 0xff],
      ],
      ['lock', 'send a wrong key', 'отправить неверный ключ', [0x27, 0x02, 0x00, 0x00]],
      ['write', 'cap the charge current at 5 A', 'ограничить ток заряда до 5 А', [0x2e, 0x02, 0x00, 0x00, 0x32]],
      ['write', 'cap it at 900 A', 'ограничить до 900 А', [0x2e, 0x02, 0x00, 0x23, 0x28]],
      ['dtc', 'which codes are stored', 'какие коды сохранены', [0x19, 0x02, 0x09]],
      ['dtc', 'clear the codes', 'стереть коды', [0x14, 0xff, 0xff, 0xff]],
      ['dtc', 'a service this BMS has never heard of', 'сервис, о котором BMS не знает', [0x31, 0x01]],
    ];
  }

  var GROUPS = {
    read: ['Ask it something', 'Спросить что-нибудь'],
    session: ['The session', 'Сессия'],
    lock: ['The lock', 'Замок'],
    write: ['Change a setting', 'Изменить настройку'],
    dtc: ['Fault codes', 'Коды неисправностей'],
  };

  function drawAsks() {
    var box = App.clear(nodes.asks);
    Object.keys(GROUPS).forEach(function (group) {
      var wrap = App.h('div', { class: 'askgroup' }, [
        App.h('h4', {}, App.both(GROUPS[group][0], GROUPS[group][1])),
      ]);
      asks().forEach(function (row) {
        if (row[0] !== group) return;
        wrap.appendChild(
          App.h(
            'button',
            {
              type: 'button',
              class: 'ask',
              onclick: function () {
                send(row[3], App.t(row[1], row[2]));
              },
            },
            [
              App.h('span', { class: 'asklabel' }, App.t(row[1], row[2])),
              App.h('span', { class: 'mono askbytes' }, App.bytes(row[3])),
            ]
          )
        );
      });
      box.appendChild(wrap);
    });

    var wrap2 = App.h('div', { class: 'askgroup' }, [
      App.h('h4', {}, App.both('Make something go wrong', 'Сломать что-нибудь')),
    ]);
    SPEC.uds.dtc.forEach(function (row) {
      wrap2.appendChild(
        App.h(
          'button',
          {
            type: 'button',
            class: 'ask' + (faults[row[1]] ? ' on' : ''),
            onclick: function () {
              faults[row[1]] = !faults[row[1]];
              var live = null;
              Object.keys(faults).forEach(function (fault) {
                if (faults[fault]) live = fault;
              });
              server.observe(LIVE, live || '');
              draw();
            },
          },
          [
            App.h('span', { class: 'asklabel' }, App.whyWords(row[1])),
            App.h('span', { class: 'mono askbytes' }, App.hex(row[0], 6)),
          ]
        )
      );
    });
    box.appendChild(wrap2);
  }

  function drawState() {
    var session = server.session;
    var box = App.clear(nodes.state);
    box.appendChild(
      App.h(
        'span',
        { class: 'pill ' + (session.kind === Twin.UDS.EXTENDED_SESSION ? 'ok' : '') },
        session.kind === Twin.UDS.EXTENDED_SESSION
          ? App.t('extended session', 'расширенная сессия')
          : App.t('default session', 'сессия по умолчанию')
      )
    );
    box.appendChild(
      App.h(
        'span',
        { class: 'pill ' + (session.unlocked ? 'ok' : 'stop') },
        session.unlocked ? App.t('unlocked', 'разблокировано') : App.t('locked', 'заперто')
      )
    );
    box.appendChild(
      App.h('span', { class: 'pill' }, App.t('charge cap ', 'предел заряда ') + App.amps(server.chargeCapA))
    );
    if (session.lockedUntil > clock) {
      box.appendChild(
        App.h(
          'span',
          { class: 'pill stop' },
          App.t('no keys accepted for ', 'ключи не принимаются ещё ') + App.num(session.lockedUntil - clock, 1) + ' s'
        )
      );
    }
    var stale = session.kind !== Twin.UDS.DEFAULT_SESSION ? SPEC.uds.s3 - (clock - session.lastHeard) : null;
    App.clear(nodes.clock).appendChild(
      App.both(
        'clock: ' + App.num(clock, 1) + ' s' + (stale !== null ? ', session goes stale in ' + App.num(Math.max(0, stale), 1) + ' s' : ''),
        'часы: ' + App.num(clock, 1) + ' с' + (stale !== null ? ', сессия устареет через ' + App.num(Math.max(0, stale), 1) + ' с' : '')
      )
    );
    App.clear(nodes.wait).appendChild(App.both('let six seconds pass', 'пусть пройдёт шесть секунд'));
    App.clear(nodes.reset).appendChild(App.both('start again', 'начать заново'));
  }

  function drawLog() {
    var box = App.clear(nodes.log);
    if (!log.length) {
      box.appendChild(
        App.h(
          'p',
          { class: 'muted' },
          App.both('Press a question on the left.', 'Нажмите вопрос слева.')
        )
      );
      return;
    }
    log
      .slice()
      .reverse()
      .forEach(function (entry) {
        var bad = entry.say.length && entry.say[0] === Twin.UDS.NEGATIVE;
        box.appendChild(
          App.h('div', { class: 'turn' + (bad ? ' bad' : '') }, [
            App.h('div', { class: 'turntop' }, [
              App.h('span', { class: 'mono t' }, App.num(entry.t, 1) + ' s'),
              App.h('span', { class: 'label' }, entry.label),
            ]),
            App.h('div', { class: 'mono ask' }, '→ ' + App.bytes(entry.ask)),
            App.h('div', { class: 'mono say' }, '← ' + (entry.say.length ? App.bytes(entry.say) : '—')),
            App.h('div', { class: 'what' }, entry.text),
          ])
        );
      });
  }

  function drawDtc() {
    var box = App.clear(nodes.dtc);
    var table = App.h('table', { class: 'dtc' }, [
      App.h('thead', {}, [
        App.h('tr', {}, [
          App.h('th', {}, App.both('code', 'код')),
          App.h('th', {}, App.both('what latched it', 'что его зафиксировало')),
          App.h('th', {}, App.both('stored now', 'сохранён сейчас')),
          App.h('th', {}, App.both('fault present now', 'авария есть сейчас')),
        ]),
      ]),
    ]);
    var body = App.h('tbody', {}, []);
    SPEC.uds.dtc.forEach(function (row) {
      var stored = server.dtcs[row[0]] !== undefined;
      var present = !!faults[row[1]];
      body.appendChild(
        App.h('tr', {}, [
          App.h('td', { class: 'mono' }, App.hex(row[0], 6)),
          App.h('td', {}, App.whyWords(row[1])),
          App.h('td', { class: stored ? 'yes' : 'no' }, stored ? App.t('yes', 'да') : App.t('no', 'нет')),
          App.h('td', { class: present ? 'yes' : 'no' }, present ? App.t('yes', 'да') : App.t('no', 'нет')),
        ])
      );
    });
    table.appendChild(body);
    box.appendChild(table);
  }

  function drawIsoTp() {
    var box = App.clear(nodes.isotp);
    var text = 'BMS-LAB-0001';
    var payload = [0x62, 0xf1, 0x90].concat(
      text.split('').map(function (ch) {
        return ch.charCodeAt(0);
      })
    );
    var frames = [];
    if (payload.length <= 7) {
      frames.push([payload.length].concat(payload));
    } else {
      frames.push([0x10 | ((payload.length >> 8) & 0x0f), payload.length & 0xff].concat(payload.slice(0, 6)));
      var index = 6;
      var sequence = 1;
      while (index < payload.length) {
        var chunk = payload.slice(index, index + 7);
        while (chunk.length < 7) chunk.push(0);
        frames.push([0x20 | (sequence & 0x0f)].concat(chunk));
        index += 7;
        sequence += 1;
      }
    }
    var rows = [
      ['→', [0x03, 0x22, 0xf1, 0x90, 0, 0, 0, 0], 'the question, in one frame', 'вопрос, одним кадром'],
      ['←', frames[0], 'first frame: twelve more bytes are coming', 'первый кадр: сейчас придёт ещё двенадцать байт'],
      ['→', [0x30, 0x00, 0x00, 0, 0, 0, 0, 0], 'flow control: send them all, as fast as you like', 'управление потоком: присылай всё, с любой скоростью'],
    ];
    frames.slice(1).forEach(function (frame, index) {
      rows.push([
        '←',
        frame,
        'consecutive frame ' + (index + 1),
        'последовательный кадр ' + (index + 1),
      ]);
    });
    var table = App.h('table', { class: 'isotptable' }, [
      App.h('thead', {}, [
        App.h('tr', {}, [
          App.h('th', {}, ''),
          App.h('th', {}, App.both('eight bytes', 'восемь байт')),
          App.h('th', {}, App.both('what it is', 'что это')),
        ]),
      ]),
    ]);
    var body = App.h('tbody', {}, []);
    rows.forEach(function (row) {
      body.appendChild(
        App.h('tr', {}, [
          App.h('td', { class: 'mono dir' }, row[0]),
          App.h('td', { class: 'mono' }, App.bytes(row[1])),
          App.h('td', {}, App.t(row[2], row[3])),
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
          'Reassembled, those bytes say 62 F1 90 then "' + text + '" — a positive answer to the serial number ' +
            'question. The first nibble of each frame is what kind of frame it is; in a consecutive frame the second ' +
            'nibble is the sequence number, and that is the one everybody gets wrong.',
          'Собранные вместе эти байты означают 62 F1 90, а затем «' + text + '» — положительный ответ на вопрос о ' +
            'серийном номере. Первый полубайт каждого кадра — это тип кадра; в последовательном кадре второй ' +
            'полубайт — номер по порядку, и ошибаются именно в нём.'
        )
      )
    );
  }

  function draw() {
    drawAsks();
    drawState();
    drawLog();
    drawDtc();
    drawIsoTp();
    var s3 = document.getElementById('diag-s3');
    var s3ru = document.getElementById('diag-s3-ru');
    if (s3) s3.textContent = String(SPEC.uds.s3);
    if (s3ru) s3ru.textContent = String(SPEC.uds.s3);
  }

  App.views.diag = {
    init: function () {
      ['state', 'clock', 'asks', 'log', 'dtc', 'isotp'].forEach(function (key) {
        nodes[key] = document.getElementById('diag-' + key);
      });
      nodes.wait = document.getElementById('diag-wait');
      nodes.reset = document.getElementById('diag-reset');
      nodes.wait.addEventListener('click', function () {
        clock += 6;
        draw();
      });
      nodes.reset.addEventListener('click', function () {
        fresh();
        draw();
      });
      fresh();
      App.onLang(draw);
      draw();
    },
  };
})();
