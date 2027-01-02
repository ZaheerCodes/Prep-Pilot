// Navigation is local. Streamlit receives only decisions about saved data.
const paths = {
  warning: "M10.3 4.2a2 2 0 0 1 3.4 0l8 14A2 2 0 0 1 20 21H4a2 2 0 0 1-1.7-2.8zM12 9v5m0 3v.1",
  day: "M6 5h12q3 0 3 3v10q0 3-3 3H6q-3 0-3-3V8q0-3 3-3ZM3 10h18M8 3v4m8-4v4m-6 8 1.6 1.6 3-3",
  calendar: "M6 5h12q3 0 3 3v10q0 3-3 3H6q-3 0-3-3V8q0-3 3-3ZM3 10h18M8 3v4m8-4v4M8 14h.2M12 14h.2M16 14h.2M8 17h.2M12 17h.2",
  list: "M4 6h.4M4 12h.4M4 18h.4M9 6h11M9 12h11M9 18h11",
  book: "M12 6Q8 3 2.5 4.6V19Q8 17 12 20Q16 17 21.5 19V4.6Q16 3 12 6V20",
  clock: "M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0ZM12 6.5V12l4 2",
  refresh: "M3 5v5h5M3.5 9A9 9 0 0 1 20 9M21 19v-5h-5M20.5 15A9 9 0 0 1 4 15",
  check: "M5 12.5 9.5 17 19.5 7",
  missed: "m6 6 12 12M18 6 6 18",
  right: "m9 6 6 6-6 6",
  left: "m15 6-6 6 6 6",
  arrow: "M4 12h16M13 5l7 7-7 7",
  lock: "M7 10h10q2 0 2 2v7q0 2-2 2H7q-2 0-2-2v-7q0-2 2-2ZM7.5 10V7a4.5 4.5 0 1 1 9 0v3M12 14v3",
  flag: "M5 21V4c5-4 9 4 15 0v10c-6 4-10-4-15 0",
  practice: "M4 16 16.6 3.4C19 1 23 5 20.6 7.4L8 20l-5 1zM14 6l4 4M5 15.5l3.5 3.5",
  chip: "M7 5h10q2 0 2 2v10q0 2-2 2H7q-2 0-2-2V7q0-2 2-2ZM9 9h6v6H9ZM8 2v3m4-3v3m4-3v3M8 19v3m4-3v3m4-3v3M2 8h3m-3 4h3m-3 4h3M19 8h3m-3 4h3m-3 4h3",
  db: "M20 6a8 3 0 1 1-16 0 8 3 0 1 1 16 0ZM4 6v12a8 3 0 0 0 16 0V6M4 12a8 3 0 0 0 16 0",
  network: "M15 5a3 3 0 1 1-6 0 3 3 0 1 1 6 0ZM8 18a3 3 0 1 1-6 0 3 3 0 1 1 6 0ZM22 18a3 3 0 1 1-6 0 3 3 0 1 1 6 0ZM10 7l-4 8m8-8 4 8M8 18h8",
};
const icon = name => `<svg aria-hidden="true" class="icon" viewBox="0 0 24 24"><path d="${paths[name]}"/></svg>`;
const landscape = `<svg aria-hidden="true" class="scenery" viewBox="0 0 1118 358" preserveAspectRatio="none"><use href="#landscape"/></svg>`;
const esc = value => String(value).replace(/[&<>"']/g, c => ({
  "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"
})[c]);
const count = (n, noun) => `${n} ${noun}${n === 1 ? "" : "s"}`;
const total = rows => rows.reduce((n, r) => n + r.minutes, 0);

function duration(minutes, full = false) {
  if (minutes > 0 && minutes < 1) return "< 1 min";
  const value = Math.round(minutes);
  const h = Math.floor(value / 60), m = value % 60;
  if (full && h && !m) return count(h, "hour");
  if (full && !h) return count(m, "minute");
  return [h && h + " hr", m && m + " min"].filter(Boolean).join(" ") || "0 min";
}

