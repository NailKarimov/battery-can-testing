/* A second implementation, in the browser, of the four things the project is about: the BMS law, the
   consumer's obedience, the frame layout and the diagnostic server.

   It exists so the page can be interactive without a server — move a slider and the limits change
   here, not in Python. That makes it a second opinion, and a second opinion is only worth having if
   someone checks it: `site/test/twin.test.mjs` feeds it the vectors Python recorded
   (`site/test/vectors.json`) and fails the build if a single number differs. Every disagreement so
   far has been the twin's fault, which is the point — the Python is the specification.

   Written in plain ES5-ish JavaScript with no imports, because it is inlined into one HTML file and
   also loaded by Node as a module. */
(function (root, factory) {
  var api = factory();
  if (typeof module === 'object' && module.exports) module.exports = api;
  else root.Twin = api;
})(typeof self !== 'undefined' ? self : this, function () {
  'use strict';

  var CELL_COUNT = 16;

  var FLAG = {
    CHARGE_TAPER: 1 << 0,
    CELL_HIGH: 1 << 1,
    CELL_LOW: 1 << 2,
    TEMP_HIGH: 1 << 3,
    TEMP_LOW_CHARGE: 1 << 4,
    OVER_CURRENT: 1 << 5,
    FAULT: 1 << 6,
    SENSORS_STALE: 1 << 7,
  };

  var FLAG_NAMES = [
    [FLAG.CHARGE_TAPER, 'charge tapering'],
    [FLAG.CELL_HIGH, 'a cell is high'],
    [FLAG.CELL_LOW, 'a cell is low'],
    [FLAG.TEMP_HIGH, 'too warm'],
    [FLAG.TEMP_LOW_CHARGE, 'too cold to charge'],
    [FLAG.OVER_CURRENT, 'over current'],
    [FLAG.FAULT, 'fault: contactor open'],
    [FLAG.SENSORS_STALE, 'sensors stale'],
  ];

  var DEFAULTS = {
    cell_max_v: 3.65,
    cell_full_v: 3.55,
    cell_taper_v: 3.4,
    cell_low_v: 2.9,
    cell_empty_v: 2.6,
    cell_min_v: 2.5,
    temp_max_c: 55.0,
    temp_derate_c: 45.0,
    temp_min_charge_c: 0.0,
    max_charge_a: 100.0,
    max_discharge_a: 150.0,
    over_current_a: 180.0,
    stale_after_s: 0.5,
    recover_cell_v: 3.45,
    recover_hold_s: 5.0,
    retries_before_lockout: 3,
    lockout_s: 300.0,
    settled_s: 60.0,
    contactor_min_closed_s: 2.0,
    publish_every_s: 0.1,
  };

  function settings(over) {
    var out = {};
    Object.keys(DEFAULTS).forEach(function (key) {
      out[key] = DEFAULTS[key];
    });
    Object.keys(over || {}).forEach(function (key) {
      if (key in out) out[key] = over[key];
    });
    return out;
  }

  // ---- the BMS -------------------------------------------------------------------------------------

  function Bms(over) {
    this.s = settings(over);
    this.fault = '';
    this.contactorClosed = true;
    this.published = null;
    this.trips = 0;
    this.lockedUntil = null;
    this._recoverSince = null;
    this._healthySince = null;
  }

  Bms.prototype.ceiling = function (r) {
    var s = this.s;
    var flags = 0;
    if (r.cell_max_v >= s.cell_full_v) {
      return { amps: 0, flags: FLAG.CELL_HIGH | FLAG.CHARGE_TAPER, why: 'a cell is full' };
    }
    if (r.min_temp_c < s.temp_min_charge_c) {
      return { amps: 0, flags: FLAG.TEMP_LOW_CHARGE, why: 'too cold to charge at all' };
    }
    var allowed = s.max_charge_a;
    var why = 'the pack will take everything on offer';
    if (r.cell_max_v > s.cell_taper_v) {
      var span = s.cell_full_v - s.cell_taper_v;
      var share = (s.cell_full_v - r.cell_max_v) / span;
      allowed = s.max_charge_a * share;
      flags |= FLAG.CHARGE_TAPER;
      why = 'tapering: the fullest cell is near its ceiling';
    }
    if (r.max_temp_c > s.temp_derate_c) {
      var warmSpan = s.temp_max_c - s.temp_derate_c;
      var warm = s.max_charge_a * Math.max(0, (s.temp_max_c - r.max_temp_c) / warmSpan);
      if (warm < allowed) {
        allowed = warm;
        why = 'derating: the pack is warm';
      }
      flags |= FLAG.TEMP_HIGH;
    }
    return { amps: allowed, flags: flags, why: why };
  };

  Bms.prototype.floor = function (r) {
    var s = this.s;
    var flags = 0;
    if (r.cell_min_v <= s.cell_low_v) {
      var share = Math.max(0, (r.cell_min_v - s.cell_empty_v) / (s.cell_low_v - s.cell_empty_v));
      return { amps: s.max_discharge_a * share, flags: FLAG.CELL_LOW };
    }
    var allowed = s.max_discharge_a;
    if (r.max_temp_c > s.temp_derate_c) {
      var span = s.temp_max_c - s.temp_derate_c;
      allowed *= Math.max(0, (s.temp_max_c - r.max_temp_c) / span);
      flags |= FLAG.TEMP_HIGH;
    }
    return { amps: allowed, flags: flags };
  };

  Bms.prototype.hardFaults = function (r) {
    var s = this.s;
    if (r.age_s > s.stale_after_s) return 'the sensors have gone quiet';
    if (r.cell_max_v >= s.cell_max_v) return 'a cell is over its ceiling';
    if (r.cell_min_v <= s.cell_min_v) return 'a cell is under its floor';
    if (r.max_temp_c >= s.temp_max_c) return 'the pack is too hot';
    if (Math.abs(r.current_a) >= s.over_current_a) return 'more current than the pack is rated for';
    return '';
  };

  Bms.prototype.canRecover = function (r) {
    var s = this.s;
    if (this.lockedUntil !== null) {
      if (r.clock < this.lockedUntil) return false;
      this.lockedUntil = null;
      this.trips = 0;
    }
    var calm =
      r.age_s <= s.stale_after_s &&
      r.cell_max_v <= s.recover_cell_v &&
      r.cell_min_v >= s.cell_low_v &&
      r.max_temp_c <= s.temp_derate_c;
    if (!calm) {
      this._recoverSince = null;
      return false;
    }
    if (this._recoverSince === null) this._recoverSince = r.clock;
    return r.clock - this._recoverSince >= s.recover_hold_s;
  };

  Bms.prototype.decide = function (reading) {
    var s = this.s;
    var r = reading;
    if (r.age_s === undefined) r.age_s = 0;
    var fault = this.hardFaults(r);
    if (fault && !this.fault) {
      this.fault = fault;
      this.trips += 1;
      this._healthySince = null;
      if (this.trips >= s.retries_before_lockout) this.lockedUntil = r.clock + s.lockout_s;
    }
    if (this.fault) {
      this.contactorClosed = false;
      if (this.canRecover(r)) {
        this.fault = '';
        this.contactorClosed = true;
      }
      var flags = FLAG.FAULT | (r.age_s > s.stale_after_s ? FLAG.SENSORS_STALE : 0);
      this.published = {
        charge_voltage_v: 0,
        charge_current_a: 0,
        discharge_current_a: 0,
        soc_pct: r.soc * 100,
        flags: flags,
        why: this.fault || 'recovered',
      };
      return this.published;
    }
    if (this._healthySince === null) this._healthySince = r.clock;
    else if (r.clock - this._healthySince >= s.settled_s) this.trips = 0;

    var up = this.ceiling(r);
    var down = this.floor(r);
    var allFlags = up.flags | down.flags;
    if (Math.abs(r.current_a) > s.max_discharge_a) allFlags |= FLAG.OVER_CURRENT;
    this.contactorClosed = true;
    this.published = {
      charge_voltage_v: s.cell_full_v * CELL_COUNT,
      charge_current_a: up.amps,
      discharge_current_a: down.amps,
      soc_pct: r.soc * 100,
      flags: allFlags,
      why: up.why,
    };
    return this.published;
  };

  function flagsOf(value) {
    var out = [];
    FLAG_NAMES.forEach(function (pair) {
      if (value & pair[0]) out.push(pair[1]);
    });
    return out;
  }

  // ---- the consumer --------------------------------------------------------------------------------

  var CONSUMER_DEFAULTS = {
    own_max_charge_a: 100.0,
    own_max_discharge_a: 120.0,
    ramp_a_per_s: 25.0,
    trust_limits_for_s: 0.4,
    fall_ramp_a_per_s: 80.0,
  };

  function Consumer(over, wants) {
    this.s = {};
    var self = this;
    Object.keys(CONSUMER_DEFAULTS).forEach(function (key) {
      self.s[key] = (over || {})[key] === undefined ? CONSUMER_DEFAULTS[key] : over[key];
    });
    this.wants_a = wants === undefined ? 100 : wants;
    this.drawing_a = 0;
    this.heard = null;
    this.heardAt = -1e9;
    this.reckless = false;
    this.refused_s = 0;
  }

  Consumer.prototype.hear = function (limits, clock) {
    this.heard = limits;
    this.heardAt = clock;
  };

  Consumer.prototype.allowed = function (clock) {
    if (this.heard === null) return 0;
    if (!this.reckless && clock - this.heardAt > this.s.trust_limits_for_s) return 0;
    if (this.wants_a >= 0) return Math.min(this.s.own_max_charge_a, this.heard.charge_current_a);
    return Math.min(this.s.own_max_discharge_a, this.heard.discharge_current_a);
  };

  Consumer.prototype.step = function (clock, seconds) {
    var ceiling = this.allowed(clock);
    var target = Math.min(Math.abs(this.wants_a), ceiling);
    if (this.wants_a < 0) target = -target;
    if (ceiling <= 0) this.refused_s += seconds;
    var falling = Math.abs(target) < Math.abs(this.drawing_a);
    var step = (falling ? this.s.fall_ramp_a_per_s : this.s.ramp_a_per_s) * seconds;
    if (target > this.drawing_a) this.drawing_a = Math.min(target, this.drawing_a + step);
    else this.drawing_a = Math.max(target, this.drawing_a - step);
    return this.drawing_a;
  };

  // ---- the wire ------------------------------------------------------------------------------------

  function positions(signal) {
    var out = [];
    var index;
    if (!signal.big_endian) {
      for (index = 0; index < signal.length; index++) out.push(signal.start + index);
      return out;
    }
    var byte = Math.floor(signal.start / 8);
    var bit = signal.start % 8;
    var sequential = byte * 8 + (7 - bit);
    for (index = 0; index < signal.length; index++) {
      var seq = sequential + index;
      out.push(Math.floor(seq / 8) * 8 + (7 - (seq % 8)));
    }
    return out.reverse();
  }

  function rawOf(signal, physical) {
    var raw = Math.round((physical - signal.offset) / signal.scale);
    if (signal.signed) {
      var span = Math.pow(2, signal.length - 1);
      raw = Math.max(-span, Math.min(span - 1, raw));
      if (raw < 0) raw += Math.pow(2, signal.length);
      return raw;
    }
    return Math.max(0, Math.min(Math.pow(2, signal.length) - 1, raw));
  }

  function physicalOf(signal, raw) {
    var value = raw;
    if (signal.signed && value >= Math.pow(2, signal.length - 1)) value -= Math.pow(2, signal.length);
    return value * signal.scale + signal.offset;
  }

  function encode(message, values) {
    var data = [];
    var i;
    for (i = 0; i < message.length; i++) data.push(0);
    Object.keys(values).forEach(function (name) {
      var signal = null;
      message.signals.forEach(function (candidate) {
        if (candidate.name === name) signal = candidate;
      });
      if (!signal) throw new Error(message.name + ' has no signal ' + name);
      var raw = rawOf(signal, values[name]);
      positions(signal).forEach(function (position, index) {
        if (Math.floor(raw / Math.pow(2, index)) % 2) data[Math.floor(position / 8)] |= 1 << position % 8;
      });
    });
    return data;
  }

  function decode(message, data) {
    if (data.length !== message.length) {
      throw new Error(message.name + ' is ' + message.length + ' bytes, got ' + data.length);
    }
    var out = {};
    message.signals.forEach(function (signal) {
      var raw = 0;
      positions(signal).forEach(function (position, index) {
        if ((data[Math.floor(position / 8)] >> position % 8) & 1) raw += Math.pow(2, index);
      });
      out[signal.name] = physicalOf(signal, raw);
    });
    return out;
  }

  // ---- the diagnostic server -----------------------------------------------------------------------

  var UDS = {
    SESSION: 0x10,
    READ_DID: 0x22,
    WRITE_DID: 0x2e,
    SECURITY: 0x27,
    READ_DTC: 0x19,
    CLEAR_DTC: 0x14,
    TESTER_PRESENT: 0x3e,
    NEGATIVE: 0x7f,
    DEFAULT_SESSION: 0x01,
    EXTENDED_SESSION: 0x03,
    S3_TIMEOUT_S: 5.0,
    SECURITY_DELAY_S: 10.0,
    MAX_ATTEMPTS: 3,
    SECURITY_LEVEL: 0x01,
  };

  var NRC = {
    0x11: 'service not supported',
    0x12: 'sub-function not supported',
    0x13: 'wrong message length',
    0x22: 'conditions not correct',
    0x24: 'request sequence error',
    0x31: 'request out of range',
    0x33: 'security access denied',
    0x35: 'invalid key',
    0x36: 'exceeded number of attempts',
    0x37: 'required time delay not expired',
    0x7e: 'sub-function not supported in active session',
  };

  function keyFromSeed(seed) {
    // The same toy transform as uds.py. A real one lives in a security module, not in a repository.
    return (((seed ^ 0x5a5a) + 0x1234) & 0xffff) >>> 0;
  }


  var DID = {
    SERIAL: 0xf190,
    PACK_VOLTAGE: 0x0100,
    SOC: 0x0101,
    MAX_CELL_MV: 0x0102,
    MAX_TEMP: 0x0103,
    CHARGE_CAP_A: 0x0200,
  };

  var STATUS_CONFIRMED = 0x09;

  var DTC_BY_FAULT = {
    'a cell is over its ceiling': 0x9a0100,
    'a cell is under its floor': 0x9a0200,
    'the pack is too hot': 0x9a0300,
    'more current than the pack is rated for': 0x9a0400,
    'the sensors have gone quiet': 0x9a0500,
  };

  function Session(lastHeard) {
    this.kind = UDS.DEFAULT_SESSION;
    this.unlocked = false;
    this.seed = null;
    this.attempts = 0;
    this.lockedUntil = 0;
    this.lastHeard = lastHeard || 0;
  }

  Session.prototype.timedOut = function (now) {
    return this.kind !== UDS.DEFAULT_SESSION && now - this.lastHeard > UDS.S3_TIMEOUT_S;
  };

  /* The diagnostic server, mirroring src/battery_lab/uds.py request for request. */
  function Server() {
    this.serial = 'BMS-LAB-0001';
    this.chargeCapA = 100.0;
    this.session = new Session(0);
    this.dtcs = {};
    this.live = {};
    this.faultsNow = [];
  }

  Server.prototype.observe = function (live, fault) {
    this.live = live;
    if (fault) {
      this.faultsNow = [fault];
      if (DTC_BY_FAULT[fault] !== undefined) this.dtcs[DTC_BY_FAULT[fault]] = STATUS_CONFIRMED;
    } else {
      this.faultsNow = [];
    }
  };

  function no(service, nrc) {
    return [UDS.NEGATIVE, service, nrc];
  }

  function be16(value) {
    return [(value >> 8) & 0xff, value & 0xff];
  }

  Server.prototype.valueOf = function (did) {
    if (did === DID.SERIAL) {
      return this.serial.split('').map(function (ch) {
        return ch.charCodeAt(0);
      });
    }
    if (did === DID.PACK_VOLTAGE) return be16(Math.trunc((this.live.pack_v || 0) * 100));
    if (did === DID.SOC) return be16(Math.trunc((this.live.soc || 0) * 100));
    if (did === DID.MAX_CELL_MV) return be16(Math.trunc(this.live.max_cell_mv || 0));
    if (did === DID.MAX_TEMP) return be16(Math.trunc((this.live.max_temp_c || 0) + 273));
    if (did === DID.CHARGE_CAP_A) return be16(Math.trunc(this.chargeCapA * 10));
    return null;
  };

  Server.prototype.request = function (data, now) {
    now = now || 0;
    if (this.session.timedOut(now)) this.session = new Session(now);
    if (!data || !data.length) return no(0x00, 0x13);
    var service = data[0];
    this.session.lastHeard = now;
    if (service === UDS.SESSION) return this.sessionControl(data, now);
    if (service === UDS.READ_DID) return this.readData(data);
    if (service === UDS.WRITE_DID) return this.writeData(data);
    if (service === UDS.SECURITY) return this.security(data, now);
    if (service === UDS.READ_DTC) return this.readDtc(data);
    if (service === UDS.CLEAR_DTC) return this.clearDtc(data);
    if (service === UDS.TESTER_PRESENT) return this.testerPresent(data);
    return no(service, 0x11);
  };

  Server.prototype.sessionControl = function (data, now) {
    if (data.length !== 2) return no(UDS.SESSION, 0x13);
    var wanted = data[1];
    if (wanted !== UDS.DEFAULT_SESSION && wanted !== UDS.EXTENDED_SESSION) return no(UDS.SESSION, 0x12);
    if (wanted === UDS.DEFAULT_SESSION) {
      this.session = new Session(now);
    } else {
      this.session.kind = wanted;
      this.session.unlocked = false;
    }
    return [UDS.SESSION + 0x40, wanted, 0x00, 0x32, 0x01, 0xf4];
  };

  Server.prototype.readData = function (data) {
    if (data.length !== 3) return no(UDS.READ_DID, 0x13);
    var did = (data[1] << 8) | data[2];
    var value = this.valueOf(did);
    if (value === null) return no(UDS.READ_DID, 0x31);
    return [UDS.READ_DID + 0x40, data[1], data[2]].concat(value);
  };

  Server.prototype.writeData = function (data) {
    if (data.length < 4) return no(UDS.WRITE_DID, 0x13);
    var did = (data[1] << 8) | data[2];
    if (did !== DID.CHARGE_CAP_A) return no(UDS.WRITE_DID, 0x31);
    if (this.session.kind !== UDS.EXTENDED_SESSION) return no(UDS.WRITE_DID, 0x22);
    if (!this.session.unlocked) return no(UDS.WRITE_DID, 0x33);
    var wanted = ((data[3] << 8) | data[4]) / 10;
    if (!(wanted >= 0 && wanted <= 200)) return no(UDS.WRITE_DID, 0x31);
    this.chargeCapA = wanted;
    return [UDS.WRITE_DID + 0x40, data[1], data[2]];
  };

  Server.prototype.security = function (data, now) {
    if (data.length < 2) return no(UDS.SECURITY, 0x13);
    var level = data[1];
    if (this.session.kind !== UDS.EXTENDED_SESSION) return no(UDS.SECURITY, 0x22);
    if (now < this.session.lockedUntil) return no(UDS.SECURITY, 0x37);
    if (level === 0x01) {
      if (this.session.seed === null) this.session.seed = 0x1a2b;
      return [UDS.SECURITY + 0x40, level].concat(be16(this.session.seed));
    }
    if (level === 0x02) {
      if (data.length !== 4) return no(UDS.SECURITY, 0x13);
      if (this.session.seed === null) return no(UDS.SECURITY, 0x22);
      var sent = (data[2] << 8) | data[3];
      if (sent !== keyFromSeed(this.session.seed)) {
        this.session.attempts += 1;
        if (this.session.attempts >= UDS.MAX_ATTEMPTS) {
          this.session.lockedUntil = now + UDS.SECURITY_DELAY_S;
          this.session.attempts = 0;
          return no(UDS.SECURITY, 0x36);
        }
        return no(UDS.SECURITY, 0x35);
      }
      this.session.unlocked = true;
      this.session.attempts = 0;
      return [UDS.SECURITY + 0x40, level];
    }
    return no(UDS.SECURITY, 0x12);
  };

  Server.prototype.readDtc = function (data) {
    if (data.length !== 3) return no(UDS.READ_DTC, 0x13);
    if (data[1] !== 0x02) return no(UDS.READ_DTC, 0x12);
    var mask = data[2];
    var out = [UDS.READ_DTC + 0x40, 0x02, STATUS_CONFIRMED];
    var self = this;
    Object.keys(this.dtcs)
      .map(Number)
      .sort(function (a, b) {
        return a - b;
      })
      .forEach(function (code) {
        var status = self.dtcs[code];
        if (status & mask) {
          out.push((code >> 16) & 0xff, (code >> 8) & 0xff, code & 0xff, status);
        }
      });
    return out;
  };

  Server.prototype.clearDtc = function (data) {
    if (data.length !== 4) return no(UDS.CLEAR_DTC, 0x13);
    this.dtcs = {};
    var self = this;
    this.faultsNow.forEach(function (fault) {
      if (DTC_BY_FAULT[fault] !== undefined) self.dtcs[DTC_BY_FAULT[fault]] = STATUS_CONFIRMED;
    });
    return [UDS.CLEAR_DTC + 0x40];
  };

  Server.prototype.testerPresent = function (data) {
    if (data.length !== 2) return no(UDS.TESTER_PRESENT, 0x13);
    if (data[1] & 0x80) return [];
    return [UDS.TESTER_PRESENT + 0x40, 0x00];
  };

  return {
    CELL_COUNT: CELL_COUNT,
    FLAG: FLAG,
    FLAG_NAMES: FLAG_NAMES,
    DEFAULTS: DEFAULTS,
    settings: settings,
    Bms: Bms,
    Consumer: Consumer,
    flagsOf: flagsOf,
    positions: positions,
    encode: encode,
    decode: decode,
    rawOf: rawOf,
    physicalOf: physicalOf,
    UDS: UDS,
    NRC: NRC,
    keyFromSeed: keyFromSeed,
    DID: DID,
    DTC_BY_FAULT: DTC_BY_FAULT,
    STATUS_CONFIRMED: STATUS_CONFIRMED,
    Server: Server,
    Session: Session,
  };
});
