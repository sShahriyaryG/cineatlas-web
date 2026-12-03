export type CollectionSummary={id:number;user_id:number;title:string;description:string;is_public:boolean;created_at:string;count:number;covers:string[]};
export type Membership={watched:boolean;collections:{id:number;title:string;saved:boolean}[]};
export type FilmSort='position'|'title'|'year'|'added'|'rating';
export const collectionPath=(id:number,publicView=false)=>publicView?`/collections/${id}`:`/library/collections/${id}`;
export const collectionApi=(id:number,publicView=false)=>`${publicView?'/community':'/me'}/collections/${id}`;
export function filmQuery(q:string,year:string,sort:FilmSort,page:number){
 const params=new URLSearchParams({q:q.trim(),sort,page:String(page),size:'24'});
 if(year)params.set('year',year);
 return '?'+params.toString();
}
export function yearValid(year:string){return !year||(/^\d{4}$/.test(year)&&Number(year)>=1888&&Number(year)<=2200)}
export function canMove(sort:FilmSort,q:string,year:string){return sort==='position'&&!q.trim()&&!year}
