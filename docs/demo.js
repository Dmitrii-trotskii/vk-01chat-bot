/* Демонстрация бота «Ирина» в браузере.
 *
 * Работает без ВКонтакте, без ключей и без Python: покупатель открывает страницу
 * и просто пишет сообщения.
 *
 * Что здесь настоящее: услуги и цены из прайса, недельный график смен, расчёт
 * свободных окон с шагом 30 минут и буфером 15 минут, проверка занятости,
 * правило «до визита не меньше 2 часов», правило «имя и телефон — только из слов
 * клиента», запись в память страницы.
 *
 * Что заменено: вместо нейросети — простые правила разговора. Поэтому на странице
 * честно написано, что это демонстрация.
 */
(function () {
  "use strict";

  var DATA = window.DEMO_DATA || { services: [], masters: [], weekly: {}, salon: {} };

  var STEP_MIN = 30;
  var MIN_LEAD_HOURS = 2;
  var MIN_GAP_MIN = 15;
  var WINDOWS_PER_DAY = 3;
  var MORNING = 12 * 60;
  var EVENING = 17 * 60;
  var WEEKDAYS = ["понедельник", "вторник", "среда", "четверг", "пятница", "суббота", "воскресенье"];
  var MONTHS = ["января", "февраля", "марта", "апреля", "мая", "июня",
                "июля", "августа", "сентября", "октября", "ноября", "декабря"];

  /* ── Маленькие помощники ───────────────────────────────────── */

  function pad(value) {
    return (value < 10 ? "0" : "") + value;
  }

  function isoDate(day) {
    return day.getFullYear() + "-" + pad(day.getMonth() + 1) + "-" + pad(day.getDate());
  }

  function weekdayIndex(day) {
    return (day.getDay() + 6) % 7;      // понедельник = 0
  }

  function toMinutes(text) {
    var parts = String(text || "").split(":");
    if (parts.length < 2) { return null; }
    var hours = parseInt(parts[0], 10);
    var minutes = parseInt(parts[1], 10);
    if (isNaN(hours) || isNaN(minutes)) { return null; }
    return hours * 60 + minutes;
  }

  function toText(minutes) {
    return pad(Math.floor(minutes / 60)) + ":" + pad(minutes % 60);
  }

  function money(value) {
    return String(value).replace(/\B(?=(\d{3})+(?!\d))/g, " ") + " ₽";
  }

  function norm(text) {
    return String(text || "").toLowerCase().replace(/ё/g, "е")
      .replace(/[^0-9a-zа-я]+/g, " ").replace(/\s+/g, " ").trim();
  }

  function stem(word) {
    if (word.length > 5) { return word.slice(0, word.length - 2); }
    if (word.length > 3) { return word.slice(0, word.length - 1); }
    return word;
  }

  var STOP = ("и в на с у к по за не а но что как это мне вы мы я хочу хотела хотелось "
    + "можно пожалуйста сколько стоит стоят цена цены стоимость записаться записать "
    + "запишите запиши подскажите скажите здравствуйте привет есть ли ваш ваши бы "
    + "сегодня завтра сейчас время удобно сделать хотелось бы нужно "
    + "после до около ближе утро утром утра днем день дня вечер вечером вечера ночь "
    + "ночью пораньше попозже раньше позже раннее позднее выходных выходные выходной "
    + "неделе неделя неделю следующей следующую этой понедельник вторник среда среду "
    + "среды четверг пятница пятницу субботу суббота воскресенье воскресенья "
    + "января февраля марта апреля мая июня июля августа сентября октября ноября декабря "
    + "янв фев мар апр июн июл авг сен сент окт ноя дек час часа часов минут минуты").split(" ");

  function words(text) {
    return norm(text).split(" ").filter(function (word) {
      return word.length > 1 && STOP.indexOf(word) === -1 && !/^\d+$/.test(word);
    });
  }

  function overlaps(aFrom, aTo, bFrom, bTo) {
    return aFrom < bTo && bFrom < aTo;
  }

  /* ── Понимание даты и времени ──────────────────────────────── */

  function startOfDay(day) {
    return new Date(day.getFullYear(), day.getMonth(), day.getDate());
  }

  function addDays(day, count) {
    return new Date(day.getFullYear(), day.getMonth(), day.getDate() + count);
  }

  function monthFromToken(token) {
    if (/^январ/.test(token)) { return 0; }
    if (/^феврал/.test(token)) { return 1; }
    if (/^март/.test(token) || token === "мар") { return 2; }
    if (/^апрел/.test(token) || token === "апр") { return 3; }
    if (token === "май" || token === "мая" || token === "мае") { return 4; }
    if (/^июн/.test(token)) { return 5; }
    if (/^июл/.test(token)) { return 6; }
    if (/^август/.test(token) || token === "авг") { return 7; }
    if (/^сентябр/.test(token) || token === "сен" || token === "сент") { return 8; }
    if (/^октябр/.test(token) || token === "окт") { return 9; }
    if (/^ноябр/.test(token) || token === "ноя") { return 10; }
    if (/^декабр/.test(token) || token === "дек") { return 11; }
    return null;
  }

  function weekdayFromText(low) {
    if (low.indexOf("понедельник") !== -1) { return 0; }
    if (low.indexOf("вторник") !== -1) { return 1; }
    if (low.indexOf("сред") !== -1) { return 2; }
    if (low.indexOf("четверг") !== -1) { return 3; }
    if (low.indexOf("пятниц") !== -1) { return 4; }
    if (low.indexOf("суббот") !== -1) { return 5; }
    if (low.indexOf("воскресен") !== -1) { return 6; }
    return null;
  }

  function hourToMinutes(hour, minute) {
    var h = hour;
    var m = minute == null ? 0 : minute;
    if (h >= 1 && h <= 7 && m === 0) { h += 12; }   // «в 3 часа» → 15:00
    return h * 60 + m;
  }

  /* Разбирает фразу «завтра после 15:00», «в пятницу», «15 декабря» и т.п. */
  function parseWhen(text) {
    var raw = String(text || "").toLowerCase().replace(/ё/g, "е");
    var low = norm(raw);
    var today = startOfDay(new Date());
    var out = {
      day: null, weekday: null, dayOfMonth: null, month: null,
      timeFrom: null, timeTo: null, period: null,
      earlier: false, later: false,
      hasDate: false, hasTime: false, has: false
    };

    /* 1. Числовая дата «15.12», «15.12.2026», «15/12». */
    var dm = raw.match(/(\d{1,2})[.\/](\d{1,2})(?:[.\/](\d{2,4}))?/);
    if (dm) {
      var d1 = parseInt(dm[1], 10);
      var d2 = parseInt(dm[2], 10);
      if (d2 >= 1 && d2 <= 12) {
        out.dayOfMonth = d1;
        out.month = d2 - 1;
        raw = raw.replace(dm[0], " ");
      } else if (d1 >= 1 && d1 <= 23) {
        out.timeFrom = hourToMinutes(d1, d2 < 60 ? d2 : 0);
        raw = raw.replace(dm[0], " ");
      }
    }

    /* 2. Месяц словом и число: «15 декабря», «декабря 15». */
    var tokens = norm(raw).split(" ");
    var monthIdx = null;
    tokens.forEach(function (token) {
      if (monthIdx === null) {
        var found = monthFromToken(token);
        if (found !== null) { monthIdx = found; }
      }
    });
    if (monthIdx !== null && out.month === null) {
      out.month = monthIdx;
      var num = raw.match(/(?:^|\s)(\d{1,2})(?=\s|$)/);
      if (num) {
        var candidate = parseInt(num[1], 10);
        if (candidate >= 1 && candidate <= 31) { out.dayOfMonth = candidate; }
      }
    }

    /* 3. Относительные дни. */
    if (low.indexOf("послезавтра") !== -1) {
      out.day = addDays(today, 2);
    } else if (low.indexOf("завтра") !== -1) {
      out.day = addDays(today, 1);
    } else if (low.indexOf("сегодня") !== -1) {
      out.day = today;
    }

    /* 4. День недели. */
    if (!out.day) {
      var wd = weekdayFromText(low);
      if (wd !== null) { out.weekday = wd; }
    }

    /* 5. Число месяца без месяца: «15-е», «15 числа», «на 15». */
    if (out.dayOfMonth === null) {
      var dd = raw.match(/(?:на\s+)?(\d{1,2})\s*-?\s*(?:ое|е|ого|го)(?![а-яё])/)
        || raw.match(/(\d{1,2})\s+(?:числа|число)(?![а-яё])/)
        || raw.match(/(?:^|\s)на\s+(\d{1,2})\b(?!\s*[:.]\d)(?!\s*(?:часа|часов|час)(?![а-яё]))(?!\s*ч(?![а-яё]))/);
      if (dd) {
        var dom = parseInt(dd[1], 10);
        if (dom >= 1 && dom <= 31) { out.dayOfMonth = dom; }
      }
    }

    /* 6. Время. */
    var afterMatch = raw.match(/(?:после|позже|начиная\s+с)\s+(\d{1,2})(?:[:.](\d{2}))?/);
    if (afterMatch) {
      out.timeFrom = hourToMinutes(parseInt(afterMatch[1], 10),
        afterMatch[2] ? parseInt(afterMatch[2], 10) : 0);
      raw = raw.replace(afterMatch[0], " ");
    }
    var beforeMatch = raw.match(/(?:до|раньше)\s+(\d{1,2})(?:[:.](\d{2}))?/);
    if (beforeMatch) {
      out.timeTo = hourToMinutes(parseInt(beforeMatch[1], 10),
        beforeMatch[2] ? parseInt(beforeMatch[2], 10) : 0);
      raw = raw.replace(beforeMatch[0], " ");
    }
    var atMatch = raw.match(/(?:в|к|около)\s+(\d{1,2})(?:[:.](\d{2}))?\b/);
    if (atMatch) {
      var at = hourToMinutes(parseInt(atMatch[1], 10),
        atMatch[2] ? parseInt(atMatch[2], 10) : 0);
      if (out.timeFrom === null) { out.timeFrom = at; }
      if (out.timeTo === null) { out.timeTo = at; }
      raw = raw.replace(atMatch[0], " ");
    }
    var hourWord = raw.match(/(\d{1,2})\s*(?:часов|часа|час|ч)(?![а-яё])/);
    if (hourWord && out.timeFrom === null) {
      var hw = hourToMinutes(parseInt(hourWord[1], 10), 0);
      out.timeFrom = hw;
      out.timeTo = hw;
    }
    var colon = raw.match(/(\d{1,2})[:.](\d{2})\b/);
    if (colon && out.timeFrom === null) {
      var cm = parseInt(colon[1], 10) * 60 + parseInt(colon[2], 10);
      out.timeFrom = cm;
      out.timeTo = cm;
    }

    /* 7. Части дня. */
    if (low.indexOf("утр") !== -1) {
      out.period = "morning";
    } else if (low.indexOf("вечер") !== -1) {
      out.period = "evening";
    } else if (low.indexOf("днем") !== -1 || low.indexOf("день") !== -1
               || low.indexOf("обед") !== -1) {
      out.period = "day";
    }

    /* 8. «Пораньше / попозже». */
    if (low.indexOf("пораньше") !== -1 || low.indexOf("как можно раньше") !== -1) {
      out.earlier = true;
    }
    if (low.indexOf("попозже") !== -1 || low.indexOf("как можно позже") !== -1) {
      out.later = true;
    }

    out.hasDate = out.day !== null || out.weekday !== null || out.dayOfMonth !== null;
    out.hasTime = out.timeFrom !== null || out.timeTo !== null
      || out.period !== null || out.earlier || out.later;
    out.has = out.hasDate || out.hasTime;
    return out;
  }

  function resolveDay(when, now) {
    if (!when) { return null; }
    var base = startOfDay(now || new Date());
    if (when.day) { return startOfDay(when.day); }
    if (when.weekday !== null && when.weekday !== undefined) {
      var diff = (when.weekday - weekdayIndex(base) + 7) % 7;
      return addDays(base, diff);
    }
    if (when.dayOfMonth !== null && when.dayOfMonth !== undefined) {
      var month = when.month !== null && when.month !== undefined
        ? when.month : base.getMonth();
      var year = base.getFullYear();
      var cand = new Date(year, month, when.dayOfMonth);
      if (cand < base) {
        cand = when.month !== null && when.month !== undefined
          ? new Date(year + 1, month, when.dayOfMonth)
          : new Date(year, month + 1, when.dayOfMonth);
      }
      return cand;
    }
    return null;
  }

  function describeDay(day) {
    return WEEKDAYS[weekdayIndex(day)] + " " + pad(day.getDate()) + "." + pad(day.getMonth() + 1);
  }

  function mergeWhen(base, extra) {
    if (!base) { return extra; }
    if (!extra) { return base; }
    var out = {};
    Object.keys(extra).forEach(function (key) { out[key] = extra[key]; });
    if (out.day == null) { out.day = base.day; }
    if (out.weekday == null) { out.weekday = base.weekday; }
    if (out.dayOfMonth == null) { out.dayOfMonth = base.dayOfMonth; }
    if (out.month == null) { out.month = base.month; }
    if (out.timeFrom == null) { out.timeFrom = base.timeFrom; }
    if (out.timeTo == null) { out.timeTo = base.timeTo; }
    if (out.period == null) { out.period = base.period; }
    out.earlier = out.earlier || base.earlier;
    out.later = out.later || base.later;
    out.hasDate = out.day != null || out.weekday != null || out.dayOfMonth != null;
    out.hasTime = out.timeFrom != null || out.timeTo != null
      || out.period != null || out.earlier || out.later;
    out.has = out.hasDate || out.hasTime;
    return out;
  }

  function looseWhen(when) {
    var copy = {};
    Object.keys(when).forEach(function (key) { copy[key] = when[key]; });
    copy.day = null;
    copy.weekday = null;
    copy.dayOfMonth = null;
    copy.month = null;
    copy.hasDate = false;
    return copy;
  }

  function filterStartsByTime(starts, when) {
    if (!when || !when.hasTime) { return starts; }
    return starts.filter(function (m) {
      if (when.period === "morning" && m >= 12 * 60) { return false; }
      if (when.period === "day" && (m < 12 * 60 || m >= 17 * 60)) { return false; }
      if (when.period === "evening" && m < 17 * 60) { return false; }
      if (when.timeFrom !== null && m < when.timeFrom) { return false; }
      if (when.timeTo !== null && m > when.timeTo) { return false; }
      return true;
    });
  }

  /* Текст «вторник 08.12 в 15:00, 15:30, мастер Ольга» */
  function describeSlots(slots, omitDate) {
    if (!slots.length) { return ""; }
    var groups = [];
    slots.forEach(function (slot) {
      var day = new Date(slot.date + "T00:00:00");
      var caption = slot.weekday + " " + pad(day.getDate()) + "." + pad(day.getMonth() + 1);
      for (var i = 0; i < groups.length; i += 1) {
        if (groups[i].caption === caption) {
          if (groups[i].times.indexOf(slot.time) === -1) { groups[i].times.push(slot.time); }
          return;
        }
      }
      groups.push({ caption: caption, times: [slot.time] });
    });
    var chunks = groups.map(function (group) {
      return (omitDate ? "" : group.caption + " в ") + group.times.join(", ");
    });
    var whenText = chunks.length === 1 ? chunks[0]
      : chunks.slice(0, -1).join("; ") + " или " + chunks[chunks.length - 1];

    var masters = [];
    slots.forEach(function (slot) {
      if (masters.indexOf(slot.master) === -1) { masters.push(slot.master); }
    });
    var who = "";
    if (masters.length === 1) { who = ", мастер " + masters[0]; }
    else if (masters.length > 1) {
      who = ", мастера " + masters.slice(0, -1).join(", ")
        + " и " + masters[masters.length - 1];
    }
    return whenText + who;
  }

  /* ── Услуги ─────────────────────────────────────────────────── */

  function serviceKeys(service) {
    return words(service.service).map(stem);
  }

  /** Все услуги, которые подходят под слова клиента. */
  function matchServices(text) {
    var query = words(text).map(stem);
    if (!query.length) { return []; }

    /* Синонимы: «шеллак» → «Маникюр с покрытием». */
    var normalized = norm(text);
    var found = [];
    Object.keys(DATA.synonyms || {}).forEach(function (alias) {
      var aliasWords = norm(alias).split(" ").filter(Boolean);
      var hit = aliasWords.every(function (word) {
        return normalized.indexOf(word) !== -1;
      });
      if (!hit) { return; }
      var target = DATA.synonyms[alias];
      DATA.services.forEach(function (item) {
        if (norm(item.service) === norm(target) && found.indexOf(item.service) === -1) {
          found.push(item.service);
        }
      });
    });

    DATA.services.forEach(function (item) {
      var keys = serviceKeys(item);
      var hit = query.every(function (word) {
        return keys.some(function (key) { return key === word; });
      });
      if (hit && found.indexOf(item.service) === -1) { found.push(item.service); }
    });

    return DATA.services.filter(function (item) {
      return found.indexOf(item.service) !== -1;
    });
  }

  function serviceByName(name) {
    var target = norm(name);
    for (var i = 0; i < DATA.services.length; i += 1) {
      if (norm(DATA.services[i].service) === target) { return DATA.services[i]; }
    }
    return null;
  }

  function mastersFor(category) {
    return DATA.masters.filter(function (master) {
      return (master.categories || []).indexOf(category) !== -1;
    });
  }

  /* ── График и окна ──────────────────────────────────────────── */

  var BOOKINGS = [];   // записи этой демонстрации: {date, master, start, end, service}

  function shiftFor(day, masterName) {
    var template = DATA.weekly[String(weekdayIndex(day))];
    if (!template) { return null; }
    return template[masterName] || null;
  }

  function busyFor(dateKey, masterName) {
    return BOOKINGS.filter(function (row) {
      return row.date === dateKey && row.master === masterName;
    }).map(function (row) {
      return [toMinutes(row.start), toMinutes(row.end)];
    });
  }

  function validStarts(shift, busy, duration, buffer, earliest, day) {
    var shiftStart = toMinutes(shift.start);
    var shiftEnd = toMinutes(shift.end);
    var brFrom = shift.break_from ? toMinutes(shift.break_from) : null;
    var brTo = shift.break_to ? toMinutes(shift.break_to) : null;
    var total = duration + buffer;
    var starts = [];
    var start = shiftStart;

    while (start + total <= shiftEnd) {
      var finish = start + duration;
      var withBuffer = finish + buffer;
      var moment = new Date(day.getFullYear(), day.getMonth(), day.getDate(),
                            Math.floor(start / 60), start % 60);
      if (earliest && moment < earliest) { start += STEP_MIN; continue; }
      if (brFrom !== null && brTo !== null && overlaps(start, withBuffer, brFrom, brTo)) {
        start += STEP_MIN; continue;
      }
      var clash = busy.some(function (row) {
        return overlaps(start - MIN_GAP_MIN, withBuffer, row[0], row[1]);
      });
      if (clash) { start += STEP_MIN; continue; }
      starts.push(start);
      start += STEP_MIN;
    }
    return starts;
  }

  function pickStarts(starts) {
    if (!starts.length) { return []; }
    var chosen = [];
    [[0, MORNING], [MORNING, EVENING], [EVENING, 24 * 60]].forEach(function (range) {
      for (var i = 0; i < starts.length; i += 1) {
        if (starts[i] >= range[0] && starts[i] < range[1]) {
          chosen.push(starts[i]);
          break;
        }
      }
    });
    return chosen.length ? chosen.slice(0, WINDOWS_PER_DAY) : starts.slice(0, 1);
  }

  /** Свободные окна: то же правило, что в боте, плюс учёт даты и времени. */
  function freeSlots(service, limit, when) {
    var now = new Date();
    var earliestToday = new Date(now.getTime() + MIN_LEAD_HOURS * 3600 * 1000);
    var masters = mastersFor(service.category);
    var target = resolveDay(when, now);
    var days = [];
    if (target) {
      days.push(target);
    } else {
      for (var offset = 0; offset <= 20; offset += 1) {
        days.push(addDays(startOfDay(now), offset));
      }
    }

    var result = [];
    days.forEach(function (day) {
      if (result.length >= limit) { return; }
      var dateKey = isoDate(day);
      var isToday = dateKey === isoDate(now);
      var daySlots = [];

      masters.forEach(function (master) {
        var shift = shiftFor(day, master.name);
        if (!shift) { return; }
        var starts = validStarts(
          shift,
          busyFor(dateKey, master.name),
          service.duration,
          service.buffer,
          isToday ? earliestToday : null,
          day
        );
        starts = filterStartsByTime(starts, when);
        var chosen = (when && when.hasTime) ? starts : pickStarts(starts);
        chosen.forEach(function (begin) {
          daySlots.push({
            date: dateKey,
            weekday: WEEKDAYS[weekdayIndex(day)],
            time: toText(begin),
            end: toText(begin + service.duration),
            master: master.name,
            duration: service.duration,
            price: service.price
          });
        });
      });

      daySlots.sort(function (a, b) {
        if (a.time === b.time) { return a.master < b.master ? -1 : 1; }
        if (when && when.later) { return a.time < b.time ? 1 : -1; }
        return a.time < b.time ? -1 : 1;
      });

      var seenTime = {};
      var uniqueSlots = [];
      daySlots.forEach(function (slot) {
        if (seenTime[slot.time]) { return; }
        seenTime[slot.time] = true;
        uniqueSlots.push(slot);
      });

      result = result.concat(uniqueSlots.slice(0, Math.max(1, limit - result.length)));
    });

    return result;
  }

  function slotIsFree(slot, service) {
    var day = new Date(slot.date + "T00:00:00");
    var shift = shiftFor(day, slot.master);
    if (!shift) { return false; }
    var start = toMinutes(slot.time);
    var finish = start + service.duration;
    if (start < toMinutes(shift.start) || finish + service.buffer > toMinutes(shift.end)) {
      return false;
    }
    var br = shift.break_from && shift.break_to
      ? [toMinutes(shift.break_from), toMinutes(shift.break_to)] : null;
    if (br && overlaps(start, finish, br[0], br[1])) { return false; }
    return !busyFor(slot.date, slot.master).some(function (row) {
      return overlaps(start - MIN_GAP_MIN, finish + service.buffer, row[0], row[1]);
    });
  }

  /* ── Разговор ───────────────────────────────────────────────── */

  var STATE = {};

  function reset() {
    STATE = {
      step: "wait_service",
      service: null,
      slots: [],
      chosen: null,
      candidates: [],
      events: [],
      said: [],          // слова клиента: имя и телефон берём только отсюда
      pendingWhen: null  // дата/время, названные до уточнения услуги
    };
  }

  function event(tool, args, result) {
    STATE.events.push({ tool: tool, args: args, result: result });
  }

  function salon(key, fallback) {
    return (DATA.salon && DATA.salon[key]) || fallback;
  }

  function greeting() {
    return "Здравствуйте! Я — Ирина, " + salon("name", "салон красоты")
      + ". Подскажите, что хотите сделать — подберу мастера и время 😊";
  }

  function offer(service, when) {
    var target = resolveDay(when, new Date());
    var slots = freeSlots(service, 3, when);
    event("find_slots",
      { service: service.service, limit: 3, when: target ? describeDay(target) : null },
      { ok: true, slots: slots.length });

    if (!slots.length) {
      if (target) {
        var near = freeSlots(service, 3, looseWhen(when));
        if (near.length) {
          return {
            slots: near,
            text: describeDay(target) + ": свободных окон нет. Ближайшие: "
              + describeSlots(near) + ". Что удобнее?"
          };
        }
        return {
          slots: [],
          text: describeDay(target) + ": свободных окон нет, и в ближайшие дни "
            + "график ещё не заполнен. Подскажите другой день."
        };
      }
      return {
        slots: [],
        text: "На ближайшие дни свободных окон не видно: график на эти даты ещё не заполнен."
      };
    }

    var text;
    if (target) {
      text = "«" + service.service + "» — от " + money(service.price)
        + ". " + describeDay(target) + ": " + describeSlots(slots, true)
        + ". Что удобнее?";
    } else {
      text = "«" + service.service + "» — от " + money(service.price)
        + ". Есть " + describeSlots(slots) + ". Что удобнее?";
    }
    return { slots: slots, text: text };
  }

  function pickSlot(text) {
    var slots = STATE.slots;
    if (!slots.length) { return null; }
    var low = norm(text);
    var ordinals = [["перв", 0], ["втор", 1], ["трет", 2]];
    for (var i = 0; i < ordinals.length; i += 1) {
      if (low.indexOf(ordinals[i][0]) !== -1 && ordinals[i][1] < slots.length) {
        return slots[ordinals[i][1]];
      }
    }
    for (var j = 0; j < slots.length; j += 1) {
      if (low.indexOf(slots[j].weekday) !== -1) { return slots[j]; }
    }
    var digits = low.match(/\d{1,2}(?:[:.]\d{2})?/g) || [];
    for (var d = 0; d < digits.length; d += 1) {
      var raw = digits[d].replace(".", ":");
      var hour = raw.split(":")[0];
      for (var k = 0; k < slots.length; k += 1) {
        if (slots[k].time.split(":")[0] === pad(parseInt(hour, 10))) { return slots[k]; }
      }
    }
    return null;
  }

  var NAME_RE = /^[А-Яа-яЁёA-Za-z][А-Яа-яЁёA-Za-z-]{1,19}$/;
  var PHONE_RE = /(?:\+7|8)?[\s\-()]*\d{3}[\s\-)]*\d{3}[\s-]*\d{2}[\s-]*\d{2}/;
  var YES = ["да", "верно", "хорошо", "согласна", "согласен", "записывайте",
             "подтверждаю", "ага", "угу"];

  function isYes(text) {
    var low = norm(text).replace(/[.,!]/g, "");
    if (YES.indexOf(low) !== -1) { return true; }
    return low.indexOf("да") === 0 || low.indexOf("конечно") === 0 || low.indexOf("хорошо") === 0;
  }

  /* name и phone проверяются по словам клиента, как в настоящем боте */
  function nameFromUser(name) {
    var low = norm(name);
    return STATE.said.some(function (phrase) { return norm(phrase).indexOf(low) !== -1; });
  }

  function phoneFromUser(phone) {
    var digits = String(phone).replace(/\D/g, "").slice(-10);
    return STATE.said.some(function (phrase) {
      return String(phrase).replace(/\D/g, "").slice(-10) === digits;
    });
  }

  function normalizePhone(text) {
    var digits = String(text).replace(/\D/g, "");
    if (digits.length === 11 && (digits[0] === "8" || digits[0] === "7")) {
      return "+7" + digits.slice(1);
    }
    if (digits.length === 10) { return "+7" + digits; }
    return "";
  }

  function handle(text) {
    text = String(text || "").slice(0, 500).trim();
    if (!text) { return ["Напишите, пожалуйста, ещё раз."]; }
    STATE.said.push(text);
    var low = norm(text);
    var step = STATE.step;

    if (["сброс", "начать заново", "заново", "/start"].indexOf(low) !== -1) {
      reset();
      return [greeting()];
    }

    if (["адрес", "где вы", "как добраться"].some(function (w) { return low.indexOf(w) !== -1; })) {
      return ["Мы в " + salon("address", "адрес уточню у администратора")
        + ". Если удобнее, подберу время визита."];
    }
    if (["телефон", "позвонить", "номер"].some(function (w) { return low.indexOf(w) !== -1; })
        && step !== "wait_phone") {
      return ["Наш телефон " + salon("phone", "уточню у администратора")
        + ". Можно и здесь записаться — подберу время."];
    }
    if (["какие услуги", "прайс", "что у вас есть", "что вы делаете"].some(function (w) {
      return low.indexOf(w) !== -1;
    })) {
      var lines = DATA.services.slice(0, 8).map(function (item) {
        return "• " + item.service + " — " + money(item.price);
      });
      return ["У нас " + DATA.services.length + " услуг. Вот часть:\n" + lines.join("\n")
        + "\nСкажите, что интересует, — назову время."];
    }

    if (step === "wait_service") {
      /* Сначала смотрим на уточнение к прошлому вопросу: клиент ответил
         «с покрытием» — значит выбираем из тех услуг, что мы назвали. */
      var spelled = words(text).map(stem);
      var candidateKeys = [];
      STATE.candidates.forEach(function (item) {
        candidateKeys = candidateKeys.concat(serviceKeys(item));
      });
      /* Берём слова клиента, которые относятся к названным услугам. Совпасть
         должна вся такая «значимая» часть, иначе из пары «с покрытием /
         с укреплением» подходили обе (баг: полное имя считалось неоднозначным). */
      var relevant = spelled.filter(function (word) {
        return candidateKeys.indexOf(word) !== -1;
      });
      var found = STATE.candidates.filter(function (item) {
        var keys = serviceKeys(item);
        return relevant.length && relevant.every(function (word) {
          return keys.indexOf(word) !== -1;
        });
      });
      if (!found.length) { found = matchServices(text); }
      var ask = parseWhen(text);
      if (STATE.pendingWhen && ask.has) {
        ask = mergeWhen(STATE.pendingWhen, ask);
      }
      if (found.length === 1) {
        STATE.service = found[0];
        STATE.candidates = [];
        STATE.step = "wait_slot";
        var useWhen = mergeWhen(STATE.pendingWhen, ask);
        STATE.pendingWhen = null;
        var plan = offer(found[0], useWhen);
        STATE.slots = plan.slots;
        return [plan.text];
      }
      if (found.length > 1) {
        if (ask.has) { STATE.pendingWhen = ask; }
        STATE.candidates = found.slice(0, 4);
        return ["Уточните, пожалуйста: "
          + STATE.candidates.map(function (i) { return i.service; }).join(", ") + "?"];
      }
      if (STATE.candidates.length && ask.has) {
        STATE.pendingWhen = ask;
        return ["Время запомнила. Уточните услугу: "
          + STATE.candidates.map(function (i) { return i.service; }).join(", ") + "?"];
      }
      return ["Подскажите, что хотите сделать: волосы, ногти, брови и ресницы "
        + "или лицо? Назову цену и свободное время."];
    }

    if (step === "wait_slot") {
      var when = parseWhen(text);
      if (when.hasDate || when.hasTime) {
        var replan = offer(STATE.service, when);
        STATE.slots = replan.slots;
        return [replan.text];
      }
      var slot = pickSlot(text);
      if (!slot) {
        if (STATE.slots.length) {
          return ["Не поняла, какое время. Свободно: " + describeSlots(STATE.slots)
            + ". Скажите «первый», день недели или время — и запишу."];
        }
        return ["Скажите, когда удобно: день недели, число или время — подберу."];
      }
      STATE.chosen = slot;
      STATE.step = "wait_name";
      var day = new Date(slot.date + "T00:00:00");
      return ["Отлично: " + slot.weekday + " " + pad(day.getDate()) + "." + pad(day.getMonth() + 1)
        + " в " + slot.time + (slot.master ? ", мастер " + slot.master : "")
        + ". Как Вас зовут?"];
    }

    if (step === "wait_name") {
      var clean = text.replace(/[.,!?]/g, "").trim();
      if (NAME_RE.test(clean) && nameFromUser(clean)) {
        STATE.name = clean;
        STATE.step = "wait_phone";
        return ["Очень приятно, " + clean + " 😊 Оставьте номер телефона — запишу "
          + "и передам администратору."];
      }
      return ["Простите, не разобрала имя. Напишите, пожалуйста, как Вас зовут."];
    }

    if (step === "wait_phone") {
      var match = text.match(PHONE_RE);
      if (!match) {
        return ["Номер не разобрала. Напишите цифрами, например 8 912 345-67-89."];
      }
      var phone = normalizePhone(match[0]);
      if (!phone || !phoneFromUser(phone)) {
        return ["Клиент не называл такой номер. Спроси телефон ещё раз, не придумывай."];
      }
      STATE.phone = phone;
      STATE.step = "wait_consent";
      return ["Спасибо. И подтвердите, пожалуйста: имя и телефон сохраню только "
        + "для записи и напоминания. Хорошо?"];
    }

    if (step === "wait_consent") {
      if (!isYes(text)) {
        return ["Без Вашего «да» запись не создаю — так требует закон о персональных "
          + "данных. Подтверждаете?"];
      }
      var chosen = STATE.chosen;
      var service = STATE.service;
      var verdict = slotIsFree(chosen, service);
      event("create_booking", {
        service: service.service, date: chosen.date,
        time: chosen.time, master: chosen.master
      }, { ok: verdict, status: verdict ? "новая" : null,
           error: verdict ? null : "busy" });
      if (!verdict) {
        STATE.step = "wait_slot";
        return ["Секунду, это время только что заняли. Есть другие окна — "
          + "подскажите, когда удобно?"];
      }
      BOOKINGS.push({
        date: chosen.date, master: chosen.master, start: chosen.time,
        end: chosen.end, service: service.service,
        name: STATE.name, phone: STATE.phone
      });
      STATE.step = "done";
      var when = new Date(chosen.date + "T00:00:00");
      return ["Записала: " + service.service + ", " + chosen.weekday + " "
        + pad(when.getDate()) + "." + pad(when.getMonth() + 1) + " в " + chosen.time
        + (chosen.master ? ", мастер " + chosen.master : "")
        + ".\nАдрес — " + salon("address", "уточню у администратора")
        + ". За день до визита администратор напомнит. Если планы изменятся — "
        + "напишите за 24 часа, отменим без штрафа.",
        "Может, сразу подберём следующее окно через 3–4 недели?"];
    }

    return ["Хорошо. Напишите «сброс», если хотите начать разговор заново."];
  }

  /* ── Страница ───────────────────────────────────────────────── */

  function ready(fn) {
    if (document.readyState === "loading") {
      document.addEventListener("DOMContentLoaded", fn);
    } else { fn(); }
  }

  ready(function () {
    var feed = document.getElementById("feed");
    var log = document.getElementById("log");
    var book = document.getElementById("book");
    var input = document.getElementById("text");
    var send = document.getElementById("send");
    var form = document.getElementById("form");
    if (!feed || !form) { return; }

    reset();

    function bubble(text, who) {
      var el = document.createElement("div");
      el.className = "msg " + who;
      el.textContent = text;
      feed.appendChild(el);
      feed.scrollTop = feed.scrollHeight;
      return el;
    }

    function showEvents(events) {
      if (!events || !events.length) { return; }
      log.innerHTML = "";
      events.forEach(function (item) {
        var box = document.createElement("div");
        box.className = "ev";
        var title = document.createElement("b");
        title.textContent = item.tool;
        var code = document.createElement("code");
        code.textContent = "запрос: " + JSON.stringify(item.args)
          + "\nответ:  " + JSON.stringify(item.result);
        box.appendChild(title);
        box.appendChild(code);
        log.appendChild(box);
      });
    }

    function showBookings() {
      if (!BOOKINGS.length) { book.innerHTML = ""; return; }
      book.innerHTML = "";
      var head = document.createElement("div");
      head.className = "row";
      head.innerHTML = "<span>Записей в базе</span><b>" + BOOKINGS.length + "</b>";
      book.appendChild(head);
      BOOKINGS.slice(-3).reverse().forEach(function (row) {
        var line = document.createElement("div");
        line.className = "row";
        line.innerHTML = "<span>" + row.name + " · " + row.service + "</span>"
          + "<span class=\"st\">" + row.date.slice(8, 10) + "." + row.date.slice(5, 7)
          + " " + row.start + "</span>";
        book.appendChild(line);
      });
    }

    function say(text) {
      if (!text.trim()) { return; }
      bubble(text, "me");
      input.value = "";
      send.disabled = true;
      STATE.events = [];

      var typing = document.createElement("div");
      typing.className = "typing";
      typing.textContent = "Ирина печатает…";
      feed.appendChild(typing);
      feed.scrollTop = feed.scrollHeight;

      var replies;
      try {
        replies = handle(text);
      } catch (error) {
        replies = ["Внутренняя ошибка демонстрации: " + error.name];
      }

      window.setTimeout(function () {
        typing.remove();
        replies.forEach(function (reply, index) {
          window.setTimeout(function () { bubble(reply, "bot"); }, index * 350);
        });
        showEvents(STATE.events);
        showBookings();
        send.disabled = false;
        input.focus();
      }, 380);
    }

    form.addEventListener("submit", function (event) {
      event.preventDefault();
      say(input.value);
    });

    document.querySelectorAll("[data-say]").forEach(function (chip) {
      chip.addEventListener("click", function () {
        say(chip.getAttribute("data-say"));
      });
    });

    var restart = document.getElementById("restart");
    if (restart) {
      restart.addEventListener("click", function () {
        reset();
        feed.innerHTML = "";
        log.innerHTML = "";
        book.innerHTML = "";
        bubble(greeting(), "bot");
      });
    }

    bubble(greeting(), "bot");
  });

  /* Для самопроверки в консоли: window.IRINA_TEST() */
  window.IRINA_TEST = function (lines) {
    reset();
    var out = [];
    (lines || []).forEach(function (line) {
      out.push({ said: line, replies: handle(line), step: STATE.step });
    });
    return { log: out, bookings: BOOKINGS.slice(), events: STATE.events.slice() };
  };
})();
