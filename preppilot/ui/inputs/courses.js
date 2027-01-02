function courseCards(api) {
  const {root,data,listen,send,show,close,pop,dialog,toast,upload}=api;
  const {courses,locked}=data;
  const estimate=t=>t.hours_override ?? (t.rating ? data.hoursPerPoint*t.rating : null);
  const total=topics=>+topics.reduce((n,t)=>n+(estimate(t)||0),0).toFixed(2);
  const all=courses.flatMap(c=>c.topics);
  let current;
  const metric=(symbol,text)=>`<span>${icon(symbol)}${esc(text)}</span>`;
  const summary=all.length || courses.length ? `<div class="totals">
    ${metric("book",count(courses.length,"course"))}${metric("list",count(all.length,"topic"))}
    ${metric("clock",total(all) ? total(all)+" hr" : "Hours unset")}</div>` : "";
  const color=c=>!c.exam && ({chip:"mint",db:"lilac",network:"gold"})[courseSymbol(c.name)] || tones[c.palette];
  const info=(text,action)=>`<button data-action="${action}">${text}${icon("lock")}</button>`;

  function topicRow(c,t,index) {
    const edit=!locked&&!c.blocked;
    const hours=estimate(t);
    const value=(n,unit)=>`<strong>${n}</strong> <small>${unit}</small>`;
    const cell=(field,content,enabled,cls="",title="")=>enabled ?
      `<button class="${cls}" data-action="edit" data-field="${field}" title="${esc(title)}">${content}</button>` : content;
    const rating=t.rating ? `<span class="bars"><strong>${t.rating}</strong>${[1,2,3,4,5].map(n=>
      `<i class="${n<=t.rating?'filled':''}"></i>`).join("")}${edit?icon("down"):""}</span>` : "—";
    const choices=`<div class="levels">${[1,2,3,4,5].map(n=>`<button data-action="rate"
      aria-label="Difficulty ${n}" data-rating="${n}">${n}</button>`).join("")}</div>`;
    return `<tr data-index="${index}">
      <td><div class="topic-name"><span>${index+1}</span>${cell("name",esc(t.name),edit,"","Edit topic name")}</div></td>
      <td>${cell("hours_override",hours ? value(+hours.toFixed(2),"hr") : "Auto",edit,"estimate","Clear to restore automatic hours")}</td>
      <td>${!t.rating && edit ? choices : cell("rating",rating,edit,"","Choose difficulty")}</td>
      <td>${cell("quiz_score",t.quiz_score!=null ? value(t.quiz_score,"/ 100") :
        edit ? `<span class="add-score">${icon("plus")}Add</span>` : "—",edit,"","Enter a score from 0 to 100")}</td>
      <td>${value(t.marks,t.marks===1?"mark":"marks")}</td></tr>`;
  }

  function card(c) {
    const has=c.papers.length>0, unreadable=c.papers.some(f=>f.error);
    const hours=total(c.topics);
    const editing=!locked && !c.blocked;
    return `<article class="card ${color(c)}" data-id="${c.id}">
      <div class="course-head">
        <svg class="range" aria-hidden="true" viewBox="0 0 740 88" preserveAspectRatio="none"><use href="#course-hills"/></svg>
        ${stamp(c.name)}
        <div class="course-name"><h2>${esc(c.name)}</h2>
          <p>${count(c.topics.length,"topic")}${hours?"   ·   "+hours+" hr":""}</p></div>
        <div class="actions">
          ${locked?"":tool("rename","practice","Edit course name")+btn("outline","upload","Select outline")}
          ${btn("preview","eye","Preview",c.outline?.error?"failed":"",c.outline?"":"disabled")}
          ${locked?"":tool("remove","bin","Delete course","danger")}
        </div>
      </div>
      <div class="grid-scroll"><table aria-label="${esc(c.name)} topics">
        <colgroup><col style="width:40%"><col span="4" style="width:15%"></colgroup>
        <thead><tr><th>Topic</th><th>${editing?"Study Hour":info("Study Hour","locked")}</th>
        <th>${editing?"Difficulty":info("Difficulty","locked")}</th><th>Quiz Marks</th>
        <th>${info("Paper Weight","weight")}</th></tr></thead>
        <tbody>${c.topics.map((t,i)=>topicRow(c,t,i)).join("")}</tbody></table></div>
      ${!c.topics.length?'<p class="note">Topics will appear after an outline is read.</p>':""}
      ${c.issue ? `<p class="warning">${esc(c.issue)}</p>` : ""}
      <div class="paper-row">${icon("papers")}<strong>Past papers</strong>
        ${has?btn("listPapers","eye",count(c.papers.length,"paper"),"link"+(unreadable?" danger":"")):
          `<span>${c.savedPapers?"Saved":locked?"None":"Optional"}</span>`}
        ${locked?"":btn("papers","upload",has?"Replace":"Upload")}
      </div></article>`;
  }

  const add=locked?"":btn("add","plus","Add course","primary add-course");
  const empty=`<section class="empty mint"><svg aria-hidden="true" viewBox="0 0 380 330">
      <use href="#course-empty"/></svg><h2>No courses yet</h2>
      <p>Upload a course outline to add its name and topics.</p>${add}</section>`;
  root.innerHTML=pageHeader(data,"Courses",(locked?readOnly:"")+summary)+
    (courses.length ? courses.map(card).join("")+`<div class="add-row">
    ${!locked&&all.some(t=>!t.rating)?`<span>${icon("info")}Set a difficulty for each topic to estimate study hours.</span>`:""}${add}</div>` : empty);

  function preview(c) {
    current=c;
    const item=c?.outline || data.attempt;
    const note=item.error || c?.warnings.join(" ") || "";
    show(filePreview(item,"Outline preview",c?.name||"New course",c?color(c):"mint",
      !!item.error,item.error?"Outline needs attention":"Text ready",item.error&&!locked,note));
  }
  function papers() {
    const {name,papers}=current;
    const rows=papers.map((p,i)=>`<div class="paper">
      <span class="task-icon ${p.error?"bad":""}">${icon("file")}</span>
      <div><strong>${esc(p.name)}</strong><p class="${p.error?"bad":""}">${icon(p.error?"warn":"check")}
        ${p.error?"Unreadable":"Text ready"}</p></div>
      ${p.error&&!locked?btn("dropPaper","bin","Remove","danger",`data-index="${i}"`):
        btn("paperPreview","eye","Preview","",`data-index="${i}" ${p.text?"":"disabled"}`)}
      </div>`).join("");
    const note=papers.some(p=>p.error)?"Remove the unreadable file or replace the papers.":
      "Paper Weight adds up each topic’s marks across the selected papers.";
    show(modal("Past papers",name,`<div class="pop-title"><strong>${count(papers.length,"paper")}</strong>
      ${locked?"":btn("papers","upload","Replace")}</div><div class="paper-list">${rows}</div>
      <p class="note">${note}</p>`, (locked?"<span></span>":btn("clearPapers","bin",papers.length===1?"Remove file":"Remove files","danger"))+
      btn("close","check","Done","primary"),color(current)));
  }
  function topic(index,field,value) {
    send({action:"topic",course:current.id,revision:current.revision,index,field,value});
  }
  function edit(el,rename=false) {
    const course=current;
    const index=Number(el.closest("tr")?.dataset.index);
    const field=el.dataset.field, t=course.topics[index];
    const host=rename?el.closest(".course-head").querySelector(".course-name"):el.parentElement;
    if (host.querySelector("input")) return;
    if (field==="rating") {
      const levels=["Very easy","Easy","Moderate","Hard","Very hard"];
      pop(el,"Difficulty",levels.map((name,i)=>`<button class="level ${i+1===t.rating?"chosen":""}"
        data-action="rate" data-index="${index}" data-rating="${i+1}"><b>${i+1}</b>${name}
        ${i+1===t.rating?icon("check"):""}</button>`).join(""),"difficulty");
      return;
    }
    const numeric=!rename && field!=="name";
    const hours=field==="hours_override";
    const initial=rename?course.name:field==="hours_override"?estimate(t):t[field];
    const old=host.innerHTML;
    host.innerHTML=`<div class="editing"><input aria-label="${esc(el.title)}" value="${esc(initial??"")}"
      ${numeric?'type="number" '+(hours?'min="0.5" step="0.5"':'min="0" max="100" step="any"'):""}>
      ${numeric?"":tool("confirm","check","Confirm","primary")}</div>`;
    const input=host.querySelector("input");
    let done=false;
    const cancel=()=>{done=true;host.innerHTML=old;};
    const commit=()=>{
      if (done) return;
      if (hours && input.value !== "" && Number.isFinite(input.valueAsNumber)) {
        input.value=String(Math.max(1,Math.ceil(input.valueAsNumber*2))/2);
      }
      const raw=input.value.trim(),value=numeric?(raw===""?null:Number(raw)):raw;
      let error="";
      if (!input.validity.valid) error=field==="quiz_score"?"Enter a score from 0 to 100.":"Enter a valid number of study hours.";
      if (!numeric && !raw) error="Enter a name.";
      else if (rename && courses.some(c=>c!==course&&c.name.toLowerCase()===raw.toLowerCase())) error="Choose a different course name.";
      else if (field==="name"&&course.topics.some((v,i)=>i!==index&&v.name.toLowerCase()===raw.toLowerCase())) error="A topic already has this name.";
      if(error) {input.setAttribute("aria-invalid","true");toast(error,true);input.focus();return;}
      if ((initial??null)===value) return cancel();
      done=true;
      if (rename) send({action:"rename",course:course.id,value});
      else send({action:"topic",course:course.id,revision:course.revision,field,index,value});
    };
    if (numeric) toast(field==="quiz_score"?"Enter a score from 0 to 100.":"Hours round up to the next half-hour. Clear to restore automatic hours.");
    listen(input,"blur",commit);
    listen(input,"keydown",e=>{
      if(e.key==="Escape") cancel();
      if(e.key==="Enter") commit();
    });
    if(!numeric) listen(host.querySelector("button"),"click",commit);
    input.focus();input.select();
  }

  if(data.attempt) preview(null);
  else if(data.showPapers!=null) {
    current=courses.find(c=>c.id===data.showPapers);
    if(current) papers();
  }
  return {click(action,el) {
    const id=el.closest("article")?.dataset.id;
    if (id!=null) current=courses.find(c=>c.id===Number(id));
    const course=current?.id??null;
    switch(action) {
      case "add": return upload(el,"Course outline","outline");
      case "outline": return upload(el,"Course outline","outline",{course});
      case "papers": return upload(el,"Past papers","papers",{course},true,current.papers.length>0);
      case "remove": case "approve": case "reject": case "undo": case "clearPapers": return send({action,course});
      case "preview": return preview(current);
      case "listPapers": return papers();
      case "dropPaper": return send({action:"clearPapers",course,index:Number(el.dataset.index)},"Reading past papers…");
      case "paperPreview":
        return show(filePreview(current.papers[Number(el.dataset.index)],"Paper preview",current.name,color(current),false,
          "Text ready",btn("listPapers","left","Past papers","link")));
      case "rename": case "edit": return edit(el,action==="rename");
      case "rate": return topic(Number(el.dataset.index??el.closest("tr").dataset.index),"rating",Number(el.dataset.rating));
      case "weight":return pop(el,"Paper Weight","<p class='note'>Total marks for this topic across the selected past papers.</p>");
      case "locked":return pop(el,"Study hours and difficulty",`<p class="note">${locked?"This is a read-only example.":
        "Check the course files before editing."}</p>`);
    }
  }};
}
export default function(context) { return mount(context,courseCards); }
