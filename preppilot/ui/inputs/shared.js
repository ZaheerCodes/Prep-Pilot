const paths = {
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
  plus:"M4 12h16M12 4v16", minus:"M5 12h14", down:"m6 9 6 6 6-6",
  upload:"M12 15V3m-5 5 5-5 5 5M3 14v4q0 3 3 3h12q3 0 3-3v-4",
  eye:"M2 12Q12-4 22 12 12 28 2 12ZM15 12a3 3 0 1 1-6 0 3 3 0 1 1 6 0",
  bin:"M3 6h18M9 6V3h6v3M5 6l1 13q0 2 2 2h8q2 0 2-2l1-13M10 10v7m4-7v7",
  info:"M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0M12 8h.1M12 12v4",
  warn:"M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0M12 8v5m0 3h.1",
  file:"M4 3h10l6 6v12H4ZM14 3v6h6M8 13h8m-8 4h5",
  papers:"M7 3h13v15H7ZM3 7v14h13M11 8h6m-6 5h4",
};
const icon = name => `<svg aria-hidden="true" class="icon" viewBox="0 0 24 24"><path d="${paths[name]}"/></svg>`;
const landscape = `<svg aria-hidden="true" class="scenery" viewBox="0 0 1118 358" preserveAspectRatio="none"><use href="#landscape"/></svg>`;
const esc = value => String(value).replace(/[&<>"']/g, c => ({
  "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"
})[c]);
const count = (n, noun) => `${n} ${noun}${n === 1 ? "" : "s"}`;
function courseSymbol(name) {
  if (/\b(databases?|dbms|sql)\b/i.test(name)) return "db";
  if (/\b(networks?|networking)\b/i.test(name)) return "network";
  if (/\b(operating systems?|os|computer architecture|processors?)\b/i.test(name)) return "chip";
  return "book";
}

function updateDialog(data, busy) {
  const {changes, blockers, clear, failure} = data;
  const message = clear ? "Updating clears the schedule. Check-ins stay in Schedule History."
    : failure ? "Your current schedule is still active." : "Your current schedule stays active during review.";
  let body = changes.map(change => `<div class="change">
      <span class="task-icon ${change.icon}">${icon(change.icon)}</span>
      <div><strong>${esc(change.title)}</strong>
        <span>${change.before ? `${esc(change.before)}${icon("arrow")}<b>${esc(change.after)}</b>` : esc(change.after)}</span>
      </div>
    </div>`).join("");
  if (failure || blockers.length) {
    body = `<p class="warning" role="alert">${esc(failure || blockers.join(" "))}</p>` + body;
  }
  if (busy) {
    const message = busy === "discard" ? "Discarding changes…" : clear ? "Clearing schedule…" : "Updating and reviewing your schedule…";
    body = `<div class="busy" role="status">${icon("refresh")}${message}</div>`;
  }
  return `<dialog aria-labelledby="review-title">
    <div class="dialog-head mint">${landscape}
      <h2 id="review-title">Update Schedule</h2><p>${count(changes.length,"pending change")}</p>
      <button data-action="close" aria-label="Close dialog" autofocus ${busy ? "disabled" : ""}>${icon("missed")}</button>
    </div>
    <div class="change-list" tabindex="0">${body}</div>
    <footer><p>${message}</p><div>
      <button class="btn" data-decision="discard" ${busy ? "disabled" : ""}
        title="Restore the active schedule's inputs and keep your check-ins">Discard changes</button>
      <button class="btn primary" data-decision="apply" ${busy || blockers.length ? "disabled" : ""}>
        ${icon("refresh")}${clear ? "Clear schedule" : "Update Schedule"}</button>
    </div></footer>
  </dialog>`;
}


const tones = ["mint", "lilac", "gold"];
const stamp = name => `<svg class="stamp" aria-hidden="true" viewBox="-47 -45 94 90">
  <use href="#${courseSymbol(name)}-art"/><use href="#stars"/></svg>`;
const btn = (action, symbol, label, style="", attrs="") =>
  `<button type="button" class="btn ${style}" data-action="${action}" ${attrs}>${symbol ? icon(symbol) : ""}${esc(label)}</button>`;
const tool = (action, symbol, label, style="", attrs="") =>
  btn(action, symbol, "", "tool "+style, `aria-label="${esc(label)}" title="${esc(label)}" ${attrs}`);
const readOnly = `<span class="pill">${icon("lock")}Read only</span>`;

function pageHeader(data, title, controls) {
  const n = data.changes.length;
  return `<header><h1>${title}${n ? `<button class="update" data-action="review" aria-haspopup="dialog"
    title="Update Schedule" aria-label="Update Schedule, ${n} pending changes">
    ${icon("refresh")}<span>${n}</span></button>` : ""}</h1><div class="actions">${controls}</div></header>`;
}

function modal(title, subtitle, body, footer, tone="mint") {
  return `<dialog aria-label="${esc(title)}"><div class="dialog-head ${tone}">${landscape}
    <h2>${esc(title)}</h2><p>${esc(subtitle)}</p>${tool("close","missed","Close")}</div>
    <div class="modal-body">${body}</div><div class="modal-actions">${footer}</div></dialog>`;
}