// Use day numbers for arithmetic so a local time zone cannot move an exam.
const dayNumber = iso => Date.parse(iso + "T00:00:00Z") / 86400000;
const date = n => new Date(n * 86400000);
const monday = n => n - (date(n).getUTCDay() + 6) % 7;
const format = (n, options) => date(n).toLocaleDateString("en-GB", { timeZone: "UTC", ...options });
const shortDate = n => format(n, { day: "numeric", month: "short" });
const longDate = n => format(n, { day: "numeric", month: "long" });
const weekday = n => format(n, { weekday: "long" });
const fullDate = n => shortDate(n) + " " + date(n).getUTCFullYear();
const weekRange = start => (date(start).getUTCMonth() === date(start + 6).getUTCMonth()
  ? date(start).getUTCDate() : shortDate(start)) + " - " + shortDate(start + 6);

function group(items, key) {
  const map = new Map();
  for (const row of items) {
    if (!map.has(row[key])) map.set(row[key], []);
    map.get(row[key]).push(row);
  }
  return map;
}

function courseSymbol(name) {
  if (/\b(databases?|dbms|sql)\b/i.test(name)) return "db";
  if (/\b(networks?|networking)\b/i.test(name)) return "network";
  if (/\b(operating systems?|os|computer architecture|processors?)\b/i.test(name)) return "chip";
  return "book";
}

function calendar(data) {
  const exams = data.exams.map((e, index) => ({
    ...e, day: dayNumber(e.day), tone: ["mint", "lilac", "gold"][index % 3],
    symbol: courseSymbol(e.name),
  }));
  const courses = new Map(exams.map(e => [e.name, e]));
  const sessions = data.sessions.map(row => ({
    ...row, day: dayNumber(row.day), subject: courses.get(row.course),
    series: JSON.stringify([row.kind, row.course, row.title]),
  })).sort((a, b) => a.day - b.day);
  for (const parts of group(sessions, "series").values()) {
    parts.forEach((s, i) => { s.part = i + 1; s.parts = parts.length; });
  }
  const studies = group(sessions, "day"), tests = group(exams, "day");
  const dates = [...new Set([...studies.keys(), ...tests.keys()])].sort((a, b) => a - b);
  const today = dayNumber(data.today);
  const first = dates[0] ?? today, last = dates.at(-1) ?? today;
  // Recorded examples open at their own start date, with no editable check-ins.
  const anchor = monday(data.readOnly ? first : today);
  const weeks = [];
  for (let day = monday(first); day <= monday(last); day += 7) {
    if (day !== anchor) weeks.push(day);
  }
  const next = weeks.findIndex(day => day > anchor);
  const firstPage = next >= 0 ? next : Math.max(0, weeks.length - 1);
  const on = day => ({day, rows: studies.get(day) || [], exams: tests.get(day) || []});
  return { sessions, exams, dates, studies, today, first, last, anchor, weeks, firstPage, on };
}

function tagFor(rows) {
  const names = [...new Set(rows.map(s => s.course))];
  return names.length === 1 ? names[0] : count(names.length, "course");
}

function summary(rows, preview = false) {
  const s = rows[0];
  const result = { title: s.title, subtitle: s.course };
  const kinds = new Set(rows.map(r => r.kind));
  if (rows.length > 1) {
    const subject = tagFor(rows);
    if (kinds.size === 1 && s.kind === "revision") {
      result.title = preview ? `Revise ${count(rows.length, "topic")}` : "Revise " + subject;
      if (!preview) {
        result.subtitle = count(rows.length, "topic");
        if (rows.every(r => r.minutes === s.minutes)) result.subtitle += ", " + duration(s.minutes) + " each";
      } else result.subtitle = subject;
    } else {
      result.title = kinds.has("practice") && kinds.has("revision") && !kinds.has("study")
        ? "Practice & revision" : count(rows.length, "session");
      result.subtitle = subject + (result.title === "Practice & revision" ? " · " + count(rows.length, "session") : "");
    }
  } else if (s.kind === "practice") result.title = "Past paper practice";
  else if (s.kind === "revision") result.title = "Revise " + s.title;
  else {
    if (s.parts > 1) result.subtitle += `   ·   Part ${s.part} of ${s.parts}`;
    if (preview) result.title = (s.part === 1 ? "Study " : s.part === s.parts ? "Finish " : "Continue ") + s.title;
  }
  return result;
}

