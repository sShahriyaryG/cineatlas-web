import {useEffect,useRef,useState} from 'react';
import type {Api,Page} from './catalogTypes';
import {NavigationLink,type Navigate} from './NavigationLink';
import {memberPath,personPath} from './navigation';
import {useResource} from './useResource';
import {actionLabels,listActions,profileActions,socialKinds,socialLabels,socialListPath,type SocialAction,type SocialKind,type PublicSocialKind,type SocialSummary,type SocialPreferences,type MemberPeer,type PersonPeer} from './social';
import './social.css';

// A single in-flight mutation per mounted panel; sessionRequest also enforces
// the outer account boundary. Cancel the request on navigation/unmount.
function useAction(request:Api){
 const pending=useRef<AbortController|null>(null),[busy,setBusy]=useState(false),[error,setError]=useState(''),[message,setMessage]=useState('');
 useEffect(()=>()=>{pending.current?.abort();pending.current=null},[request]);
 async function run(path:string,options:RequestInit,onSuccess:(data:any)=>void){
  if(pending.current)return;
  const controller=new AbortController();pending.current=controller;setBusy(true);setError('');setMessage('');
  try{const data=await request(path,{...options,signal:controller.signal});if(!controller.signal.aborted){onSuccess(data);setMessage('Changes saved.')}}catch(e){if(!controller.signal.aborted)setError((e as Error).message)}finally{if(pending.current===controller){pending.current=null;if(!controller.signal.aborted)setBusy(false)}}
 }
 return {busy,error,message,run};
}
function Feedback({error,message}:{error:string;message:string}){return <>{error&&<p role="alert" className="error">{error}</p>}{message&&<p role="status" className="muted">{message}</p>}</>}
function confirmAction(action:SocialAction){return action!=='block'||window.confirm('Block this member? Both follows, friendship and pending requests will be removed. Unblocking will not restore them.');}
function change(id:number,action:SocialAction){return {path:`/me/social/members/${id}`,options:{method:'POST',body:JSON.stringify({action})}};}

