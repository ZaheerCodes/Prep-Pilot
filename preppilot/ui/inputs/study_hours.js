paths.moon="M14.6 3C8 1.6 2.5 7 3.2 13.3 4 23.4 18 24.2 21 14.8 15 18 9 10 14.6 3Z";
paths.undo="M3 6v6h6M3 12C9 4 20 6 21 17";

function availability(api) {
  const {root,data,send,pop,dialog,listen,close}=api;
  const start=dayNumber(data.start);
  const {locked}=data;
  const storage="preppilot:hours:"+data.draftKey;
  const version=JSON.stringify([data.version,data.start,data.hours,data.days]);
  const valid=h=>Number.isFinite(h)&&h>=0&&h<=24;
  const saved=data.days.map(row=>({day:dayNumber(row.day),hours:row.hours}));
  let hours=data.hours, rows=saved.map(row=>({...row})), required=false, highlight=null;
  const label=n=>count(n,"hour");
  const sorted=()=>rows.sort((a,b)=>a.day-b.day);
  const dirty=()=>hours!==data.hours || rows.length!==saved.length ||
    rows.some((r,i)=>r.day!==saved[i].day||r.hours!==saved[i].hours);
  const duplicates=i=>i>0 && rows[i-1].day===rows[i].day;

  // Keep unsaved edits through sidebar navigation without staging schedule changes.
  if (!locked) {
    try {
      const draft=JSON.parse(sessionStorage.getItem(storage));
      if (draft?.version===version && (draft.hours===null||valid(draft.hours)) &&
          draft.rows.every(r=>Number.isInteger(r.day)&&r.day>=start&&valid(r.hours))) {
        hours=draft.hours;
        rows=draft.rows;
      }
    } catch { /* Storage is optional in embedded browsers. */ }
  }
  function remember() {
    if (locked) return;
    try {
      if (dirty()) sessionStorage.setItem(storage,JSON.stringify({version,hours,rows}));
      else sessionStorage.removeItem(storage);
    } catch { /* The editor also works in memory. */ }
  }
  function steps(value,main=false) {
    const caption=value===null?"Enter hours":value===0&&!main?"Day off":label(value);
    if (locked) return `<strong>${value===null?"Not set":caption}</strong>`;
    const title=main?"Usual hours per day":"Custom hours";
    const less=tool("less","minus","Reduce by half an hour","",value?"":"disabled");
    const more=tool("more","plus","Add half an hour","",value===24?"disabled":"");
    const text=btn("amount",!main&&value===0?"moon":"",caption,
      "amount"+(value===null?" unset":""),`aria-label="${title}, ${caption}"`);
    return main ? text+less+more : less+text+more;
  }
  function dayRow(row,i) {
    const {day,hours:h}=row;
    const stamp=`<span class="day-stamp"><b>${format(day,{month:"short"})}</b>${padDay(day)}</span>`;
    const details=`${stamp}<span><strong>${weekday(day)}</strong><small>${dateLabel(day)}</small></span>`;
    const dateControl=locked ? `<div class="when">${details}</div>` :
      `<button class="when" data-action="changeDay">${details}${icon("down")}</button>`;
    return `<article data-row="${i}" class="override ${h===0?"off":"custom"} ${duplicates(i)?"invalid":row===highlight?"added":""}">
      ${dateControl}<div class="stepper">${steps(h)}</div>
      ${locked?"":tool("remove","bin","Remove custom hours for "+dateLabel(day),"link danger")}</article>`;
  }
  const empty=`<div class="no-days">
    <svg aria-hidden="true" viewBox="0 0 260 166"><use href="#rest-day"/></svg>
    <h3>No custom days yet</h3><p>${locked?"Every date uses the usual study hours.":"Add a date to change your hours or take a day off."}</p></div>`;
  root.innerHTML=`<div class="page-title"></div>
    <section class="hero lilac">
      <svg class="scenery" aria-hidden="true" viewBox="0 0 1118 358" preserveAspectRatio="none">
        <use href="#landscape"/><use href="#night"/>
      </svg>
      <div class="hero-content"><div class="hero-kicker">${icon("clock")}Usual hours per day</div>
        <div class="usual"></div><p class="hint" aria-live="polite"></p></div>
    </section>
    <div class="lower"><section><div class="section-head"><h2>Custom days</h2>
      ${locked?"":btn("add","plus","Add day")}</div>
      <div class="overrides"></div></section>
      <aside class="month-panel" aria-label="Study hours calendar"></aside></div>`;
  const initial=rows[0]?.day??start;
  let viewed=initial;
  const calendar=monthPanel(api,initial,day=>{
    const r=rows.find(item=>item.day===day);
    if(!r) return null;
    return {style:r.hours===0?"off":"custom",title:dateLabel(day)+" · "+(r.hours?label(r.hours):"Day off"),
      html:`${date(day).getUTCDate()}<small>${r.hours?r.hours+"h":"Off"}</small>`};
  },month=>{
    viewed=month;
    return '<strong class="custom">Custom hours</strong><strong class="off">Day off</strong>';
  },(day,anchor)=>{
    if(day<start) return;
    const row=rows.find(item=>item.day===day);
    if(row) return editAmount(anchor,row);
    add(day);
  });
  function render(day=viewed) {
    sorted();
    remember();
    const controls=(dirty()?btn("reset","undo","Reset","link"):"")+btn("save","check","Save availability","primary");
    root.querySelector(".page-title").innerHTML=pageHeader(data,"Study Hours",locked?readOnly:controls);
    const usual=root.querySelector(".usual");
    usual.classList.toggle("invalid",required);
    usual.innerHTML=steps(hours,true);
    root.querySelector(".hint").innerHTML=required ?
      `<span class="error">${icon("warn")}Enter your usual study hours.</span>` :
      "Applies every day unless you set custom hours below.";
    const duplicate=rows.some((_,i)=>duplicates(i));
    const note=duplicate ? "Choose a different date. Each date can appear only once." :
      "Set 0 hours for a day off. Remove a date to use your usual hours.";
    root.querySelector(".overrides").innerHTML=rows.length ?
      rows.map(dayRow).join("")+(locked?"":`<p class="note ${duplicate?"error":""}" aria-live="polite">
        ${icon(duplicate?"warn":"info")}${note}</p>`) : empty;
    calendar(day);
  }
  function add(day) {
    highlight={day,hours:0};
    rows.push(highlight);
    render(day);
    root.querySelector(".added")?.scrollIntoView({block:"nearest"});
  }
  function change(value,row) {
    if(row) row.hours=value;
    else {hours=value;required=false;}
    highlight=null;
    render(row?.day);
  }
  function editAmount(anchor,row) {
    const value=row?row.hours:hours;
    pop(anchor,row?dateLabel(row.day):"Usual hours per day",
      `<div class="hour-input"><input type="number" min="0" max="24" step="any" aria-label="Hours"
        value="${value??""}" inputmode="decimal"><span>hours</span></div>
      <div class="row"><span class="note" role="status">0 to 24 hours</span>${btn("done","check","Done","primary")}</div>`,
      "hour-picker");
    const d=dialog(), field=d.querySelector("input");
    field.focus();field.select();
    function done() {
      if (!valid(field.valueAsNumber)) {
        d.querySelector(".note").textContent="Enter 0 to 24 hours.";
        d.querySelector(".note").classList.add("error");
        field.focus();
        return;
      }
      const amount=field.valueAsNumber;
      close();change(amount,row);
    }
    listen(field,"keydown",e=>{if(e.key==="Enter") done();});
    listen(d.querySelector("[data-action=done]"),"click",done);
  }

  render();
  return {click(action,el) {
    if (locked) return;
    const index=el.closest("article")?.dataset.row;
    const row=rows[index];
    switch(action) {
      case "reset":
        rows=saved.map(item=>({...item}));
        hours=data.hours;required=false;highlight=null;
        return render(rows[0]?.day??start);
      case "amount":return editAmount(el,row);
      case "more": case "less": {
        const amount=(row?row.hours:hours)??0;
        change(Math.min(24,Math.max(0,+(amount+(action==="more" ? 0.5 : -0.5)).toFixed(10))),row);
        const parent=row?root.querySelector(`[data-row="${index}"]`):root.querySelector(".usual");
        parent.querySelector(`[data-action="${action}"]:enabled`)?.focus({preventScroll:true});
        return;
      }
      case "add": {
        const used=new Set(rows.map(r=>r.day));
        let day=start;
        while(used.has(day)) day++;
        return add(day);
      }
      case "changeDay":
        return pickDate(api,el,row.day,day=>{row.day=day;highlight=row;render(day);},start);
      case "remove":
        rows.splice(Number(index),1);highlight=null;
        return render(row.day);
      case "save":
        required=hours===null;
        if (required||rows.some((_,i)=>duplicates(i))) {
          render();
          root.querySelector(".invalid")?.scrollIntoView({block:"nearest"});
          return;
        }
        return send({action:"save",hours,days:rows.map(r=>({day:iso(r.day),hours:r.hours}))});
    }
  }};
}
export default function(context) { return mount(context,availability); }