function dateTile(day) {
  return `<span class="tile"><span>${weekday(day).slice(0,3)}</span><strong>${date(day).getUTCDate()}</strong></span>`;
}

function checkButtons(row, small = false) {
  return `<div class="checkin ${small ? 'compact' : ''}">
    ${["Studied", "Not studied"].map((value, i) => {
      const active = value === row.status;
      const label = !i && !small && !active ? "Mark as studied" : value;
      return `<button class="btn ${!i && row.status !== 'Not studied' ? 'primary' : ''} ${i && active ? 'negative' : ''}"
        data-check="${row.id}" data-status="${value}" aria-pressed="${active}"
        aria-label="${label} · ${esc(row.title)} · ${esc(row.course)}" ${active ? 'disabled' : ''}>
        ${icon(i ? 'missed' : 'check')}${label}</button>`;
    }).join("")}
  </div>`;
}

function reportPage(data, details) {
  const r = data.report;
  const failed = r.failed;
  const title = failed ? (data.empty ? "Schedule failed" : "Update failed") : "Schedule issues";
  const subtitle = details ? "Details" : count(r.details.length, failed ? "failure" : "compromise");
  const item = (symbol, label, value) => `<div class="change">
    <span class="task-icon ${symbol}">${icon(symbol)}</span>
    <div><strong>${esc(label)}</strong><span>${esc(value)}</span></div></div>`;
  let body;
  if (details) {
    body = `<ol class="report-list">${r.details.map(message => `<li>${esc(message)}</li>`).join("")}</ol>`;
  } else if (failed) {
    body = item("warning", data.empty ? "No schedule created" : "Changes could not be applied",
      r.details[0]) + (r.attempts ? item("refresh", "Scheduling attempts", r.attempts) : "");
  } else {
    const reduction = r.requested ? 100 * (1 - r.allocated / r.requested) : 0;
    const diff = Math.abs(reduction) < .001 ? "" :
      ` \u00b7 ${Number(Math.abs(reduction).toFixed(1))}% ${reduction > 0 ? "less" : "more"}`;
    body = item("clock", "Study time", `${duration(r.allocated*60)} of ${duration(r.requested*60)}${diff}`)
      + item("book", "Topics", `${r.full} fully covered \u00b7 ${r.included-r.full} partial \u00b7 ${r.topics-r.included} omitted`)
      + item("calendar", "Revision sessions", `${r.revisions} of ${2*r.topics} planned`)
      + item("practice", "Past-paper practice", `${r.practice} of ${count(r.courses,"course")}`);
  }
  return `<div class="dialog-head mint">${landscape}
    <h2 id="report-title">${title}</h2><p>${subtitle}</p>
    <button data-action="close" aria-label="Close dialog" autofocus>${icon("missed")}</button>
    </div><div tabindex="0" class="change-list">${body}</div>
    <footer><p>${failed ? (data.empty ? "Check your inputs or try again." : "Your current schedule is still active.")
      : "You can still use this schedule."}</p><div>
      <button class="btn ${failed ? "" : "primary"}" data-action="${details ? "summary" : "details"}">
        ${details ? icon("left")+"Back" : "Details"+icon("right")}</button>
      ${failed ? `<button class="btn primary" data-decision="${data.empty ? "retry" : "apply"}">
        ${icon("refresh")}Try again</button>` : ""}
    </div></footer>`;
}

