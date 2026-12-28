// Use day numbers for arithmetic so a local time zone cannot move an exam.
const dayNumber = iso => Date.parse(iso + "T00:00:00Z") / 86400000;
const date = n => new Date(n * 86400000);
const monday = n => n - (date(n).getUTCDay() + 6) % 7;
const format = (n, options) => date(n).toLocaleDateString("en-GB", { timeZone: "UTC", ...options });
const shortDate = n => format(n, { day: "numeric", month: "short" });
const longDate = n => format(n, { day: "numeric", month: "long" });
const weekday = n => format(n, { weekday: "long" });
const fullDate = n => shortDate(n) + " " + date(n).getUTCFullYear();

const iso=n=>date(n).toISOString().slice(0,10);
const monthOf=n=>n-date(n).getUTCDate()+1;
const offsetMonth=(month,step)=>monthOf(month+(step<0?-1:31));
const monthTitle=month=>format(month,{month:"long",year:"numeric"});
const padDay=day=>String(date(day).getUTCDate()).padStart(2,"0");
const dateLabel=day=>longDate(day)+" "+date(day).getUTCFullYear();

function monthGrid(month, render) {
  const first=monday(month);
  const end=Math.max(first+35,monday(offsetMonth(month,1)-1)+7);
  let html=["Monday","Tuesday","Wednesday","Thursday","Friday","Saturday","Sunday"].map(name=>
    `<span class="weekday" title="${name}">${name[0]}</span>`).join("");
  for(let day=first;day<end;day++) html+=render(day,date(day).getUTCDate(),monthOf(day)===month);
  return `<div class="month-grid">${html}</div>`;
}

function arrows(prefix) {
  return tool(prefix+"Prev","left","Previous month","link")+tool(prefix+"Next","right","Next month","link");
}

function monthPanel(api,initial,events,legend,choose) {
  const {root,data,listen}=api;
  const panel=root.querySelector(".month-panel"), today=dayNumber(data.today);
  let month=monthOf(initial);
  function render() {
    panel.innerHTML=`<div class="month-title"><h2 aria-live="polite">${monthTitle(month)}</h2>
      <div class="actions">${arrows("view")}</div></div>`+
      monthGrid(month,(day,label,inside)=>{
        const info=inside ? events(day) : null;
        const style=info?.style || (!inside||day<today ? "faded" : day===today?"today":"");
        const content=info?.html || label;
        const title=esc(info?.title||dateLabel(day));
        if (inside && !data.locked && choose && (info || day>=today))
          return `<button class="calendar-day ${style}" title="${title}" aria-label="${title}" data-calendar="${day}">${content}</button>`;
        return `<span class="calendar-day ${style}" title="${title}">${content}</span>`;
      })+`<div class="month-foot">${legend(month)}</div>`;
  }
  listen(panel,"click",event=>{
    const b=event.target.closest("button");
    if(!b) return;
    const {action,calendar}=b.dataset;
    if(calendar!=null) return choose(Number(calendar),b);
    if(action==="viewPrev"||action==="viewNext") {
      month=offsetMonth(month,action==="viewPrev"?-1:1);
      render();
      panel.querySelector(`[data-action="${action}"]`).focus({preventScroll:true});
    }
  });
  render();
  return day=>{month=monthOf(day);render();};
}

function pickDate(api,anchor,selected,save,minimum=null) {
  const {data,show,dialog,listen,close}=api;
  const today=dayNumber(data.today);
  let month=monthOf(selected??today);
  function render() {
    const html=`<div class="month-title"><strong>${monthTitle(month)}</strong>
      <div>${arrows("pick")}${tool("close","missed","Close","link")}</div></div>`+
      monthGrid(month,(day,n,inMonth)=>`<button class="calendar-day ${day===selected?"selected":inMonth?"":"faded"}"
          data-pick="${day}" ${minimum!==null && day<minimum?"disabled":""} title="${dateLabel(day)}">${n}</button>`)+
      `<button class="pick-today" data-pick="${today}" ${minimum!==null&&today<minimum?"disabled":""}>
        Today <span>${fullDate(today)}</span></button>`;
    show(`<dialog class="popover date-picker" aria-label="Choose a date">${html}</dialog>`,anchor);
    const d=dialog();
    listen(d,"click",e=>{
      const button=e.target.closest("button:enabled");
      if(!button) return;
      const {action,pick}=button.dataset;
      if(pick!=null) {close();save(Number(pick));return;}
      if(action==="pickPrev"||action==="pickNext"){
        month=offsetMonth(month,action==="pickPrev"?-1:1);
        render();
      }
    });
  }
  render();
}
