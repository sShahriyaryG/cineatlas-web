export type Category='genres'|'countries'|'languages'|'tags';
export type Section='overview'|'catalog'|'classifications'|'suggestions'|'members'|'reports'|'audit';
export const CATEGORIES:Category[]=['genres','countries','languages','tags'];
export function compactPage(path:string,query:Record<string,string|number>,size=5):string{
 const p=new URLSearchParams();for(const [key,value] of Object.entries({...query,size})){if(String(value))p.set(key,String(value))}
 return `${path}?${p}`;
}
export function validateConfirmation(input:string,expected:'DELETE'|'MERGE'){return input.trim()===expected;}
export function auditSummary(action:string,label:string){return `${action.replace(/\./g,' · ')} — ${label}`}