function header(cal, view, data) {
  const { first, last, today } = cal;
  const n = data.changes.length;
  const refreshing = n ? `<button class="update" data-action="review" aria-haspopup="dialog"
    aria-label="Update Schedule, ${count(n,'pending change')}" title="Update Schedule">
    ${icon("refresh")}<span>${n}</span></button>` : "";
  const day = view.day;
  const dateControl = view.all
    ? `<span class="range">${fullDate(first)} - ${fullDate(last)}</span>`
    : `<div class="date-picker">
        ${day !== today && !data.readOnly ? '<button class="today" data-action="today">Today</button>' : ""}
        <button data-step="-1" aria-label="Previous day" ${day <= first ? 'disabled' : ''}>${icon('left')}</button>
        <span aria-live="polite">${day === today ? 'Today' : weekday(day)}, ${longDate(day)}</span>
        <button data-step="1" aria-label="Next day" ${day >= last ? 'disabled' : ''}>${icon('right')}</button>
      </div>`;
  const report = data.report ? `<button class="report-button ${data.report.failed ? "failed" : ""}"
    data-action="report" aria-haspopup="dialog">${icon("warning")}${data.report.failed ? "Failed" : "Issues"}</button>` : "";
  return `<header><h1>Schedule${refreshing}</h1>
    ${data.empty ? report : `<div class="controls">${report}${dateControl}
      <div class="switch" role="group" aria-label="Schedule view">
        <button data-action="day" aria-pressed="${!view.all}">${icon("day")}Day</button>
        <button data-action="all" aria-pressed="${view.all}">${icon("list")}All days</button>
      </div></div>`}
  </header>`;
}


function hero({day, rows, exams}, today, readOnly) {
  const single = rows.length === 1 && !exams.length;
  const first = rows[0];
  const subject = first?.subject;
  const kinds = new Set(rows.map(r => r.kind));
  let tone = subject?.tone || "mint", symbol = subject?.symbol || "calendar";
  let title, label, time, info, type = "book", foot = "";
  if (exams.length) {
    symbol = "flag";
    tone = "gold";
    label = "Exam day";
    title = exams.length === 1 ? exams[0].name : count(exams.length, "exam");
    time = exams.length === 1 ? exams[0].time || "Time to be confirmed" : longDate(day);
    info = rows.length ? count(rows.length, "session") + " · " + duration(total(rows)) : "No study sessions";
    type = "day";
    foot = weekday(day) + ", " + longDate(day) + " " + date(day).getUTCFullYear();
  } else if (!rows.length) {
    title = "A free day";
    label = weekday(day) + ", " + longDate(day);
    info = "No study sessions or exams";
    type = "day";
  } else {
    label = tagFor(rows);
    time = duration(total(rows), true);
    title = first.title;
    if (!single) {
      type = "list";
      info = count(rows.length, "session");
      title = kinds.size === 1 && kinds.has("revision") ? "Topic revision"
        : kinds.size === 2 && kinds.has("practice") && kinds.has("revision") ? "Practice & revision"
        : day === today ? "Today's sessions" : "Study sessions";
      if (label !== first.course) symbol = "book";
    } else {
      type = {study: "book", practice: "practice", revision: "refresh"}[first.kind];
      info = {study: "Study session", practice: "Practice session", revision: "Revision"}[first.kind];
      if (first.parts > 1) info += ` ${first.part} of ${first.parts}`;
    }
    if (readOnly) foot = "Read-only schedule";
    else if (day > today) foot = icon("lock") + "Check-ins open on " + longDate(day) + ".";
    else if (single) foot = checkButtons(first);
    else foot = count(rows.filter(r => r.status).length, "check-in") + " recorded";
  }
  return `<section class="hero ${tone}">
    ${landscape}
    <div class="hero-content">
      <div class="course">${icon(symbol)}${esc(label)}</div>
      <h2 class="${title.length > 20 ? "long" : ""}">${esc(title)}</h2>
      <div class="meta">${time ? `<strong>${icon("clock")}${esc(time)}</strong><i></i>` : ""}
        <span>${icon(type)}${esc(info)}</span></div>
      ${foot ? `<div class="foot">${foot}</div>` : ""}
    </div>
  </section>`;
}