export function ProfileSocial({id,request,navigate,onBlocked}:{id:number;request:Api;navigate:Navigate;onBlocked:()=>void}){
 const resource=useResource<SocialSummary>(request,`/community/members/${id}/social`),action=useAction(request),[kind,setKind]=useState<PublicSocialKind|null>(null);
 if(resource.result.status==='loading')return <p role="status" className="muted">Loading connections…</p>;
 if(resource.result.status==='error')return <p className="muted">Connections unavailable. <button className="text-link" onClick={resource.retry}>Retry</button></p>;
 const data=resource.result.data;
 return <section className="community-panel social-panel"><h2>Connections</h2>{data.counts&&<p className="muted">Public connections only — both members must opt in to public relationship lists.</p>}{data.counts?<div className="social-actions">{(['followers','following','friends'] as const).map(k=><button type="button" className="secondary-button" key={k} aria-pressed={kind===k} onClick={()=>setKind(old=>old===k?null:k)}>{data.counts![k]} {socialLabels[k]}</button>)}</div>:<p className="muted">Relationship lists are private.</p>}
 <div className="social-actions">{profileActions(data.relationship).map(a=><button type="button" className="secondary-button" key={a} disabled={action.busy} onClick={()=>{if(!confirmAction(a))return;const c=change(id,a);void action.run(c.path,c.options,()=>{if(a==='block')onBlocked();else resource.retry()})}}>{actionLabels[a]}</button>)}</div><Feedback error={action.error} message={action.message}/>
 {kind&&data.counts&&<SocialList key={`${id}-${kind}`} kind={kind} owner={id} request={request} navigate={navigate}/>}
 </section>;
}
export function Connections({request,navigate}:{request:Api;navigate:Navigate}){
 const [kind,setKind]=useState<SocialKind>('friends');
 return <section className="community-panel social-panel"><h2>Connection lists</h2><p className="muted">Manage member relationships and cinema professionals you follow.</p><div className="social-actions" role="group" aria-label="Connection lists">{socialKinds.map(k=><button type="button" key={k} className="secondary-button" aria-pressed={kind===k} onClick={()=>setKind(k)}>{socialLabels[k]}</button>)}</div><SocialList key={kind} kind={kind} request={request} navigate={navigate}/><SocialSettings request={request}/></section>;
}
function SocialList({kind,owner,request,navigate}:{kind:SocialKind;owner?:number;request:Api;navigate:Navigate}){
 const [page,setPage]=useState(1),resource=useResource<Page<MemberPeer|PersonPeer>>(request,socialListPath(kind,page,owner)),action=useAction(request);
 const data=resource.result.status==='ready'?resource.result.data:null;
 useEffect(()=>{if(data&&page>1&&data.items.length===0)setPage(p=>p-1)},[data,page]);
 return <div className="social-list"><h3>{socialLabels[kind]}</h3><Feedback error={action.error} message={action.message}/>{resource.result.status==='loading'?<p role="status">Loading…</p>:resource.result.status==='error'?<p role="alert">Could not load connections. <button type="button" className="text-link" onClick={resource.retry}>Retry</button></p>:data&&<>{!data.items.length?<p className="muted">No entries.</p>:data.items.map(p=><div key={p.id} className="social-row"><div className="social-name">{'name' in p?<NavigationLink href={personPath(p.id)} navigate={navigate}>{p.name}</NavigationLink>:p.available&&kind!=='blocked'?<NavigationLink href={memberPath(p.id)} navigate={navigate}>{p.display_name||p.username}<span className="muted"> @{p.username}</span></NavigationLink>:<span>{p.username}</span>}</div>{owner===undefined&&<div className="social-actions">{'name' in p?<button type="button" className="secondary-button" disabled={action.busy} onClick={()=>void action.run(`/me/social/people/${p.id}`,{method:'DELETE'},resource.retry)}>Unfollow</button>:listActions(kind,p.available).map(a=><button type="button" className="secondary-button" disabled={action.busy} key={a} onClick={()=>{if(!confirmAction(a))return;const c=change(p.id,a);void action.run(c.path,c.options,resource.retry)}}>{actionLabels[a]}</button>)}</div>}</div>)}<div className="community-pagination"><button type="button" className="secondary-button" disabled={page<=1||action.busy} onClick={()=>setPage(p=>p-1)}>Previous</button><span>Page {page} of {Math.max(1,Math.ceil(data.total/data.size))}</span><button type="button" className="secondary-button" disabled={page*data.size>=data.total||action.busy} onClick={()=>setPage(p=>p+1)}>Next</button></div></>}</div>;
}
function SocialSettings({request}:{request:Api}){
 const resource=useResource<SocialPreferences>(request,'/me/social/preferences');
 return <div className="social-settings"><h3>Connection privacy</h3>{resource.result.status==='ready'?<PreferencesForm initial={resource.result.data} request={request}/>:resource.result.status==='loading'?<p role="status">Loading preferences…</p>:<p role="alert">Preferences unavailable. <button type="button" className="text-link" onClick={resource.retry}>Retry</button></p>}</div>;
}
function PreferencesForm({initial,request}:{initial:SocialPreferences;request:Api}){
 const [values,setValues]=useState(initial),action=useAction(request);
 return <form onSubmit={e=>{e.preventDefault();void action.run('/me/social/preferences',{method:'PATCH',body:JSON.stringify(values)},setValues)}}><label className="social-choice"><input type="checkbox" checked={values.allow_friend_requests} disabled={action.busy} onChange={e=>setValues(v=>({...v,allow_friend_requests:e.target.checked}))}/> Allow incoming friend requests on my public profile</label><label className="social-choice"><input type="checkbox" checked={values.relationships_public} disabled={action.busy} onChange={e=>setValues(v=>({...v,relationships_public:e.target.checked}))}/> Allow my connections to appear in public relationship lists</label><p className="muted">Only connections between active public profiles that both opt in appear in public lists and counts. Pending requests, blocks, followed cinema professionals and private collections remain private.</p><button className="primary" disabled={action.busy}>Save connection preferences</button><Feedback error={action.error} message={action.message}/></form>;
}
export function PersonFollowButton({id,request}:{id:number;request:Api}){
 const path=`/me/social/people/${id}`,resource=useResource<{following:boolean}>(request,path),action=useAction(request);
 if(resource.result.status==='loading')return <p className="muted" role="status">Loading follow status…</p>;
 if(resource.result.status==='error')return <button type="button" className="secondary-button" onClick={resource.retry}>Retry follow status</button>;
 const following=resource.result.data.following;
 return <div className="social-panel"><button className="secondary-button" type="button" disabled={action.busy} onClick={()=>void action.run(path,{method:following?'DELETE':'PUT'},resource.replace)}>{following?'Unfollow person':'Follow person'}</button><Feedback error={action.error} message={action.message}/></div>;
}

export function BlockReviewAuthor({id,request,onBlocked}:{id:number;request:Api;onBlocked:()=>void}){
 const action=useAction(request);
 return <div className="social-review"><button type="button" className="text-link" disabled={action.busy} onClick={()=>{if(confirmAction('block'))void action.run(`/me/social/reviews/${id}/block`,{method:'POST'},onBlocked)}}>Block reviewer</button><Feedback error={action.error} message={action.message}/></div>;
}
export function ConnectionsPage({request,navigate}:{request:Api;navigate:Navigate}){
 return <section className="main-content subpage community-page"><NavigationLink className="back-link" href="/community" navigate={navigate}>← Community</NavigationLink><span className="overline">COMMUNITY / CONNECTIONS</span><h1>My connections<span className="accent">.</span></h1><Connections request={request} navigate={navigate}/></section>;
}
