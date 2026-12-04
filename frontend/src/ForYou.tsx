import {useEffect, useRef, useState, type FormEvent} from 'react';
import {CatalogSkeleton, MovieCard} from './CatalogCards';
import type {Api, Movie} from './catalogTypes';
import type {Navigate} from './NavigationLink';
import {useResource} from './useResource';

type Choice = {id:number; name:string; selected:boolean};
type Pick = Movie & {recommendation_reason:string; recommendation_pages:number};

function GenreForm({request, choices, onSave}:{request:Api; choices:Choice[]; onSave:()=>void}){
  const [selected, setSelected] = useState(() => new Set(choices.filter(g => g.selected).map(g => g.id)));
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState('');
  const pending = useRef<AbortController|null>(null);
  useEffect(() => () => pending.current?.abort(), []);
  function toggle(id:number){
    const next = new Set(selected);
    if(next.has(id)) next.delete(id);
    else next.add(id);
    setSelected(next);
    setMessage('');
  }
  async function save(event:FormEvent){
    event.preventDefault();
    if(pending.current) return;
    const controller = new AbortController();
    pending.current = controller;
    setBusy(true);
    setMessage('');
    try {
      await request('/me/favorite-genres', {
        method:'PUT', body:JSON.stringify({genre_ids:[...selected]}), signal:controller.signal
      });
      if(!controller.signal.aborted){
        setMessage('Favorite genres saved.');
        onSave();
      }
    } catch(error){
      if(!controller.signal.aborted) setMessage((error as Error).message);
    } finally {
      pending.current = null;
      if(!controller.signal.aborted) setBusy(false);
    }
  }
  return <form onSubmit={save}>
    <fieldset disabled={busy}>
      <legend>Choose favorite genres</legend>
      <div className="favorite-genre-options">{choices.map(g =>
        <label key={g.id}><input type="checkbox" checked={selected.has(g.id)}
          disabled={!selected.has(g.id) && selected.size >= 100} onChange={()=>toggle(g.id)}/>{g.name}</label>
      )}</div>
    </fieldset>
    <button className="secondary-button" disabled={busy}>{busy?'Saving…':'Save favorite genres'}</button>
    <p role="status">{message}</p>
  </form>;
}

export function ForYou({request,navigate}:{request:Api;navigate:Navigate}){
  const [mix,setMix] = useState(0);
  const choices = useResource<Choice[]>(request,'/me/favorite-genres');
  const picks = useResource<Pick[]>(request,`/me/recommendations?mix=${mix}`);
  const result = picks.result;
  const [lastPageCount, setLastPageCount] = useState(0);
  const pages = result.status==='ready' ? result.data[0]?.recommendation_pages ?? 0 : lastPageCount;
  useEffect(()=>{
    if(result.status==='ready')setLastPageCount(result.data[0]?.recommendation_pages ?? 0);
  },[result]);

  return <>
    <p className="muted">Find unwatched films based on your favorite genres, ratings, watched films and the people you follow.</p>
    <details className="genre-preferences"><summary>Favorite genres</summary>
      {choices.result.status==='loading'?<p role="status">Loading genres…</p>:
       choices.result.status==='error'?<p role="alert">Could not load genres. <button onClick={choices.retry}>Retry</button></p>:
       choices.result.data.length?<GenreForm request={request} choices={choices.result.data} onSave={()=>{setMix(0);picks.retry()}}/>:
       <p>Genres will appear here as they are added to the catalog.</p>}
    </details>
    {pages>1 && <div className="activity-toolbar">
      <button className="secondary-button" aria-disabled={result.status!=='ready'}
        onClick={()=>{if(result.status==='ready')setMix((mix+1)%pages)}}>Show another selection</button>
    </div>}
    <span role="status" aria-live="polite">{result.status==='loading' ? 'Loading recommendations…' :
      result.status==='ready' && pages>1 ? `Selection ${mix%pages+1} of ${pages}` : ''}</span>
    {result.status==='loading'?<CatalogSkeleton/>:
     result.status==='error'?<div role="alert">Could not load recommendations. <button onClick={picks.retry}>Retry</button></div>:
     result.data.length===0?<p className="empty">There are no unwatched, unrated films left to suggest in this catalog.</p>:
     <>
       <div className="recommendation-grid">{result.data.map(movie=>
         <div key={movie.id}><MovieCard movie={movie} navigate={navigate}/><p className="pick-reason">{movie.recommendation_reason}</p></div>
       )}</div>
     </>}
  </>;
}