function examTickets(exams, view) {
  // Keep the selected day's exams in view, without dropping earlier or later ones.
  const upcoming = exams.findIndex(e => e.day >= view.day);
  const start = Math.min(upcoming < 0 ? exams.length : upcoming, Math.max(0, exams.length - 2));
  const sameDay = exams.filter(e => e.day === view.day).length;
  const visible = view.expanded ? exams : exams.slice(start, start + Math.max(2, sameDay));
  const more = exams.length > 2 ? `<button class="more" data-action="exams" aria-expanded="${view.expanded}">
      ${view.expanded ? "Show fewer" : `All ${exams.length} exams`}${icon('arrow')}</button>` : "";
  return `<section><div class="section-title"><h2>Exam dates</h2>${more}</div>
    <div class="tickets">${visible.map(e => `<button class="ticket ${e.tone}" data-day="${e.day}">
      <span class="stub"><span>${format(e.day, {month:"short"})}</span>
        <strong>${String(date(e.day).getUTCDate()).padStart(2,"0")}</strong></span>
      <span class="ticket-body">
        <span>${weekday(e.day)}</span><strong>${esc(e.name)}</strong>
        <span>${icon("clock")}${esc(e.time || "Time to be confirmed")}</span>
      </span>
      <svg aria-hidden="true" viewBox="-47 -45 94 90"><use href="#${e.symbol}-art"/><use href="#stars"/></svg>
    </button>`).join("")}</div>
  </section>`;
}

function dayRow(entry, today, preview = false) {
  const { day, rows, exams } = entry;
  const subject = exams[0] || rows[0]?.subject;
  const exam = exams.length > 0;
  const active = day === today;
  if (!subject) return `<div class="entry free ${active ? "current" : ""}">${dateTile(day)}No sessions</div>`;
  const compactExam = exam && !preview;
  const summaryData = exam ? {
    title: exams.length > 1 ? count(exams.length,"exam") : subject.name + (preview ? " exam" : ""),
    subtitle: (preview ? "Exam day" : "Exam") + (rows.length ? " · " + count(rows.length, "session") + " · " + duration(total(rows)) : "")
  } : summary(rows, preview);
  let status = "";
  if (rows.some(r => r.status === "Not studied")) status = "Not studied";
  else if (rows.length && rows.every(r => r.status === "Studied")) status = "Studied";
  else if (rows.some(r => r.status)) status = "In progress";
  const details = summaryData.subtitle + (preview && !(rows.length === 1 && rows[0].parts > 1) ? "   ·   " + shortDate(day) : "");
  const trailing = exam ? (exams.length === 1 ? subject.time || "Time TBD" : "Details") : duration(total(rows));
  return `<button class="entry ${subject.tone} ${compactExam ? 'exam' : ''} ${active ? 'current' : ''}"
      data-day="${day}" aria-label="${fullDate(day)}, ${esc(summaryData.title)}, ${esc(details)}, ${esc(trailing)} ${status}">
    ${dateTile(day)}
    <span class="entry-main">
      <span class="entry-title">${esc(summaryData.title)}${active ? '<em>Today</em>' : ''}</span>
      <span class="entry-details">${icon(exam ? "flag" : subject.symbol)}${esc(details)}</span>
      ${status ? `<span class="progress ${status === 'Not studied' ? 'missed' : ''}">${status}</span>` : ""}
    </span>
    <span class="duration">${esc(trailing)}</span>${icon("right")}
  </button>`;
}

function sessionList(entry, today, readOnly) {
  const courses = group(entry.rows, "course");
  return [...courses].map(([name, rows]) => {
    const caption = courses.size > 1 || entry.exams.length ? `<h3>${esc(name)}</h3>` : "";
    return caption + rows.map(r => {
      const label = r.kind === "revision" && r.parts === 2
        ? r.part === 1 ? "First revision" : "Final revision"
        : r.kind[0].toUpperCase() + r.kind.slice(1) + (r.parts > 1 ? ` ${r.part} of ${r.parts}` : "");
      const symbol = {study:"book", revision:"refresh", practice:"practice"}[r.kind];
      return `<div class="session">
        <span class="task-icon ${r.kind}">${icon(symbol)}</span>
        <div class="entry-main"><strong>${esc(r.title)}</strong><span>${label}</span></div>
        <span class="duration">${duration(r.minutes)}</span>
        ${!readOnly && entry.day <= today ? checkButtons(r, true) : ""}
      </div>`;
    }).join("");
  }).join("");
}

