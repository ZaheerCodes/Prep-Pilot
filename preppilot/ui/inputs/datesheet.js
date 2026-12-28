function datesheet(api) {
  const {root, data, listen, pop, dialog, close, show, send, upload, toast}=api;
  const {locked, file, issue, matches}=data;
  const today=dayNumber(data.today);
  const exams=data.exams.map((e,i)=>({...e, i, tone:tones[e.palette], day:e.day?dayNumber(e.day):null}));
  const first=exams.find(e=>e.day!==null && e.day>=today);
  const others=exams.filter(e=>e!==first);
  const problem=file?.error || issue;
  const pick=btn("upload","upload","Select Datesheet","primary");
  const preview=btn("preview","eye","Preview",problem?"failed":"",file?"":"disabled");
  const tools=locked ? readOnly+preview : pick+preview+
    tool("clear","bin","Clear the datesheet, exam details and active schedule","danger",data.canClear?"":"disabled");

  function fields(e,hero=false) {
    const day=e.day===null ? "Set date" : hero ? weekday(e.day)+", "+longDate(e.day) : dateLabel(e.day);
    const field=(key,iconName,label)=>locked ?
      `<span>${icon(iconName)}${esc(label)}</span>` :
      btn(key,iconName,label,"",`aria-label="${esc(e.name)} ${key}, ${esc(label)}"`);
    return `<div class="exam-fields">${field("date","calendar",day)}${field("time","clock",e.time||"Set time")}</div>`;
  }

  function hero(e) {
    const days=e.day-today;
    const when=days===0?"Today":days===1?"Tomorrow":"In "+days+" days";
    return `<section class="hero ${e.tone}" data-exam="${e.i}">
      <svg class="scenery" aria-hidden="true" viewBox="0 0 1118 358" preserveAspectRatio="none">
        <use href="#landscape"/><use href="#balloon" transform="translate(973 68)"/>
        <use href="#balloon" transform="translate(836 174) scale(.43)" class="small-balloon"/>
      </svg>
      <div class="hero-content"><div class="hero-kicker">${icon(courseSymbol(e.name))}Next exam <span>${when}</span></div>
        <h2>${esc(e.name)}</h2>${fields(e,true)}</div>
    </section>`;
  }
  function ticket(e) {
    return `<article class="ticket ${e.tone}" data-exam="${e.i}">
      <div class="stub"><span>${e.day===null?"Date":format(e.day,{month:"short"})}</span>
        <strong>${e.day===null?"?":padDay(e.day)}</strong></div>
      <div class="details"><span>${e.day===null?"Unconfirmed":weekday(e.day)}</span>
        <h3>${esc(e.name)}</h3>${fields(e)}</div>
      ${stamp(e.name)}</article>`;
  }
  function match(row,i) {
    return `<article class="match">
      <div class="row"><span>${icon(courseSymbol(row.course))}</span><h3>Match ${esc(row.course)}</h3></div>
      <p>Choose the entry that belongs to this course.</p>
      ${btn("choose","","Choose an exam","",`data-match="${i}"`)}</article>`;
  }
  function empty() {
    return `<section class="no-exams mint">
      <svg aria-hidden="true" viewBox="0 0 380 330"><use href="#date-empty"/></svg>
      <h2>${file?"No exam details":"No exams yet"}</h2>
      <p>${locked?"No exams were recorded.":file?"Open Preview to check the datesheet or select a different file.":
        "Select a datesheet to fill in your exam dates and start times."}</p></section>`;
  }
  const remaining=matches.length+others.length;
  const heading=matches.length||others.some(e=>e.day===null||e.day<today)?"Exam details":"Later exams";
  const single=`<div class="single">${icon("calendar")}<h3>No later exams</h3>
     <p class="note">This is the last exam on your datesheet.</p></div>`;
  root.innerHTML=pageHeader(data,"Datesheet",tools)+(exams.length || matches.length ?
    (first ? hero(first) : "")+
    `<div class="lower">
      <section><div class="section-head"><h2>${heading}</h2></div>
        <div class="tickets">${matches.map(match).join("")}${others.map(ticket).join("")}${remaining?"":single}</div>
      </section>
      <aside class="month-panel" aria-label="Exam calendar"></aside>
    </div>` : empty());

  function editDate(e,anchor) {
    pickDate(api,anchor,e.day,n=>{
      if(n!==e.day) send({action:"date",name:e.name,value:iso(n)});
    });
  }
  function editTime(e,anchor) {
    pop(anchor,"Start time",`<div class="time-field">${icon("clock")}
        <input aria-label="Start time" inputmode="text" placeholder="HH:MM" value="${esc(e.time)}"><span>24h</span></div>
        <p class="note">Leave blank if unknown.</p>
        <div class="actions">${btn("clearTime","","Clear","link")}${btn("saveTime","check","Done","primary")}</div>`,"time-picker");
    const d=dialog(), input=d.querySelector("input");
    input.focus();input.select();
    const save=value=>{
      close();
      if(value!==e.time) send({action:"time",name:e.name,value});
    };
    listen(input,"keydown",event=>{if(event.key==="Enter") save(input.value);});
    listen(d.querySelector("[data-action=saveTime]"),"click",()=>save(input.value));
    listen(d.querySelector("[data-action=clearTime]"),"click",()=>save(""));
  }
  function chooseMatch(anchor,index) {
    const m=matches[index];
    pop(anchor,"Choose an exam",m.choices.map((exam,i)=>
      `<button data-action="match" data-match="${index}" data-choice="${i}">
        ${icon(courseSymbol(exam.name))}<span><strong>${esc(exam.name)}</strong>
        <small>${exam.day?dateLabel(dayNumber(exam.day)):"Unknown date"} · ${esc(exam.time||"Unknown time")}</small></span>
        ${exam.suggested?`<b class="pill">${icon("check")}Suggested</b>`:""}</button>`).join(""),"choices");
  }
  if(root.querySelector(".month-panel")) {
    const onDay=n=>exams.filter(e=>e.day===n);
    monthPanel(api,first?.day??today,n=>{
      const items=onDay(n);
      if (!items.length) return null;
      return {style:"exam-day "+items[0].tone,title:items.map(e=>e.name+" "+e.time).join(", "),
        html:date(n).getUTCDate()+`<span>${items.map(e=>`<i class="${e.tone}"></i>`).join("")}</span>`};
    },month=>{
      const visible=exams.filter(e=>e.day!==null&&monthOf(e.day)===month);
      return `<strong><i class="mint"></i><i class="lilac"></i><i class="gold"></i>Exam dates</strong>
        ${visible.length?count(visible.length,"exam"):"No exams"} this month`;
    }, (n,b)=>{
      const items=onDay(n);
      if(items.length===1) return editDate(items[0],b);
      if(items.length>1) pop(b,dateLabel(n),items.map(e=>
        `<button data-action="locate" data-target="${e.i}">${esc(e.name)} · ${esc(e.time||"Set time")}</button>`).join(""),"choices");
    });
  }
  return {click(action,b) {
    const e=exams[b.closest("[data-exam]")?.dataset.exam];
    switch(action) {
      case "upload":return upload(b,"Datesheet","upload");
      case "clear":case "reject":return send({action});
      case "approve":return send({action},"Reading exam details…");
      case "preview":
        return show(filePreview(file,"Datesheet preview","Extracted text","mint",!!problem,
          file.error?"Unreadable":issue?"Extraction needs attention":"Text ready",!!problem&&!locked,problem));
      case "date":return editDate(e,b);
      case "time":return editTime(e,b);
      case "locate":
        close();
        return root.querySelector(`[data-exam="${b.dataset.target}"]`).scrollIntoView({block:"center",behavior:"smooth"});
      case "choose":return chooseMatch(b,b.dataset.match);
      case "match": {
        const row=matches[b.dataset.match];
        return send({action:"match",name:row.course,exam:row.choices[b.dataset.choice].name});
      }
    }
  }};
}
export default function(context) { return mount(context,datesheet); }
