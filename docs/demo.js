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
    + "сегодня завтра сейчас время удобно сделать хотелось бы нужно").split(" ");

  function words(text) {
    return norm(text).split(" ").filter(function (word) {
      return word.length > 1 && STOP.indexOf(word) === -1;
    });
  }

  function overlaps(aFrom, aTo, bFrom, bTo) {
    return aFrom < bTo && bFrom < aTo;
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

  /** Свободные окна: то же правило, что в боте. */
  function freeSlots(service, limit) {
    var now = new Date();
    var earliestToday = new Date(now.getTime() + MIN_LEAD_HOURS * 3600 * 1000);
    var result = [];
    var masters = mastersFor(service.category);

    for (var offset = 0; offset <= 20 && result.length < limit; offset += 1) {
      var day = new Date(now.getFullYear(), now.getMonth(), now.getDate() + offset);
      var dateKey = isoDate(day);
      var daySlots = [];

      masters.forEach(function (master) {
        var shift = shiftFor(day, master.name);
        if (!shift) { return; }
        var starts = validStarts(
          shift,
          busyFor(dateKey, master.name),
          service.duration,
          service.buffer,
          offset === 0 ? earliestToday : null,
          day
        );
        pickStarts(starts).forEach(function (begin) {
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
        return a.time === b.time ? (a.master < b.master ? -1 : 1) : (a.time < b.time ? -1 : 1);
      });
      result = result.concat(daySlots.slice(0, Math.max(1, limit - result.length)));
    }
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
      said: []          // слова клиента: имя и телефон берём только отсюда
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

  function offer(service) {
    var slots = freeSlots(service, 3);
    if (!slots.length) {
      event("find_slots", { service: service.service }, { ok: true, slots: 0 });
      return { slots: [], text: "На ближайшие дни свободных окон не видно: график на эти даты ещё не заполнен." };
    }
    event("find_slots", { service: service.service, limit: 3 }, { ok: true, slots: slots.length });

    var groups = [];
    slots.forEach(function (slot) {
      var day = new Date(slot.date + "T00:00:00");
      var caption = slot.weekday + " " + pad(day.getDate()) + "." + pad(day.getMonth() + 1);
      for (var i = 0; i < groups.length; i += 1) {
        if (groups[i].caption === caption) { groups[i].times.push(slot.time); return; }
      }
      groups.push({ caption: caption, times: [slot.time] });
    });

    var chunks = groups.map(function (group) {
      return group.caption + " в " + group.times.join(", ");
    });
    var when = chunks.length === 1 ? chunks[0]
      : chunks.slice(0, -1).join("; ") + " или " + chunks[chunks.length - 1];

    var masters = [];
    slots.forEach(function (slot) {
      if (masters.indexOf(slot.master) === -1) { masters.push(slot.master); }
    });
    var who = "";
    if (masters.length === 1) { who = ", мастер " + masters[0]; }
    else if (masters.length > 1) {
      who = ", мастера " + masters.slice(0, -1).join(", ") + " и " + masters[masters.length - 1];
    }

    return {
      slots: slots,
      text: "«" + service.service + "» — от " + money(service.price)
        + ". Есть " + when + who + ". Что удобнее?"
    };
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
      if (found.length === 1) {
        STATE.service = found[0];
        STATE.candidates = [];
        var plan = offer(found[0]);
        if (!plan.slots.length) { return [plan.text]; }
        STATE.slots = plan.slots;
        STATE.step = "wait_slot";
        return [plan.text];
      }
      if (found.length > 1) {
        STATE.candidates = found.slice(0, 4);
        return ["Уточните, пожалуйста: "
          + STATE.candidates.map(function (i) { return i.service; }).join(", ") + "?"];
      }
      return ["Подскажите, что хотите сделать: волосы, ногти, брови и ресницы "
        + "или лицо? Назову цену и свободное время."];
    }

    if (step === "wait_slot") {
      var slot = pickSlot(text);
      if (!slot) {
        return ["Не поняла, какое время Вы выбрали. Скажите, например, «пятница» "
          + "или «в 10:00» — и запишу."];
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