function dayView(cal, view, readOnly) {
  const current = cal.on(view.day);
  const {day, rows, exams} = current;
  let heading, content;
  if (rows.length > 1 || (exams.length && rows.length)) {
    heading = "Sessions for " + longDate(day);
    content = sessionList(current, cal.today, readOnly);
  } else {
    let entries;
    if (exams.length) {
      heading = "Before the exam";
      const names = new Set(exams.map(e => e.name));
      entries = cal.dates.filter(d => d < day).map(d => ({
        day:d, exams:[], rows:cal.on(d).rows.filter(s => names.has(s.course))
      })).filter(e => e.rows.length).slice(-3);
    } else {
      heading = "Up next";
      entries = cal.dates.filter(d => d > day).slice(0,3).map(cal.on);
      if (!entries.length) {
        heading = "Recent days";
        entries = cal.dates.filter(d => d < day).slice(-3).map(cal.on);
      }
    }
    content = `<div class="preview">${entries.map(e => dayRow(e, cal.today, true)).join("") ||
      "<p>There are no other sessions for these dates.</p>"}</div>`;
  }
  return `${hero(current, cal.today, readOnly)}
    <div class="below">
      <section>
        <div class="section-title"><h2>${heading}</h2>
          <button class="more" data-action="all">View all days${icon("arrow")}</button>
        </div>
        ${content}
      </section>
      ${examTickets(cal.exams, view)}
    </div>`;
}


function timeSummary(cal) {
  const types = ["study","revision","practice"].map(kind => ({
    kind, minutes:total(cal.sessions.filter(s => s.kind === kind))
  }));
  return `<section class="summary">
    <div><strong>${duration(total(cal.sessions))}</strong>
      <span>${count(cal.sessions.length,"session")} across ${count(cal.studies.size,"study day")}</span>
    </div>
    <div class="breakdown">
      <div class="bar" aria-hidden="true">${types.filter(t => t.minutes).map(t =>
        `<span class="${t.kind}" style="flex:${t.minutes}"></span>`).join("")}</div>
      <div class="legend">${types.map(t => `<span class="${t.kind}">${t.kind[0].toUpperCase()+t.kind.slice(1)}
        <strong>${duration(t.minutes)}</strong></span>`).join("")}</div>
    </div></section>`;
}

function week(cal, page = null) {
  const fixed = page === null;
  const start = fixed ? cal.anchor : cal.weeks[page] ?? cal.anchor + 7;
  const offset = (start - cal.anchor) / 7;
  let title;
  if (fixed) title = cal.anchor === monday(cal.today) ? "This week" : "First week";
  else if (offset === 1) title = "Next week";
  else if (offset === -1) title = "Last week";
  else if (offset < 0) title = -offset + " weeks ago";
  else title = offset === 2 ? "In two weeks" : "In " + offset + " weeks";
  const pager = !fixed && cal.weeks.length > 1;
  const nav = pager ? `<span class="week-count">${page+1} of ${cal.weeks.length}</span>
    <div class="pager">
      <button data-page="-1" aria-label="Previous week" ${!page ? "disabled" : ""}>${icon("left")}</button>
      <span aria-live="polite">${weekRange(start)}</span>
      <button data-page="1" aria-label="Next week" ${page === cal.weeks.length-1 ? "disabled" : ""}>${icon("right")}</button>
    </div>` : `<span>${weekRange(start)}</span>`;
  return `<div class="week-heading"><h2>${title}</h2>${nav}</div>
    <div class="timeline">${Array.from({length:7}, (_, i) => dayRow(cal.on(start + i),cal.today)).join("")}</div>`;
}

function allDays(cal, view) {
  return `${timeSummary(cal)}<div class="weeks"><section>${week(cal)}</section>
    <section class="other-week">${week(cal,view.page)}</section></div>`;
}

