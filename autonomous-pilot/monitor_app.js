
"use strict";
const API=location.pathname.startsWith("/private/")?"/api/private/monitor":"/api/monitor";
document.querySelector("a").href=location.pathname.startsWith("/private/")?"/private/":"/";
const by=id=>document.getElementById(id), app=by("app"),status=by("status");let token="",state=null,generation=0,busy=false,renderVersion=0,observer=null;const imageUrls=new Set();
function el(tag,txt,parent){const x=document.createElement(tag);if(txt!==undefined&&txt!==null)x.textContent=txt;if(parent)parent.append(x);return x}
function button(parent,txt,fn){const b=el("button",txt,parent);b.type="button";b.disabled=busy;b.onclick=fn;return b}
function field(parent,title,type="text",val=""){let l=el("label",title,parent),x=el("input",null,l);x.type=type;x.value=val;return x}
function checkbox(parent,txt){let l=el("label",null,parent),x=el("input",null,l);x.type="checkbox";l.append(" "+txt);return x}
function select(parent,title,options){let l=el("label",title,parent),x=el("select",null,l);for(const [v,t] of options){let o=el("option",t,x);o.value=v}return x}
function uid(){return "M-"+crypto.randomUUID()}
function say(t,error=false){status.textContent=t;status.setAttribute("role",error?"alert":"status")}
function clearImages(){renderVersion++;if(observer){observer.disconnect();observer=null}for(const url of imageUrls)URL.revokeObjectURL(url);imageUrls.clear()}
function clear(){generation++;clearImages();token="";state=null;busy=false;app.replaceChildren();say("Disconnected.")}
by("token").addEventListener("input",clear);
by("logout").onclick=()=>{by("token").value="";clear()};
async function fetchData(method="GET",body){let g=generation,k=token;let r=await fetch(API,{method,headers:{Authorization:"Bearer "+k,"Content-Type":"application/json"},cache:"no-store",body:body?JSON.stringify(body):undefined});let data=await r.json();if(g!==generation||k!==token)throw new Error("Session changed");if(!r.ok)throw new Error(data.error||"Request rejected");return data}
async function load(){if(!token)return;let g=generation;try{let data=await fetchData();if(g!==generation)return;state=data;render();say("Connected as "+data.role)}catch(e){if(g===generation){state=null;clearImages();app.replaceChildren();say(e.message,true)}}}
by("connect").onclick=()=>{clear();token=by("token").value.trim();if(!token)return say("Enter an access token.",true);load()};
async function action(cmd){if(busy||!token)return;let g=generation;busy=true;try{await fetchData("POST",{id:uid(),...cmd});if(g===generation){busy=false;await load();if(g===generation&&state)say("Saved to independent monitoring ledger.")}}catch(e){if(g===generation)say(e.message,true)}finally{if(g===generation)busy=false}}
function photos(parent,p){if(!p){el("small","Paired photographs unavailable",parent);return}el("small",p.field+" · "+p.year+" · "+p.site+" · "+p.date,parent);let grid=el("div",null,parent);grid.className="photos";for(const v of ["whole","detail"]){let c=el("div",null,grid),ph=p.photos[v];el("small",v+(ph.fixture?" (fixture)":" (original)"),c);if(ph.image_available){let im=el("img",null,c);im.alt=v+" photograph";queueImage(im,ph.id)}else el("p","Image format not displayed",c)}}
async function loadImage(im,ident,g,rv,k){try{const r=await fetch(API+"/photo/"+encodeURIComponent(ident),{headers:{Authorization:"Bearer "+k},cache:"no-store"});if(!r.ok)throw Error("Image unavailable");const blob=await r.blob();if(g!==generation||rv!==renderVersion||!im.isConnected)return;const url=URL.createObjectURL(blob);imageUrls.add(url);im.src=url}catch(e){if(g===generation&&rv===renderVersion&&im.isConnected)im.alt="Image unavailable; refresh to retry"}}
function queueImage(im,ident){let g=generation,rv=renderVersion,k=token;im.dataset.photoId=ident;if(typeof IntersectionObserver==="undefined"){loadImage(im,ident,g,rv,k);return}if(!observer){const io=new IntersectionObserver(entries=>{if(g!==generation||rv!==renderVersion)return;for(const e of entries){if(e.isIntersecting){io.unobserve(e.target);loadImage(e.target,e.target.dataset.photoId,g,rv,k)}}},{rootMargin:"120px"});observer=io}observer.observe(im)}
function num(x){return x.value.trim()===""?null:Number(x.value)}
function render(){clearImages();app.replaceChildren();if(!state)return;
if(state.role==="owner"){
  let q=el("section",null,app);el("h2","Remote identification queue",q);el("p","Review paired evidence. Start a plant track even if the species is unknown.",q);
  if(!state.unreviewed.length)el("small","No unassigned complete photo pairs.",q);
  for(const key of state.unreviewed){let p=state.pairs[key],c=el("article",null,q);photos(c,p);let sp=field(c,"Species or Unknown","text","Unknown"),mk=field(c,"Unique station ID"),h=field(c,"Measured height in mm (optional)","number");h.min=0;h.max=3000;let same=checkbox(c,"I confirm both views depict the same individual plant.");button(c,"Start plant track",()=>action({action:"start",track:uid(),pair:key,marker:mk.value.trim(),label:sp.value,height_mm:num(h),same_plant_views:same.checked}))}
  let list=el("section",null,app);el("h2","Plant tracks and follow-ups",list);
  for(const t of state.tracks){let c=el("article",null,list);el("h3",t.marker+" · "+t.label,c);el("small",t.field+" · "+t.year+" · "+t.site+(t.active?"":" · RETIRED"),c);
    for(const o of t.observations){photos(c,state.pairs[o.pair]);el("small",o.height_mm===null?"Height not measured":"Measured height: "+o.height_mm+" mm",c)}
    if(t.observed_mm_per_day!==null)el("p","Observed change: "+t.observed_mm_per_day.toFixed(2)+" mm/day (synthetic dates; entered measurements). Not a forecast.",c);
    if(!t.active)continue;
    el("small","Station status: "+t.station_status.replaceAll("_"," "),c);
    if(t.initial_review_pending){let species=field(c,"Species or Unknown","text","Unknown"),h=field(c,"Initial measured height in mm (optional)","number"),confirm=checkbox(c,"I confirm both original views depict the same marked plant.");button(c,"Complete initial review",()=>action({action:"initial_review",track:t.id,label:species.value,height_mm:num(h),confirmed:confirm.checked}));continue}
    let sp=field(c,"Correct / confirm species","text",t.label);button(c,"Save confirmed identification",()=>action({action:"label",track:t.id,label:sp.value,confirmed:true}));
    if(t.request){let r=t.request;el("p","Repeat visit: "+r.due+" · decision deadline "+r.deadline,c);
      if(r.submitted){el("h3","Repeat evidence awaiting identity review",c);el("p","Technician outcome: "+r.submitted.outcome,c);if(r.submitted.pair){photos(c,state.pairs[r.submitted.pair]);let h=field(c,"Measured height in mm (optional)","number"),check=checkbox(c,"I verified this is the same marked plant and the two new views depict it.");button(c,"Confirm same plant",()=>action({action:"match",track:t.id,same:true,confirmed:check.checked,height_mm:num(h)}))}
        button(c,"Identity uncertain / different / not found",()=>action({action:"match",track:t.id,same:false}));
      }else el("small","Waiting for technician. Do not wait past a necessary decision.",c);
      let reason=field(c,"Cancellation reason");button(c,"Cancel follow-up",()=>action({action:"cancel",track:t.id,reason:reason.value}));
    }else{let last=t.observations[t.observations.length-1],visits=state.visits.filter(v=>v.field===t.field&&v.year===t.year&&v.geometryVersion===t.geometryVersion&&v.sites.includes(t.site)&&v.due>last.date);
      if(visits.length&&t.station_status!=="retrieved_reported"){let visit=select(c,"Existing repeat visit",visits.map(v=>[v.id,v.due+" · "+v.id])),deadline=field(c,"Latest safe decision date","date",visits[0].due);button(c,"Assign follow-up",()=>action({action:"request",track:t.id,visit:visit.value,deadline:deadline.value}));}else el("small","No later assigned visit in this synthetic manifest.",c);
      if(t.station_status==="retrieved_reported"||t.station_status==="synthetic_unverified"){let retrieved=checkbox(c,"Confirm reported station retrieval");button(c,"Retire station",()=>action({action:"retire",track:t.id,retrieved:retrieved.checked}));}else el("small","Technician must report station retrieval before retirement.",c);
    }
  }
}else{
  let q=el("section",null,app);el("h2","Register an assigned monitoring station",q);el("p","Only register an explicitly assigned, permitted and safely placed station. Collect the two initial views of the same plant in the collection app first.",q);for(const key of state.station_candidates){let p=state.pairs[key],c=el("article",null,q);photos(c,p);let marker=field(c,"Unique station ID"),same=checkbox(c,"Both views depict the same marked plant."),placed=checkbox(c,"Assigned and permitted station was placed safely (simulation).");button(c,"Register station",()=>action({action:"register",track:uid(),pair:key,marker:marker.value.trim(),same_plant_views:same.checked,permission_and_placement:placed.checked}));}q=el("section",null,app);el("h2","Assigned repeat photography and station inventory",q);if(!state.tracks.length)el("p","No assigned repeat tasks.",q);
  for(const t of state.tracks){let c=el("article",null,q);el("h3","Find station "+t.marker,c);el("p",t.field+" · "+t.site,c);el("small","Station status: "+t.station_status.replaceAll("_"," "),c);photos(c,t.reference);if(!t.request){if(t.initial_review_pending)el("p","Awaiting initial office review.",c);else if(t.station_status==="installed_reported"){let m=field(c,"Station ID retrieved"),check=checkbox(c,"I physically retrieved the exact station (simulation).");button(c,"Report retrieval",()=>action({action:"retrieve",track:t.id,marker:m.value.trim(),retrieved:check.checked}));}else el("p","No repeat assignment pending.",c);continue}el("p",t.request.due,c);el("p",t.request.instruction,c);if(t.request.submitted){el("p","Submitted. Awaiting office review.",c);continue}
    el("p","Collect new whole-plant and detail photos using the assigned visit in the collection app. Then return here and refresh.",c);let key=t.request.visit+"|"+t.site;photos(c,state.pairs[key]);let m=field(c,"Enter the station ID you located");let outcome=select(c,"What happened?",[["found","Found the same marked plant"],["not_found","Could not find plant"],["station_moved","Station moved"],["unsafe","Unsafe / could not enter"]]);let check=checkbox(c,"I compared the previous photographs.");button(c,"Submit follow-up",()=>action({action:"submit",track:t.id,marker:m.value.trim(),outcome:outcome.value,reference_checked:check.checked}));
  }
}}
