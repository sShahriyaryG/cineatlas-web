import {ActivityPage,NotificationsPage,NotificationBell} from './Activity';
import {MyReviews} from './Interactions';
import './interactions.css';
import {ConnectionsPage} from './Social';
import {CollectionIndex,CollectionDetail,WatchedPage} from './Collections';
import './collections.css';
import React,{useState,useEffect,useCallback,useRef} from 'react';
import{createRoot}from'react-dom/client';
import{Search,Clapperboard,Star,LogOut,LogIn,X,ChevronRight,UserCircle,CheckCircle}from'lucide-react';
import './style.css';
import './design.css';
import './profiles.css';
import {CommunityDirectory,OwnProfile,PublicProfile} from './Profiles';
import {ThemeControl} from './ThemeControl';
import {AdminStudio,EditorStudio} from './Console';
import {DataCredits} from './MovieCredits';
import {SearchFilters, initialSearch, searchError, searchParams, type SearchOptions} from './SearchFilters';
import {parseRoute,moviePath,historyState,newHistoryEntry} from './navigation';
import {useNavigation} from './useNavigation';
import {createSession,replaceSession,sessionRequest,revokeSession,type SessionScope} from './session';
import {SecurityPanel} from './SecurityPanel';
import {NavigationLink} from './NavigationLink';
import {MovieCard,CatalogSkeleton,Poster} from './CatalogCards';
import {MoviePage,PersonPage,PageMessage} from './DetailPages';
import type {Movie,RatedMovie,User,Page} from './catalogTypes';
import {ShellNavigation,Dashboard,LibraryPage} from './ApplicationShell';
import {shellView} from './shell';
import './shell.css';
import './archive.css';
import {ArchiveNavigation,DirectoryPage,ClassificationPage,type BrowseCache} from './DiscoveryDirectory';
import {useGridPaging} from './useGridPaging';
import {pageForOffset} from './gridPaging';
import {hasFilmFilters,type FilterOptions} from './searchOptions';
import {useResource} from './useResource';
import {CatalogPager} from './CatalogPager';
import {GlobalSearch,type GlobalState} from './GlobalSearch';
const API=import.meta.env.VITE_API_URL || `${window.location.protocol}//${window.location.hostname}:8000/api`;
type SessionView={scope:SessionScope;initialUser:User|null;notice:string};
const tokenKey='ca_session_id';
// Old bearer tokens are invalid after migration; never retain them.
localStorage.removeItem('ca_token');
const storedToken=()=>localStorage.getItem(tokenKey)||'';
function SessionRoot(){
 const [session,setSession]=useState<SessionView>(()=>({scope:createSession(storedToken()),initialUser:null,notice:''}));
 const current=useRef(session.scope);
 const transition=useCallback((expected:SessionScope,token:string,user:User|null,notice:string,writeStorage=true)=>{
   if(current.current!==expected||expected.controller.signal.aborted)return null;
   // A different tab may have changed the account before its storage event arrived.
   if(writeStorage&&storedToken()!==expected.token){token=storedToken();user=null;notice='Account changed in another tab';writeStorage=false;}
   if(writeStorage){if(token)localStorage.setItem(tokenKey,token);else localStorage.removeItem(tokenKey);}
   const next=replaceSession(current.current,expected,token);
   if(!next)return null;
   current.current=next;
   window.history.replaceState(historyState(newHistoryEntry(next.id)),'','/');
   setSession({scope:next,initialUser:user,notice});
   window.scrollTo(0,0);
   return next;
 },[]);
 useEffect(()=>{
   const sync=()=>{const token=storedToken();if(token!==current.current.token)transition(current.current,token,null,'Account changed in another tab',false)};
   const storage=(event:StorageEvent)=>{if(event.storageArea===localStorage&&(event.key===tokenKey||event.key===null))sync()};
   const pageshow=(event:PageTransitionEvent)=>{if(event.persisted)sync()};
   window.addEventListener('storage',storage);window.addEventListener('pageshow',pageshow);sync();
   return()=>{window.removeEventListener('storage',storage);window.removeEventListener('pageshow',pageshow)};
 },[transition]);
 const signOut=useCallback((scope:SessionScope)=>{
   const next=transition(scope,'',null,'Signed out locally');
   if(!next)return;
   void revokeSession(API+'/auth/logout',scope.token).then(()=>{
     if(current.current===next&&!next.token)setSession(s=>s.scope===next?{...s,notice:'Signed out'}:s);
   }).catch(()=>{
     if(current.current===next&&!next.token)setSession(s=>s.scope===next?{...s,notice:'Signed out on this device; server sign-out could not be confirmed.'}:s);
   });
 },[transition]);
 return <App key={session.scope.id} session={session} transition={transition} onSignOut={signOut}/>;
}
function App({session,transition,onSignOut}:{session:SessionView;transition:(expected:SessionScope,token:string,user:User|null,notice:string,writeStorage?:boolean)=>SessionScope|null;onSignOut:(scope:SessionScope)=>void}){
 const {scope,initialUser,notice}=session;const token=scope.token;const [user,setUser]=useState<User|null>(initialUser);
 const [featured,setFeatured]=useState<Movie[]>([]);
 const [globalState,setGlobalState]=useState<GlobalState>({query:'',tab:'all',pages:{}});
 const [search,setSearch]=useState<SearchOptions>(initialSearch);
 const changeSearch=(s:SearchOptions)=>{setSearch(s);setPage(1)};
 const grid=useGridPaging('films');const [offset,setOffset]=useState(0);const page=pageForOffset(offset,grid.size);const setPage=(p:number)=>setOffset((p-1)*grid.size);
 const [memberSearch,setMemberSearch]=useState({query:'',page:1});
 const {path,mainRef,navigate,back}=useNavigation(scope.id,scope.controller.signal);const route=parseRoute(path);
 const browseCache=useRef<BrowseCache>(new Map());
 const [authReady,setAuthReady]=useState(!token||!!initialUser);const [authError,setAuthError]=useState('');const [authRetry,setAuthRetry]=useState(0);const [auth,setAuth]=useState<'login'|'register'|null>(null);
 const view=shellView(route,authReady,!!user);
 const [notificationRevision,setNotificationRevision]=useState(0);
 useEffect(()=>{if(route.kind==='home')document.title=`${view==='discover'?'Discover':'Home'} — CineAtlas`},[route.kind,view]);
 const [securityOpen,setSecurityOpen]=useState(false);
 const [filtersExpanded,setFiltersExpanded]=useState(false);
 const [message,setMessage]=useState('');
 const [ratings,setRatings]=useState<RatedMovie[]>([]);const [ratingState,setRatingState]=useState<'loading'|'ready'|'error'>('loading');
 const [watchlist,setWatchlist]=useState<Movie[]>([]);const [recommendations,setRecommendations]=useState<Movie[]>([]);const [watchState,setWatchState]=useState<'loading'|'ready'|'error'>('loading');const [recState,setRecState]=useState<'loading'|'ready'|'error'>('loading');const [collectionRetry,setCollectionRetry]=useState(0);const [catalogRevision,setCatalogRevision]=useState(0);
 const request=useCallback((path:string,options:RequestInit={})=>sessionRequest(scope,API+path,options,()=>{transition(scope,'',null,'Session expired. Please sign in again.')}),[scope,transition]);
 const messageTimer=useRef<number|undefined>(undefined);const notify=useCallback((m:string)=>{if(scope.controller.signal.aborted)return;setMessage(m);window.clearTimeout(messageTimer.current);messageTimer.current=window.setTimeout(()=>setMessage(''),4500)},[scope]);
 useEffect(()=>()=>window.clearTimeout(messageTimer.current),[]);
 useEffect(()=>{if(notice)notify(notice)},[notice,notify]);
 useEffect(()=>{if(!token||initialUser)return;let active=true;const controller=new AbortController();setAuthError('');setAuthReady(false);
 request('/auth/me',{signal:controller.signal}).then(u=>{if(active){setUser(u);setAuthReady(true)}}).catch(()=>{if(active&&!scope.controller.signal.aborted){setAuthError('Could not verify your session. Retry or sign out.')}});
 return()=>{active=false;controller.abort()}},[token,initialUser,request,authRetry,scope]);
 const filterOptions=useResource<FilterOptions>(request,'/directory/filter-options',catalogRevision);
 useEffect(()=>{let active=true;const controller=new AbortController();request('/movies?sort=newest&size=12',{signal:controller.signal}).then(d=>{if(active){const results:Movie[]=d.items;setFeatured([...results.filter(m=>m.poster_url),...results.filter(m=>!m.poster_url)].slice(0,3))}}).catch(()=>{});return()=>{active=false;controller.abort()}},[request,catalogRevision]);
 const films=useResource<Page<Movie>>(request,view==='discover'&&!searchError(search)?'/movies?'+searchParams(search,page,grid.size):null,catalogRevision,250);
 const filmResult=films.result;const loading=filmResult.status==='loading';const movies=filmResult.status==='ready'?filmResult.data.items:[];const total=filmResult.status==='ready'?filmResult.data.total:0;const searchFailure=filmResult.status==='error'?filmResult.message:'';
 useEffect(()=>{if(filmResult.status==='ready'){const last=Math.max(1,Math.ceil(filmResult.data.total/grid.size));if(page>last)setOffset((last-1)*grid.size)}},[filmResult,page,grid.size]);
 useEffect(()=>{let active=true;const controller=new AbortController();if(user){setWatchState('loading');setRecState('loading');setRatingState('loading');request('/me/ratings',{signal:controller.signal}).then(d=>{if(active){setRatings(d);setRatingState('ready')}}).catch(()=>{if(active)setRatingState('error')});request('/me/watchlist',{signal:controller.signal}).then(d=>{if(active){setWatchlist(d);setWatchState('ready')}}).catch(()=>{if(active)setWatchState('error')});request('/me/recommendations',{signal:controller.signal}).then(d=>{if(active){setRecommendations(d);setRecState('ready')}}).catch(()=>{if(active)setRecState('error')})}else{setWatchlist([]);setRecommendations([]);setRatings([]);setRatingState('loading');setWatchState('loading');setRecState('loading')}return()=>{active=false;controller.abort()}},[user?.id,request,catalogRevision,collectionRetry]);
 const watch=async(m:Movie)=>{if(!user){setAuth('login');return}if(watchState!=='ready'){setCollectionRetry(v=>v+1);notify('Refreshing your watchlist. Please try again.');return}const saved=watchlist.some(w=>w.id===m.id);try{await request(`/me/watchlist/${m.id}`,{method:saved?'DELETE':'PUT'});setWatchlist(list=>saved?list.filter(w=>w.id!==m.id):[...list.filter(w=>w.id!==m.id),m]);notify(saved?'Removed from watchlist':'Added to watchlist')}catch(e){notify((e as Error).message)}};
 const updateRating=(result:Movie)=>{setWatchlist(list=>list.map(x=>x.id===result.id?result:x));setRecommendations(list=>list.map(x=>x.id===result.id?result:x));setCatalogRevision(v=>v+1)};
 const movieCard=(m:Movie)=><MovieCard key={m.id} movie={m} navigate={navigate}/>;
 return <div className="app application-shell"><a className="skip-link" href="#content" onClick={e=>{e.preventDefault();mainRef.current?.focus();mainRef.current?.scrollIntoView()}}>Skip to content</a><header className="topbar"><NavigationLink className="brand" href="/" navigate={navigate}><span className="brand-mark"><Clapperboard size={21}/></span>CINE<span>/ATLAS</span></NavigationLink><div className="header-right"><button type="button" className="global-search-launch secondary-button" onClick={()=>navigate('/search')} aria-label="Search entire archive"><Search size={17}/> <span>Search archive</span></button><ThemeControl/>{token&&!user?<><span className="signed-in" role="status">{authError?'Session unverified':'Checking session…'}</span>{authError&&<button className="secondary-button" onClick={()=>setAuthRetry(v=>v+1)}>Retry</button>}<button className="iconbutton" onClick={()=>onSignOut(scope)} aria-label="Sign out"><LogOut size={19}/></button></>:user?<><NotificationBell request={request} navigate={navigate} revision={notificationRevision}/><NavigationLink href="/profile" navigate={navigate} className="signed-in account-security-button" title="My profile" aria-label="My profile"><UserCircle size={17}/>{user.username}</NavigationLink><button className="iconbutton" onClick={()=>onSignOut(scope)} title="Sign out" aria-label="Sign out"><LogOut size={19}/></button></>:<button className="signin" onClick={()=>setAuth('login')}><LogIn size={16}/> Sign in</button>}</div></header>
 <ShellNavigation user={user} view={view} navigate={navigate}/>
 <main id="content" ref={mainRef} tabIndex={-1}>
 {view==='search'&&<GlobalSearch request={request} navigate={navigate} state={globalState} onChange={setGlobalState} revision={catalogRevision}/>}
 {view==='checking-session'&&<section className="main-content" role="status">{authError||'Checking your session…'}</section>}
 {view==='home'&&user&&<Dashboard user={user} watchlist={watchlist} watchState={watchState} ratings={ratings} ratingState={ratingState} recommendations={recommendations} recState={recState} navigate={navigate} retry={()=>setCollectionRetry(v=>v+1)}/>}
 {view==='discover'&&<>{route.kind==='home'&&<section className="hero"><div className="hero-text"><div className="eyebrow">01 / THE CINEMA INDEX</div><h1>Beyond<br/><em>the frame.</em></h1><p>Explore cinema across eras, places and perspectives. Build a collection of stories that stay with you.</p><button className="primary" onClick={()=>document.getElementById('catalog')?.scrollIntoView({behavior:'smooth'})}>Browse the index <ChevronRight size={18}/></button></div>{featured.length>0&&<div className="hero-showcase"><div className="hero-picks">{featured.map(m=><NavigationLink key={m.id} href={moviePath(m.id)} navigate={navigate} className="hero-pick" aria-label={`View ${m.title}`}><Poster title={m.title} src={m.poster_url} id={m.id} eager/><span>{m.title}</span></NavigationLink>)}</div><span className="hero-quote">SELECTION / FROM THE INDEX <span>↗</span></span></div>}</section>}<div className="main-content explore-page" id="catalog" ref={grid.ref}><ArchiveNavigation active="films" navigate={navigate}/><div className="section-title"><div><span className="overline">02 / THE FILM INDEX</span>{route.kind==='home'?<h2>Film index<span className="accent">.</span></h2>:<h1 className="shell-index-title">Film index<span className="accent">.</span></h1>}</div><span className="results" aria-live="polite">{searchError(search)||searchFailure?'':loading?'Searching…':`${total} matching ${total===1?'film':'films'}`}</span></div><SearchFilters request={request} value={search} options={filterOptions.result} retryOptions={filterOptions.retry} onChange={changeSearch} expanded={filtersExpanded} onExpandedChange={setFiltersExpanded}/>{searchError(search)?<div className="empty">Adjust the filter ranges to continue.</div>:loading?<CatalogSkeleton size={grid.size} style={grid.style}/>:searchFailure?<div className="empty" role="alert"><h3>Could not load films</h3><p>{searchFailure}</p><button className="primary" onClick={films.retry}>Try again</button></div>:movies.length?<div className="movie-grid" style={grid.style}>{movies.map(movieCard)}</div>:<div className="empty"><Search size={35}/><h3>{search.q.trim()||hasFilmFilters(search)?'No matching films':'No films in the catalog yet'}</h3>{(search.q.trim()||hasFilmFilters(search))&&<><p>Try a different search or reset your filters.</p><button className="primary" onClick={()=>changeSearch(initialSearch)}>Reset search and filters</button></>}</div>}{!loading&&!searchError(search)&&!searchFailure&&<CatalogPager page={page} total={total} size={grid.size} onPage={setPage}/>}</div></>}
 {view==='reviews'&&(!authReady?<section className="main-content" role="status">{authError||'Checking your session…'}</section>:!user?<section className="main-content empty"><h1>My reviews</h1><button className="primary" onClick={()=>setAuth('login')}>Sign in</button></section>:<MyReviews request={request} user={user} navigate={navigate} onSignIn={()=>setAuth('login')}/>)}
 {(view==='watchlist'||view==='ratings')&&<LibraryPage view={view} user={user} authReady={authReady} authError={authError} watchlist={watchlist} watchState={watchState} ratings={ratings} ratingState={ratingState} navigate={navigate} retry={()=>setCollectionRetry(v=>v+1)} signIn={()=>setAuth('login')} onWatch={watch}/>}
 {['watched','collections','collection'].includes(view)&&(!authReady?<section className="main-content" role="status">{authError||'Checking your session…'}</section>:!user?<section className="main-content empty"><h1>My library</h1><button className="primary" onClick={()=>setAuth('login')}>Sign in</button></section>:view==='watched'?<WatchedPage request={request} navigate={navigate}/>:view==='collections'?<CollectionIndex request={request} navigate={navigate}/>:route.kind==='collection'?<CollectionDetail back={back} key={route.id} id={route.id} request={request} navigate={navigate}/>:null)}
 {route.kind==='public-collection'&&<CollectionDetail back={back} key={`public-${route.id}`} id={route.id} publicView request={request} navigate={navigate}/>}
 {view==='recommended'&&<section className="main-content subpage"><span className="overline">04 / FILM SUGGESTIONS</span><h1 className="shell-index-title">For you<span className="accent">.</span></h1><p className="muted">The current selection uses genres from films rated seven or higher. If there are no such ratings, it suggests films you have not rated from the index.</p>{!authReady?<div className="empty" role="status">{authError||'Checking your session…'}</div>:!user?<div className="empty"><Star size={36}/><h3>Recommendations that feel personal</h3><p>Sign in and rate films to start personalizing your feed.</p><button className="primary" onClick={()=>setAuth('login')}>Sign in</button></div>:recState==='loading'?<CatalogSkeleton/>:recState==='error'?<div className="empty" role="alert">Could not load recommendations.<button className="secondary-button" onClick={()=>setCollectionRetry(v=>v+1)}>Try again</button></div>:recommendations.length?<div className="recommendation-grid">{recommendations.map(movieCard)}</div>:<div className="empty">Nothing to recommend yet. Import movies and rate some favorites.</div>}</section>}
 {view==='admin'&&user?.role==='admin'&&<AdminStudio request={request} onCatalogChange={()=>setCatalogRevision(v=>v+1)}/>}
 {view==='editor'&&(user?.role==='editor'||user?.role==='admin')&&<EditorStudio request={request}/>}
 {route.kind==='movie'&&!authReady&&<section className="main-content" role="status">{authError||'Checking your session…'}</section>}
 {route.kind==='movie'&&authReady&&<MoviePage key={moviePath(route.id)} id={route.id} request={request} navigate={navigate} back={back} user={user} saved={watchlist.some(w=>w.id===route.id)} watchState={user?watchState:'ready'} onSignIn={()=>setAuth('login')} onWatch={watch} onRating={updateRating} notify={notify}/>}
 {route.kind==='directory'&&<DirectoryPage key={path} category={route.category} request={request} navigate={navigate} back={back} cache={browseCache.current}/>}
 {route.kind==='classification'&&<ClassificationPage key={path} category={route.category} id={route.id} request={request} navigate={navigate} back={back} cache={browseCache.current} options={filterOptions.result} retryOptions={filterOptions.retry} revision={catalogRevision}/>}
 {route.kind==='person'&&<PersonPage key={`person-${route.id}`} id={route.id} request={request} navigate={navigate} back={back} signedIn={!!user}/>}
 {(view==='activity'||view==='notifications')&&(!authReady?<section className="main-content" role="status">{authError||'Checking your session…'}</section>:!user?<section className="main-content empty"><h1>{view==='activity'?'Community activity':'Notifications'}</h1><button className="primary" onClick={()=>setAuth('login')}>Sign in</button></section>:view==='activity'?<ActivityPage request={request} navigate={navigate}/>:<NotificationsPage request={request} navigate={navigate} onChange={()=>setNotificationRevision(v=>v+1)}/>)}
 {view==='connections'&&(!authReady?<section className="main-content" role="status">{authError||'Checking your session…'}</section>:user?<ConnectionsPage request={request} navigate={navigate}/>:<section className="main-content subpage"><h1>My connections</h1><p>Sign in to manage your connections.</p><button className="primary" onClick={()=>setAuth('login')}>Sign in</button></section>)}
 {view==='community'&&<CommunityDirectory search={memberSearch} onSearch={setMemberSearch} request={request} navigate={navigate} signedIn={!!user}/>}
 {route.kind==='member'&&<PublicProfile back={back} key={route.id} id={route.id} request={request} navigate={navigate}/>}
 {view==='profile'&&(!authReady?<section className="main-content" role="status">{authError||'Checking your session…'}</section>:user?<OwnProfile request={request} navigate={navigate} onSecurity={()=>setSecurityOpen(true)}/>:<section className="main-content subpage"><h1>My profile</h1><p>Sign in to manage your profile.</p><button className="primary" onClick={()=>setAuth('login')}>Sign in</button></section>)}
 {view==='not-found'&&<PageMessage title="Page not found" description="This page does not exist in CineAtlas." back={back}/>}
 {(view==='admin'||view==='editor')&&(!authReady?<section className="main-content" role="status">{authError||'Checking your session…'}</section>:(view==='admin'?user?.role!=='admin':user?.role!=='admin'&&user?.role!=='editor')&&<PageMessage title="Access restricted" description="This workspace requires an authorized account." back={back}/>)}
 </main><footer><div className="brand small"><span className="brand-mark"><Clapperboard size={15}/></span>CINE<span>/ATLAS</span></div><span>Discover more. Remember every story.</span><DataCredits/><span>Built with Python · React · PostgreSQL</span></footer>
 {user&&securityOpen&&<SecurityPanel username={user.username} request={request} close={()=>setSecurityOpen(false)} onSignedOut={()=>{transition(scope,'',null,'Signed out everywhere or current session ended.')}}/>}
 {auth&&<AuthModal mode={auth} setMode={setAuth} onSubmit={async (payload,signal)=>{const endpoint=auth==='register'?'/auth/register':'/auth/login';const data=await request(endpoint,{method:'POST',headers:{'X-Auth-Transport':'cookie'},body:JSON.stringify(payload),signal});signal.throwIfAborted();if(typeof data.session_id!=='string')throw new Error('Server did not return a session ID');transition(scope,data.session_id,data.user,'Welcome to CineAtlas!')}}/>}
 {message&&<div className="toast" role="status"><CheckCircle size={17}/>{message}</div>}</div>;
}
function AuthModal({mode,setMode,onSubmit}:{mode:'login'|'register';setMode:(m:'login'|'register'|null)=>void;onSubmit:(v:Record<string,string|boolean>,signal:AbortSignal)=>Promise<void>}){const [username,setUsername]=useState('');const[email,setEmail]=useState('');const[password,setPassword]=useState('');const[error,setError]=useState('');const[busy,setBusy]=useState(false);const[remember,setRemember]=useState(false);const dialog=useRef<HTMLDivElement>(null);const pending=useRef<AbortController|null>(null);const close=()=>{pending.current?.abort();setMode(null)};const closeRef=useRef(close);closeRef.current=close;
 useEffect(()=>()=>pending.current?.abort(),[]);
 useEffect(()=>{const prior=document.activeElement instanceof HTMLElement?document.activeElement:null;const overflow=document.body.style.overflow;document.body.style.overflow='hidden';const frame=requestAnimationFrame(()=>dialog.current?.querySelector<HTMLInputElement>('input')?.focus());const handle=(e:KeyboardEvent)=>{if(e.key==='Escape'){e.preventDefault();closeRef.current()}if(e.key==='Tab'&&dialog.current){const elements=Array.from(dialog.current.querySelectorAll<HTMLElement>('button:not(:disabled), input:not(:disabled), a[href], select:not(:disabled), textarea:not(:disabled)'));const first=elements[0],last=elements[elements.length-1];if(!first)return;if(e.shiftKey&&(document.activeElement===first||!dialog.current.contains(document.activeElement))){e.preventDefault();last.focus()}else if(!e.shiftKey&&(document.activeElement===last||!dialog.current.contains(document.activeElement))){e.preventDefault();first.focus()}}};document.addEventListener('keydown',handle);return()=>{cancelAnimationFrame(frame);document.removeEventListener('keydown',handle);document.body.style.overflow=overflow;if(prior?.isConnected)prior.focus()}},[]);
 return <div className="overlay" onMouseDown={e=>{if(e.target===e.currentTarget)close()}}><div ref={dialog} className="authmodal modal" role="dialog" aria-modal="true" aria-label={mode==='login'?'Sign in':'Create account'}><button className="close" onClick={close} aria-label="Close dialog"><X size={20}/></button><div className="brand"><span className="brand-mark"><Clapperboard size={19}/></span>CINE<span>/ATLAS</span></div><h2>{mode==='login'?'Welcome back.':'Join the story.'}</h2><p>{mode==='login'?'Sign in to keep your movie universe close.':'Your next favorite film is waiting.'}</p><form method="post" id={mode==='register'?'register-form':'login-form'} onSubmit={async e=>{e.preventDefault();if(pending.current)return;const fields=new FormData(e.currentTarget);const identifier=String(fields.get('identifier')??'');const submittedPassword=String(fields.get('password')??'');const submittedUsername=String(fields.get('username')??'');const attempt=new AbortController();pending.current=attempt;setBusy(true);setError('');try{await onSubmit(mode==='register'?{username:submittedUsername,email:identifier,password:submittedPassword,remember}:{identifier,password:submittedPassword,remember},attempt.signal)}catch(err){if(!attempt.signal.aborted)setError((err as Error).message)}finally{if(pending.current===attempt){pending.current=null;if(!attempt.signal.aborted)setBusy(false)}}}}>{mode==='register'&&<label>Username<input id="register-username" name="username" autoComplete="username" minLength={3} maxLength={40} pattern="[A-Za-z0-9_]+" required value={username} onChange={e=>setUsername(e.target.value)}/></label>}<label>{mode==='login'?'Email or username':'Email'}<input id={mode==='register'?'register-email':'login-identifier'} name="identifier" autoComplete={mode==='register'?'email':'username'} required type={mode==='register'?'email':'text'} value={email} onChange={e=>setEmail(e.target.value)}/></label><label>Password<input id={mode==='register'?'register-password':'login-password'} name="password" type="password" maxLength={128} autoComplete={mode==='register'?'new-password':'current-password'} required minLength={mode==='register'?10:1} value={password} onChange={e=>setPassword(e.target.value)}/></label><label className="remember-login"><input type="checkbox" checked={remember} onChange={e=>setRemember(e.target.checked)}/> Remember me for 30 days</label>{error&&<p className="error">{error}</p>}<button className="primary auth-submit" disabled={busy}>{busy?'Working...':mode==='login'?'Sign in':'Create account'} <ChevronRight size={17}/></button></form><div className="auth-switch">{mode==='login'?"New to CineAtlas? ":'Already a member? '}<button disabled={busy} onClick={()=>{setMode(mode==='login'?'register':'login');setError('')}}>{mode==='login'?'Create account':'Sign in'}</button></div></div></div>}
createRoot(document.getElementById('root')!).render(<React.StrictMode><SessionRoot/></React.StrictMode>);