export default function({parentElement, data, setTriggerValue}) {
  const root = parentElement.querySelector("#schedule");
  const cal = calendar(data);
  const host = parentElement.host || parentElement;
  // A check-in rerenders this component. Keep the selected date, not a copy of the schedule.
  if (host.scheduleView?.key !== data.key) {
    host.scheduleView = { key: data.key, all: data.overview || (data.readOnly && !data.empty),
      day: data.readOnly ? cal.first : cal.today, page: cal.firstPage, expanded: false };
  }
  const view = host.scheduleView;
  if (data.checkedDay) {
    view.day = dayNumber(data.checkedDay);
    view.all = false;
  }
  view.page = Math.min(view.page, Math.max(0, cal.weeks.length - 1));
  let busy = data.busy;

  function render() {
    const body = data.empty
      ? `<section class="empty"><div class="mint">${landscape}</div>
          <h2>No active schedule</h2><p>${esc(data.empty)}</p></section>`
      : view.all ? allDays(cal, view) : dayView(cal, view, data.readOnly);
    root.innerHTML = header(cal, view, data) + body;
  }

  function showDialog(report = false, failure = "") {
    const markup = report
      ? `<dialog class="schedule-report ${data.report.failed ? "failed" : ""}" aria-labelledby="report-title">${reportPage(data, false)}</dialog>`
      : updateDialog(data, busy, failure);
    root.insertAdjacentHTML("beforeend", markup);
    const dialog = root.lastElementChild;
    dialog.addEventListener("cancel", e => { if (busy) e.preventDefault(); });
    dialog.addEventListener("close", () => dialog.remove(), {once:true});
    dialog.showModal();
  }

  function onClick(event) {
    const target = event.target;
    const dialog = root.querySelector("dialog[open]");
    if (busy) return;
    if (dialog && target === dialog) {
      const r = dialog.getBoundingClientRect();
      if (event.clientX < r.left || event.clientX > r.right || event.clientY < r.top || event.clientY > r.bottom) dialog.close();
      return;
    }
    const button = target.closest("button");
    if (!button || button.disabled) return;
    const {action, step, day, check, status, page, decision} = button.dataset;
    if (action === "report") return showDialog(true);
    if (action === "summary" || action === "details") {
      dialog.innerHTML = reportPage(data, action === "details");
      dialog.querySelector("footer [data-action]").focus({preventScroll:true});
      return;
    }
    if (action === "review") return showDialog();
    if (action === "close") return dialog.close();
    if (decision) {
      busy = decision;
      dialog.remove();
      if (decision !== "retry") showDialog();
      setTriggerValue("decision", decision);
      return;
    }
    if (check !== undefined) {
      for (const btn of root.querySelectorAll("[data-check]")) btn.disabled = true;
      setTriggerValue("checkin", {id:Number(check), status});
      return;
    }
    if (page) {
      view.page += Number(page);
      const other = root.querySelector(".other-week");
      other.innerHTML = week(cal, view.page);
      const next = other.querySelector(`[data-page="${page}"]`);
      (next.disabled ? other.querySelector("button:enabled") : next).focus({preventScroll:true});
      return;
    }
    if (action === "exams") view.expanded = !view.expanded;
    else if (action === "all") view.all = true;
    else {
      view.all = false;
      if (action === "today") view.day = cal.today;
      if (day !== undefined) view.day = Number(day);
      if (step) {
        const newDay = view.day + Number(step);
        view.day = Math.min(cal.last, Math.max(cal.first, newDay));
      }
      const selectedPage = cal.weeks.indexOf(monday(view.day));
      if (selectedPage >= 0) view.page = selectedPage;
    }
    render();
    const focus = step ? root.querySelector(`[data-step="${step}"]:enabled`)
      : root.querySelector(action === "exams" ? '[data-action="exams"]' : '.switch [aria-pressed="true"]');
    focus?.focus({preventScroll:true});
    if (action !== "exams" && root.getBoundingClientRect().top < 0) {
      root.scrollIntoView({block:"start"});
    }
  }

  render();
  if ((busy || (data.failure && !data.report)) && data.changes.length) showDialog(false, data.failure);
  if (data.error || data.notice) {
    root.insertAdjacentHTML("beforeend", `<div class="toast ${data.error ? "warning" : ""}"
      role="status">${esc(data.error || data.notice)}</div>`);
  }
  // A check-in reuses the same root. Replace the previous view's handler.
  root.onclick = onClick;
  return () => { root.onclick = null; };
}