function filePreview(item, title, subtitle, tone, issue, status, actions, note="") {
  const body = `<div class="file-info">${icon("file")}<strong title="${esc(item.name)}">${esc(item.name)}</strong>
      <span class="pill ${issue ? 'bad' : ''}">${icon(issue?"warn":"check")}${esc(status)}</span></div>
    ${item.text ? `<pre tabindex="0">${esc(item.text)}</pre>` :
      `<div class="no-text">${icon("lock")}No text could be read.</div>`}
    ${note ? `<p class="note">${esc(note)}</p>` : ""}`;
  const controls = issue && actions ? btn("reject","missed","Reject","danger") +
      btn("approve","check","Approve","primary",item.text ? "" : "disabled")
    : `${actions || "<span></span>"}${btn("close","check","Done","primary")}`;
  return modal(title,subtitle,body,controls,tone);
}

// Dialogs live in the top layer, including popovers anchored to individual cards.
function mount({parentElement, data, setTriggerValue}, page) {
  const root = parentElement.querySelector("#input-page");
  const controller = new AbortController();
  const listen = (node,type,handler,options={}) =>
    node.addEventListener(type,handler,{...options,signal:controller.signal});
  let pending = false, timer;
  const dialog = () => root.querySelector("dialog");
  function close() {
    const d = dialog();
    if (d) { d.close(); d.remove(); }
  }
  function show(html, anchor) {
    close();
    root.insertAdjacentHTML("beforeend",html);
    const d = dialog();
    listen(d,"cancel",e=>{ if (pending) e.preventDefault(); });
    d.addEventListener("close",()=>d.remove(),{once:true});
    d.showModal();
    if (anchor) {
      const a=anchor.getBoundingClientRect(), r=d.getBoundingClientRect();
      const top=a.bottom+10+r.height <= innerHeight-12 ? a.bottom+10 : a.top-r.height-10;
      d.style.top=Math.max(12,Math.min(innerHeight-r.height-12,top))+"px";
      d.style.left=Math.max(12,Math.min(innerWidth-r.width-12,a.left))+"px";
    }
  }
  function pop(anchor,title,html,style="") {
    show(`<dialog class="popover ${style}" aria-label="${esc(title)}">
        <div class="pop-title"><strong>${esc(title)}</strong>${tool("close","missed","Close")}</div>${html}</dialog>`,anchor);
  }
  function toast(message, error=false, undo=false) {
    clearTimeout(timer);
    root.querySelector(".toast")?.remove();
    root.insertAdjacentHTML("beforeend",`<div class="toast ${error?"warning":""}" role="${error?"alert":"status"}">
      ${icon(error?"warn":"check")}${esc(message)}
      ${undo ? btn("undo","","Undo","link") : ""}${tool("dismiss","missed","Dismiss")}</div>`);
    timer=setTimeout(()=>root.querySelector(".toast")?.remove(),error||undo ? 8500 : 4400);
  }
  function send(event, busy="") {
    if (pending || data.locked) return;
    pending=true;
    if (event.decision) show(updateDialog(data,event.decision));
    else {
      close();
      root.setAttribute("aria-busy","true");
      if (busy) toast(busy);
    }
    setTriggerValue("event",event);
  }
  function upload(anchor,title,action,extra={},multiple=false,remove=false) {
    const types=data.extensions;
    pop(anchor,title,`<div class="drop">${icon("upload")}<div><strong>Drop ${multiple?"files":"a file"} here</strong>
        <p>${types.map(s=>s.toUpperCase()).join(", ")}</p></div></div>
        <input hidden type="file" accept="${types.map(s=>"."+s).join(",")}" ${multiple?"multiple":""}>
        ${btn("browse","upload","Upload","primary")}
        ${remove ? btn("clearPapers","bin","Remove files","link danger") : ""}`,"upload");
    const d=dialog(), input=d.querySelector("input");
    async function collect(list) {
      const chosen=Array.from(list);
      if (!chosen.length || pending) return;
      if ((!multiple && chosen.length!==1) || chosen.some(f=>!types.includes(f.name.split(".").pop().toLowerCase()))) {
        d.querySelector(".drop p").textContent="Choose "+(multiple?"files":"one file")+" of the listed types.";
        return;
      }
      input.disabled=true;
      d.querySelector("[data-action=browse]").disabled=true;
      try {
        const files=await Promise.all(chosen.map(file=>new Promise((resolve,reject)=>{
          const reader=new FileReader();
          reader.onload=()=>resolve({name:file.name, content:reader.result.split(",")[1]});
          reader.onerror=reject;
          reader.readAsDataURL(file);
        })));
        if (d.isConnected) send({action,...extra,files}, "Reading "+title.toLowerCase()+"…");
      } catch { close(); toast("Could not read the selected file.",true); }
    }
    listen(input,"change",()=>collect(input.files));
    listen(d,"dragover",e=>e.preventDefault());
    listen(d,"drop",e=>{e.preventDefault();collect(e.dataTransfer.files);});
  }

  const api={root,data,listen,show,close,pop,dialog,toast,send,upload};
  const screen=page(api);
  listen(root,"click",event=>{
    if (pending) return;
    const target=event.target, d=dialog();
    if (d && target===d) {
      const r=d.getBoundingClientRect();
      if(event.clientX<r.left||event.clientX>r.right||event.clientY<r.top||event.clientY>r.bottom) close();
      return;
    }
    const el=target.closest("button");
    if (!el || el.disabled) return;
    const {action,decision}=el.dataset;
    if (decision) return send({decision});
    if (action==="close") return close();
    if (action==="dismiss") return el.closest(".toast").remove();
    if (action==="review") return show(updateDialog(data,null));
    if (action==="browse") return d.querySelector("input[type=file]").click();
    screen.click(action,el);
  });
  if (data.failure) show(updateDialog(data,null));
  if (data.error || data.notice) toast(data.error || data.notice,!!data.error,data.undo);
  return ()=>{controller.abort();clearTimeout(timer);close();};
}
