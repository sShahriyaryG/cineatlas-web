import type {BackNavigation} from './useNavigation';
import {ProfileSocial} from './Social';
import {PublicCollections} from './Collections';
import {useState,useRef,useEffect} from 'react';
import {UserCircle,Users,ShieldCheck} from 'lucide-react';
import type {Api,Page} from './catalogTypes';
import {CommunityBack,NavigationLink,type Navigate} from './NavigationLink';
import {memberPath} from './navigation';
import {useResource} from './useResource';
import {avatarError,avatarSource,memberSearchPath} from './profiles';

type Identity={id:number;username:string;display_name:string};
type Profile=Identity & {bio:string;avatar:string|null};
type PersonalProfile=Profile & {profile_public:boolean};
function Avatar({profile}:{profile:Profile}){
 const src=avatarSource(profile.avatar);
 return <div className="community-avatar">{src?<img src={src} alt=""/>:<UserCircle size={64} aria-hidden="true"/>}</div>;
}
function Heading({profile}:{profile:Profile}){return <div className="community-profile-heading"><Avatar profile={profile}/><div><h1>{profile.display_name||profile.username}<span className="accent">.</span></h1><p className="muted">@{profile.username}</p></div></div>}
export function CommunityDirectory({request,navigate,signedIn,search,onSearch}:{
 request:Api; navigate:Navigate; signedIn:boolean; search:{query:string;page:number};
 onSearch:(search:{query:string;page:number})=>void
}){
 const {query,page}=search;
 const path=memberSearchPath(query,page), resource=useResource<Page<Identity>>(request,path,0,250);
 const data=resource.result.status==='ready'?resource.result.data:null;
 return <section className="main-content subpage community-page"><span className="overline">COMMUNITY / MEMBERS</span><h1 className="shell-index-title">Community<span className="accent">.</span></h1><p className="muted">Find members who have chosen to make their profile public.</p>{signedIn&&<div className="social-actions"><NavigationLink className="secondary-button" href="/community/connections" navigate={navigate}>My connections</NavigationLink><NavigationLink className="secondary-button" href="/community/activity" navigate={navigate}>Activity feed</NavigationLink><NavigationLink className="secondary-button" href="/notifications" navigate={navigate}>Notifications</NavigationLink></div>}<label className="community-search">Search by username or display name<input value={query} maxLength={80} onChange={e=>onSearch({query:e.target.value,page:1})} placeholder="Search members…"/></label>
 {!path?<div className="empty"><Users size={32}/><p>Enter at least two characters to find a member.</p></div>:resource.result.status==='loading'?<p role="status">Searching members…</p>:resource.result.status==='error'?<div role="alert" className="empty">Could not search members. <button className="secondary-button" onClick={resource.retry}>Try again</button></div>:data&&!data.items.length?<div className="empty">No matching public profiles.</div>:data&&<><div className="community-results">{data.items.map(p=><NavigationLink key={p.id} href={memberPath(p.id)} navigate={navigate} className="community-member"><UserCircle size={36} aria-hidden="true"/><div><strong>{p.display_name||p.username}</strong><span>@{p.username}</span></div></NavigationLink>)}</div><div className="community-pagination"><button className="secondary-button" disabled={page<=1} onClick={()=>onSearch({query,page:page-1})}>Previous</button><span>Page {page} of {Math.max(1,Math.ceil(data.total/data.size))}</span><button className="secondary-button" disabled={page*data.size>=data.total} onClick={()=>onSearch({query,page:page+1})}>Next</button></div></>}
 </section>;
}
export function PublicProfile({id,request,navigate,back}:{back:BackNavigation;id:number;request:Api;navigate:Navigate}){
 const resource=useResource<Profile>(request,`/community/members/${id}`);
 return <section className="main-content subpage community-page"><CommunityBack back={back} navigate={navigate} href="/community" label="Find members"/>{resource.result.status==='loading'?<p role="status">Loading profile…</p>:resource.result.status==='error'?<div className="empty" role="status"><h1>{resource.result.notFound?'Profile not available':'Could not load profile'}</h1>{!resource.result.notFound&&<button className="secondary-button" onClick={resource.retry}>Try again</button>}</div>:<><span className="overline">COMMUNITY / PROFILE</span><Heading profile={resource.result.data}/><section className="community-panel"><h2>About</h2><p className="community-bio">{resource.result.data.bio||'This member has not added a bio.'}</p></section><ProfileSocial id={id} request={request} navigate={navigate} onBlocked={()=>navigate("/community")}/><PublicCollections id={id} request={request} navigate={navigate}/></>}</section>;
}
export function OwnProfile({request,navigate,onSecurity}:{request:Api;navigate:Navigate;onSecurity:()=>void}){
 const resource=useResource<PersonalProfile>(request,'/me/profile');
 return <section className="main-content subpage community-page"><span className="overline">ACCOUNT / PERSONAL PROFILE</span>{resource.result.status==='loading'?<p role="status">Loading your profile…</p>:resource.result.status==='error'?<div role="alert" className="empty">Could not load your profile. <button className="secondary-button" onClick={resource.retry}>Try again</button></div>:<ProfileForm initial={resource.result.data} request={request} navigate={navigate}/>}<section className="community-panel"><h2>Connections</h2><p className="muted">Find your friends, followed people, requests and privacy preferences in My connections.</p><NavigationLink href="/community/connections" navigate={navigate}>My connections</NavigationLink></section><section className="community-panel"><h2>Activity and notifications</h2><NavigationLink href="/notifications" navigate={navigate}>Manage notification and activity preferences</NavigationLink></section><section className="community-panel"><h2>Account security</h2><p className="muted">Manage your password and active sessions separately from your public identity.</p><button className="secondary-button" onClick={onSecurity}><ShieldCheck size={18}/> Account security</button></section></section>;
}
function ProfileForm({initial,request,navigate}:{initial:PersonalProfile;request:Api;navigate:Navigate}){
 const [saved,setSaved]=useState(initial),[name,setName]=useState(initial.display_name),[bio,setBio]=useState(initial.bio),[isPublic,setPublic]=useState(initial.profile_public),[busy,setBusy]=useState(false),[error,setError]=useState(''),[message,setMessage]=useState('');
 const pending=useRef<AbortController|null>(null),fileRef=useRef<HTMLInputElement>(null);
 useEffect(()=>()=>pending.current?.abort(),[]);
 async function mutate(path:string,options:RequestInit,success:string,settings=false){
  if(pending.current)return;
  const controller=new AbortController();pending.current=controller;setBusy(true);setError('');setMessage('');
  try{const data:PersonalProfile=await request(path,{...options,signal:controller.signal});if(controller.signal.aborted)return;setSaved(data);if(settings){setName(data.display_name);setBio(data.bio);setPublic(data.profile_public)}setMessage(success)}catch(e){if(!controller.signal.aborted)setError((e as Error).message)}finally{if(pending.current===controller){pending.current=null;if(!controller.signal.aborted)setBusy(false)}}
 }
 return <><Heading profile={saved}/><div className="community-profile-status"><span>{saved.profile_public?'Public profile':'Private profile'}</span>{saved.profile_public&&<NavigationLink href={memberPath(saved.id)} navigate={navigate}>View public profile</NavigationLink>}</div><section className="community-panel"><h2>Profile photo</h2><p className="muted">JPEG, PNG or WebP, up to 2 MiB. Photos are resized and metadata is removed.</p><label>Choose a new photo<input ref={fileRef} disabled={busy} type="file" accept="image/jpeg,image/png,image/webp" onChange={e=>{const file=e.target.files?.[0];if(!file)return;const issue=avatarError(file);if(issue){setError(issue);setMessage('');e.target.value='';return}void mutate('/me/profile/avatar',{method:'PUT',headers:{'Content-Type':file.type},body:file},'Profile photo updated.');e.target.value=''}}/></label>{saved.avatar&&<button disabled={busy} className="secondary-button" onClick={()=>void mutate('/me/profile/avatar',{method:'DELETE'},'Profile photo removed.')}>Remove photo</button>}</section><form className="community-panel" onSubmit={e=>{e.preventDefault();void mutate('/me/profile',{method:'PATCH',body:JSON.stringify({display_name:name,bio,profile_public:isPublic})},'Profile settings saved.',true)}}><h2>Profile details</h2><label>Display name<input value={name} onChange={e=>setName(e.target.value)} maxLength={80} disabled={busy} placeholder={saved.username}/></label><label>Bio<textarea value={bio} onChange={e=>setBio(e.target.value)} maxLength={1000} rows={5} disabled={busy}/><small>{bio.length}/1000</small></label><fieldset disabled={busy}><legend>Profile visibility</legend><label className="community-radio"><input type="radio" name="visibility" checked={!isPublic} onChange={()=>setPublic(false)}/> Private — only you can see your profile details</label><label className="community-radio"><input type="radio" name="visibility" checked={isPublic} onChange={()=>setPublic(true)}/> Public — anyone can find and view your profile</label></fieldset><p className="muted">Your email, password, sessions, watchlist and personal ratings are not shared here. Reviews you publish and their usernames remain public even if your profile is private.</p><button className="primary" disabled={busy}>{busy?'Saving…':'Save profile'}</button></form>{error&&<p className="error" role="alert">{error}</p>}{message&&<p role="status">{message}</p>}</>;
}
