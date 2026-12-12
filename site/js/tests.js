/* The last test run: suites, checks in plain words, and the steps and numbers each one measured. */
(function () {
  'use strict';
  var App = window.App;
  var h = App.h;
  var run = window.TEST_DATA;
  var DRIVERS = ['memory', 'virtual', 'vcan'];
  var TEXT = {
    memory: [
      'A bus in memory',
      'Шина в памяти',
      'Frames handed straight from one object to another, with arbitration and frame time still modelled. Nothing can go wrong in the plumbing, so a failure is the law and nothing else.',
      'Кадры передаются из объекта в объект напрямую, но арбитраж и время кадра всё равно смоделированы. В обвязке ломаться нечему, поэтому падение — это именно закон.',
    ],
    virtual: [
      'python-can, virtual bus',
      'python-can, виртуальная шина',
      'The real library, the real Message objects, the real notifier and listener machinery — just no silicon. This is where a bug in how the project talks to python-can shows up.',
      'Настоящая библиотека, настоящие объекты Message, настоящая машинерия notifier и listener — нет только железа. Здесь всплывает ошибка в том, как проект разговаривает с python-can.',
    ],
    vcan: [
      'SocketCAN vcan0',
      'SocketCAN vcan0',
      'A real kernel CAN interface: the frames go through the Linux network stack exactly as they would through a USB adapter. Needs an interface, so it runs in CI and skips on a machine without one.',
      'Настоящий CAN-интерфейс ядра: кадры идут через сетевой стек Linux точно так же, как шли бы через USB-адаптер. Нужен интерфейс, поэтому он идёт в CI и пропускается на машине без него.',
    ],
  };
  var SKIP_RU = {};
  var query = '';
  var open = {};

  function overall(test) {
    var result = 'skipped';
    DRIVERS.forEach(function (driver) {
      var outcome = test.runs[driver];
      if (outcome === 'failed') result = 'failed';
      else if (outcome === 'passed' && result !== 'failed') result = 'passed';
    });
    return result;
  }

  function driverCards() {
    var box = App.clear(document.getElementById('tests-links'));
    DRIVERS.forEach(function (driver) {
      var meta = run.meta[driver];
      if (!meta) return;
      var text = TEXT[driver];
      box.appendChild(
        h('div', { class: 'card' }, [
          h('div', { class: 'eyebrow' }, driver),
          h('h3', null, App.t(text[0], text[1])),
          h('div', { class: 'big' }, [
            App.num(meta.passed),
            ' ',
            h('span', { class: 'pill ' + (meta.failed ? 'bad' : 'ok') }, meta.failed ? App.t(meta.failed + ' failed', 'упало: ' + meta.failed) : App.t('all passed', 'все прошли')),
          ]),
          h('div', { class: 'small muted' }, App.t(meta.skipped + ' skipped', 'пропущено: ' + meta.skipped)),
          h('p', { class: 'small muted' }, App.t(text[2], text[3])),
        ])
      );
    });
  }

  function detail(test) {
    var box = h('div', { class: 'detail' });
    var steps = test.steps || [];
    steps.forEach(function (step) {
      if (step.text) box.appendChild(h('div', { class: 'step' }, App.stepText(step.text)));
      if (step.notes && step.notes.length) {
        var notes = h('div', { class: 'notes' });
        step.notes.forEach(function (note) {
          notes.appendChild(h('div', { class: 'n' }, [h('span', null, App.stepText(note[0])), h('b', null, note[1])]));
        });
        box.appendChild(notes);
      }
      (step.frames || []).forEach(function (frame) {
        box.appendChild(
          h('div', { class: 'fr ' + (frame[0] === '->' ? 'tx' : 'rx') }, [
            h('span', { class: 'dir' }, frame[0] === '->' ? '→' : '←'),
            h('div', { class: 'wire' }, frame[1]),
          ])
        );
      });
    });
    if (!steps.length) {
      box.appendChild(h('p', { class: 'small muted' }, App.both('This check works on the law directly and measures nothing over a whole run.', 'Эта проверка работает прямо с законом и ничего не измеряет на целом прогоне.')));
    }
    DRIVERS.forEach(function (driver) {
      var reason = test.skip && test.skip[driver];
      if (reason) {
        box.appendChild(h('p', { class: 'small muted' }, driver + ' — ' + App.t('skipped: ', 'пропущена: ') + (App.lang === 'ru' && SKIP_RU[reason] ? SKIP_RU[reason] : reason)));
      }
    });
    box.appendChild(h('p', { class: 'small muted mono' }, 'tests/' + test.suite + '.py::' + test.name + (test.params ? '[' + test.params + ']' : '')));
    return box;
  }

  function testRow(test) {
    var result = overall(test);
    var chips = h('span', { class: 'lk' });
    DRIVERS.forEach(function (driver) {
      var outcome = test.runs[driver];
      if (outcome) chips.appendChild(h('i', { class: outcome === 'passed' ? 'p' : outcome === 'failed' ? 'f' : 's' }, driver));
    });
    var node = h('div', { class: 'test ' + result });
    var button = h(
      'button',
      {
        type: 'button',
        'aria-expanded': String(!!open[test.id]),
        onclick: function () {
          open[test.id] = !open[test.id];
          paintSuites();
        },
      },
      [
        h('span', { class: 'mk' }, result === 'failed' ? '✗' : result === 'skipped' ? '○' : '✓'),
        h('span', { class: 'ttl' }, App.testTitle(test)),
        chips,
      ]
    );
    node.appendChild(button);
    if (open[test.id]) node.appendChild(detail(test));
    return node;
  }

  function paintSuites() {
    var box = App.clear(document.getElementById('tests-suites'));
    var suites = {};
    var order = [];
    run.tests.forEach(function (test) {
      if (!suites[test.suite]) {
        suites[test.suite] = [];
        order.push(test.suite);
      }
      suites[test.suite].push(test);
    });
    var shown = 0;
    order.forEach(function (suite) {
      var tests = suites[suite].filter(function (test) {
        if (!query) return true;
        return (App.testTitle(test) + ' ' + test.name + ' ' + suite).toLowerCase().indexOf(query) >= 0;
      });
      if (!tests.length) return;
      shown += tests.length;
      var body = h('div', { class: 'tests' });
      tests.forEach(function (test) {
        body.appendChild(testRow(test));
      });
      var details = h('details', { class: 'suite', open: query ? true : suite === order[0] }, [
        h('summary', null, [
          h('span', null, App.suiteName(suite)),
          h('span', { class: 'pill' }, tests.length),
          h('span', { class: 'small muted' }, App.suiteBlurb(suite)),
        ]),
        body,
      ]);
      box.appendChild(details);
    });
    document.getElementById('tests-none').hidden = shown > 0;
  }

  function paint() {
    driverCards();
    paintSuites();
  }

  App.views.tests = {
    init: function () {
      var search = document.getElementById('tests-search');
      search.placeholder = App.t('search the checks', 'поиск по проверкам');
      search.addEventListener('input', function (event) {
        query = event.target.value.trim().toLowerCase();
        paintSuites();
      });
      paint();
      App.onLang(function () {
        search.placeholder = App.t('search the checks', 'поиск по проверкам');
        paint();
      });
    },
    show: function () {},
    hide: function () {},
  };
})();
