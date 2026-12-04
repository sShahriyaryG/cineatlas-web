import {useEffect,useRef,useState} from 'react';
import {Bell} from 'lucide-react';
import type {Api,Page} from './catalogTypes';
import {NavigationLink,type Navigate} from './NavigationLink';
import {CatalogPager} from './CatalogPager';
import {useResource} from './useResource';
import {eventLink,notificationPath,notificationText,preferenceLabels,unreadLabel,type ActivityEvent,type Notification,type Preferences} from './activity';
import './activity.css';

const INTERVAL=30000;
export function NotificationBell({request,navigate,revision}:{request:Api;navigate:Navigate;revision:number}){
 const [count,setCount]=useState<number|null>(null);
 useEffect(()=>{
  let active=true;let pending:AbortController|null=null;
  async function load(){if(pending)return;const controller=new AbortController();pending=controller;try{const result=await request('/me/notifications/count',{signal:controller.signal});if(active)setCount(result.unread)}catch{if(active)setCount(null)}finally{pending=null}}
  const timer=window.setInterval(()=>{if(!document.hidden)void load()},INTERVAL);
  const focus=()=>{if(!document.hidden)void load()};window.addEventListener('focus',focus);document.addEventListener('visibilitychange',focus);void load();
  return()=>{active=false;pending?.abort();window.clearInterval(timer);window.removeEventListener('focus',focus);document.removeEventListener('visibilitychange',focus)};
 },[request,revision]);
 return <NavigationLink href="/notifications" navigate={navigate} className="iconbutton notification-bell" title={unreadLabel(count)} aria-label={unreadLabel(count)}><Bell size={20}/>{count!==null&&count>0&&<span className="notification-badge" aria-hidden="true">{count>99?'99+':count}</span>}</NavigationLink>;
}
function useVisibleRefresh(refresh:()=>void){
 useEffect(()=>{
  const whenVisible=()=>{if(!document.hidden)refresh()};
  const timer=window.setInterval(whenVisible,INTERVAL);
  window.addEventListener('focus',whenVisible);
  document.addEventListener('visibilitychange',whenVisible);
  return ()=>{
   window.clearInterval(timer);
   window.removeEventListener('focus',whenVisible);
   document.removeEventListener('visibilitychange',whenVisible);
  };
 },[refresh]);
}
function DateLabel({value}:{value:string}){return <time className="muted" dateTime={value}>{new Date(value).toLocaleString()}</time>}
function EventLink({href,navigate,label}:{href:string;navigate:Navigate;label:string}){const target=eventLink(href);return target?<NavigationLink href={target} navigate={navigate}>{label}</NavigationLink>:null;}
export function NotificationsPage({request,navigate,onChange}:{request:Api;navigate:Navigate;onChange:()=>void}){
 const [page,setPage]=useState(1),[unread,setUnread]=useState(false);
 const [busy,setBusy]=useState(false),[error,setError]=useState('');const pending=useRef<AbortController|null>(null);
 const resource=useResource<Page<Notification>>(request,notificationPath(page,unread),0,0,true);
 const refresh=resource.retry;
 useVisibleRefresh(refresh);
 const data=resource.result.status==='ready'?resource.result.data:null;
 useEffect(()=>()=>pending.current?.abort(),[]);
 useEffect(()=>{if(data&&page>Math.max(1,Math.ceil(data.total/data.size)))setPage(Math.max(1,Math.ceil(data.total/data.size)))},[data,page]);
 async function change(path:string,options:RequestInit){if(pending.current)return;const controller=new AbortController();pending.current=controller;setBusy(true);setError('');try{await request(path,{...options,signal:controller.signal});if(!controller.signal.aborted){refresh();onChange()}}catch(e){if(!controller.signal.aborted){setError((e as Error).message);refresh();onChange()}}finally{if(pending.current===controller){pending.current=null;if(!controller.signal.aborted)setBusy(false)}}}
 function action(id:number,action:'read'|'unread'|'dismiss'){void change(`/me/notifications/${id}`,{method:'PATCH',body:JSON.stringify({action})})}
 return <section className="main-content subpage activity-page"><span className="overline">COMMUNITY / NOTIFICATIONS</span><h1>Notifications<span className="accent">.</span></h1><div className="activity-toolbar"><label>Show<select value={unread?'unread':'all'} onChange={e=>{setUnread(e.target.value==='unread');setPage(1)}}><option value="all">All notifications</option><option value="unread">Unread</option></select></label><button className="secondary-button" disabled={busy} onClick={()=>void change('/me/notifications/read-all',{method:'POST'})}>Mark all as read</button><NavigationLink href="/community/activity" navigate={navigate}>Community activity</NavigationLink></div>{error&&<p role="alert" className="error">{error}</p>}{resource.result.status==='loading'?<p role="status">Loading notifications…</p>:resource.result.status==='error'?<p role="alert">Could not load notifications. <button className="secondary-button" onClick={resource.retry}>Try again</button></p>:data&&<>{data.items.length? <div className="activity-list">{data.items.map(n=><article key={n.id} className={`activity-row ${n.read?'':'notification-unread'}`}><div><strong>{notificationText(n)}</strong>{!n.read&&<span className="activity-unread-label">Unread</span>}<DateLabel value={n.created_at}/><EventLink href={n.href} navigate={navigate} label={n.href==='/community/connections'?'Open connections':'Open film and reviews'}/></div><div className="activity-actions"><button className="secondary-button" disabled={busy} onClick={()=>action(n.id,n.read?'unread':'read')}>{n.read?'Mark unread':'Mark read'}</button><button className="secondary-button" disabled={busy} onClick={()=>action(n.id,'dismiss')}>Dismiss</button></div></article>)}</div>:<div className="empty">No {unread?'unread ':''}notifications.</div>}<CatalogPager page={page} size={data.size} total={data.total} onPage={setPage}/></>}<ActivitySettings request={request} onChange={()=>{refresh();onChange()}}/></section>;
}
export function ActivityPage({request,navigate}:{request:Api;navigate:Navigate}){
 const [page,setPage]=useState(1);const resource=useResource<Page<ActivityEvent>>(request,`/me/activity?page=${page}&size=12`,0,0,true);
 const refresh=resource.retry;
 useVisibleRefresh(refresh);
 const data=resource.result.status==='ready'?resource.result.data:null;
 useEffect(()=>{if(data&&page>Math.max(1,Math.ceil(data.total/data.size)))setPage(Math.max(1,Math.ceil(data.total/data.size)))},[data,page]);
 return <section className="main-content subpage activity-page"><span className="overline">COMMUNITY / ACTIVITY</span><h1>Community activity<span className="accent">.</span></h1><p className="muted">See the reviews and public collections your friends share. Members you follow appear here when they include followers.</p><div className="activity-toolbar"><NavigationLink href="/community" navigate={navigate}>Find members</NavigationLink><NavigationLink href="/notifications" navigate={navigate}>Notifications and preferences</NavigationLink><button className="secondary-button" onClick={refresh}>Refresh</button></div>{resource.result.status==='loading'?<p role="status">Loading activity…</p>:resource.result.status==='error'?<p role="alert">Could not load activity. <button className="secondary-button" onClick={resource.retry}>Try again</button></p>:data&&<>{data.items.length?<div className="activity-list">{data.items.map(event=><article key={event.id} className="activity-row"><div><NavigationLink href={`/members/${event.actor_id}`} navigate={navigate}>{event.actor}</NavigationLink><strong>{event.kind==='review'?'Published a review of ':'Updated a public collection: '}{event.title}</strong>{event.spoiler&&<span className="muted">Review contains spoilers</span>}<DateLabel value={event.created_at}/><EventLink href={event.href} navigate={navigate} label={event.kind==='review'?'Open film and reviews':'Open collection'}/></div></article>)}</div>:<div className="empty">No shared activity yet. Follow members or connect with friends.</div>}<CatalogPager page={page} size={data.size} total={data.total} onPage={setPage}/></>}</section>;
}
function ActivitySettings({request,onChange}:{request:Api;onChange:()=>void}){
 const resource=useResource<Preferences>(request,'/me/activity/preferences');
 return <section className="community-panel"><h2>Activity and notification preferences</h2>{resource.result.status==='loading'?<p role="status">Loading preferences…</p>:resource.result.status==='error'?<p role="alert">Could not load preferences. <button className="secondary-button" onClick={resource.retry}>Try again</button></p>:<PreferenceForm initial={resource.result.data} request={request} onChange={onChange}/>}</section>;
}
function PreferenceForm({initial,request,onChange}:{initial:Preferences;request:Api;onChange:()=>void}){
 const [value,setValue]=useState(initial),[busy,setBusy]=useState(false),[error,setError]=useState(''),[message,setMessage]=useState('');const pending=useRef<AbortController|null>(null);
 useEffect(()=>()=>pending.current?.abort(),[]);
 async function save(){if(pending.current)return;const controller=new AbortController();pending.current=controller;setBusy(true);setError('');setMessage('');try{const result=await request('/me/activity/preferences',{method:'PATCH',body:JSON.stringify(value),signal:controller.signal});if(!controller.signal.aborted){setValue(result);setMessage('Preferences saved.');onChange()}}catch(e){if(!controller.signal.aborted)setError((e as Error).message)}finally{if(pending.current===controller){pending.current=null;if(!controller.signal.aborted)setBusy(false)}}}
 return <form onSubmit={e=>{e.preventDefault();void save()}}><fieldset disabled={busy}><legend>Receive notifications</legend>{(['social','reactions','comments'] as const).map(key=><label key={key} className="community-radio"><input type="checkbox" checked={value[key]} onChange={e=>setValue(v=>({...v,[key]:e.target.checked}))}/>{preferenceLabels[key]}</label>)}</fieldset><fieldset disabled={busy}><legend>Share activity</legend>
 <label>Who can see my shared activity?
   <select value={value.include_followers?'followers':'friends'} onChange={e=>setValue({...value,include_followers:e.target.value==='followers'})}>
     <option value="friends">Friends only</option>
     <option value="followers">Friends and followers</option>
   </select>
 </label>{(['share_reviews','share_collections'] as const).map(key=><label key={key} className="community-radio"><input type="checkbox" checked={value[key]} onChange={e=>setValue(v=>({...v,[key]:e.target.checked}))}/>{preferenceLabels[key]}</label>)}</fieldset><p className="muted">Sharing requires a public profile. Your audience choice applies to previously shared items too. Turning off a category removes its past items from the feed or notification center. Your watched films and ratings stay private.</p><button className="primary" disabled={busy}>{busy?'Saving…':'Save preferences'}</button>{message&&<p role="status">{message}</p>}{error&&<p role="alert" className="error">{error}</p>}</form>;
}
