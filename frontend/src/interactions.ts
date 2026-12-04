export type Reaction='like'|'dislike'|'none';
export type ReactionSummary={likes:number;dislikes:number;my_reaction:Reaction};
export const nextReaction=(current:Reaction,clicked:Exclude<Reaction,'none'>):Reaction=>current===clicked?'none':clicked;
export const reviewSorts=[['recent','Newest'],['oldest','Oldest'],['liked','Most liked'],['discussed','Most discussed']] as const;
export type Comment=ReactionSummary & {id:number;parent_id:number|null;username:string|null;profile_id:number|null;body:string;spoiler:boolean;deleted:boolean;created_at:string;edited:boolean;own:boolean;replies?:Comment[]};
export const canReply=(c:Pick<Comment,'parent_id'|'deleted'>)=>c.parent_id===null&&!c.deleted;
