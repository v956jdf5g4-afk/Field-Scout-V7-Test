/* Deterministic, offline queue for already authorized synthetic assignments.
 * No automatic entry clearance, no agronomic diagnosis, no route/navigation claim.
 */
(function(root){
"use strict";
const validDate=x=>typeof x==="string"&&Number.isFinite(Date.parse(x));
const hour=3600000;
function plan(assignments,events,now){
  if(!Array.isArray(assignments)||!Array.isArray(events)||!Number.isFinite(now))throw Error("Invalid planning inputs");
  const eventGroups=new Map(), resolved=new Set();
  for(const e of events){if(!e||typeof e.visit!=="string")continue;const a=eventGroups.get(e.visit)||[];a.push(e);eventGroups.set(e.visit,a);if(e.type==="resolved")resolved.add(e.visit+"|"+e.site+"|"+e.target)}
  const result=[],ids=new Set();
  for(const a of assignments){
    const v=a?.visit;if(!v||typeof v.id!=="string"||ids.has(v.id)||!Array.isArray(v.sites)||!v.sites.length||typeof v.safe!=="boolean"||!validDate(v.due)||(v.safe&&(!validDate(v.entryValidUntil)||Date.parse(v.entryValidUntil)<Date.parse(v.due))))throw Error("Invalid assigned visit");
    ids.add(v.id);
    const start=Date.parse(v.due),end=v.safe?Date.parse(v.entryValidUntil):null,ev=eventGroups.get(v.id)||[];
    let required=0,done=0,photoCount=0,outcomeCount=0,pendingReviews=0,openHelp=0;
    for(const s of v.sites){
      if(!Array.isArray(s.tasks)||!s.tasks.length||new Set(s.tasks).size!==s.tasks.length)throw Error("Invalid task list");
      const ps=ev.filter(e=>e.type==="photo"&&e.site===s.id&&s.tasks.includes(e.task));
      const photoTasks=new Set(ps.map(p=>p.task));const out=ev.filter(e=>e.type==='no_target'&&e.site===s.id&&ps.some(p=>p.task==='ground'&&p.id===e.groundId));photoCount+=photoTasks.size;outcomeCount+=out.length;const completed=new Set(photoTasks);if(out.length)for(const t of s.tasks)if(t==='whole'||t==='detail')completed.add(t);required+=s.tasks.length;done+=completed.size;
      // A note linked to only early pictures is not review coverage of later evidence.
      const covered=new Set(ev.filter(e=>e.type==="review"&&e.site===s.id&&Array.isArray(e.evidenceIds)).flatMap(e=>e.evidenceIds));
      if([...ps,...out].some(p=>!covered.has(p.id)))pendingReviews++;
      openHelp+=ev.filter(e=>e.type==="help"&&e.site===s.id&&!resolved.has(v.id+"|"+s.id+"|"+e.id)).length;
    }
    let state,rank,reason;
    const collectionComplete=done===required;
    if(openHelp){state="assistance";rank=0;reason="Technician needs help; resolve before collection."}
    else if(collectionComplete){state=pendingReviews?"review":"collected";rank=pendingReviews?1:7;reason=pendingReviews?"New evidence needs professional review.":"Assigned evidence collected; not a field-wide clearance."}
    else if(!v.safe){state="hold";rank=2;reason="No explicit entry clearance. Do not enter."}
    else if(now>end){state="expired";rank=1;reason="Collection window expired. Preserve evidence and reassess."}
    else if(now<start){state="future";rank=5;reason="Not yet due. Do not enter early."}
    else {state="ready";rank=end-now<=4*hour?2:end-now<=24*hour?3:4;reason="Within synthetic collection window. Follow assigned evidence tasks."}
    result.push({id:v.id,field:v.fieldId,year:v.year,crop:v.crop,state,rank,reason,start,end,required,done,photoCount,outcomeCount,remaining:required-done,pendingReviews,openHelp,collectionComplete});
  }
  return result.sort((a,b)=>a.rank-b.rank||(a.end??Infinity)-(b.end??Infinity)||a.start-b.start||a.id.localeCompare(b.id));
}
function technicianOrder(rows){
  // A collected visit is not a request for more photos. Keep actionable collection first;
  // show assistance/holds/expired/future afterwards as distinct non-entry states.
  const rank={ready:0,assistance:1,expired:2,hold:3,future:4,review:5,collected:5};
  return [...rows].sort((a,b)=>rank[a.state]-rank[b.state]||a.rank-b.rank||(a.end??Infinity)-(b.end??Infinity)||a.start-b.start||a.id.localeCompare(b.id));
}
const api={plan,technicianOrder};
if(typeof module!=="undefined"&&module.exports)module.exports=api;else root.FieldScoutPlanner=api;
})(typeof globalThis!=="undefined"?globalThis:this);
