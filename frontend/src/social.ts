export type SocialKind='followers'|'following'|'friends'|'incoming'|'outgoing'|'blocked'|'people';
export type PublicSocialKind='followers'|'following'|'friends';
export type SocialAction='follow'|'unfollow'|'request'|'accept'|'decline'|'cancel'|'remove'|'block'|'unblock';
export type Relationship={self:boolean;following:boolean;friendship:'none'|'friends'|'incoming'|'outgoing';can_request:boolean};
export type SocialSummary={counts:Record<PublicSocialKind,number>|null;relationship:Relationship|null};
export type SocialPreferences={allow_friend_requests:boolean;relationships_public:boolean};
export type MemberPeer={id:number;username:string;display_name:string;available:boolean};
export type PersonPeer={id:number;name:string};
export const socialKinds:SocialKind[]=['friends','incoming','outgoing','followers','following','people','blocked'];
export const socialLabels:Record<SocialKind,string>={friends:'Friends',incoming:'Incoming requests',outgoing:'Sent requests',followers:'Followers',following:'Following',people:'Cinema professionals',blocked:'Blocked members'};
export const actionLabels:Record<SocialAction,string>={follow:'Follow',unfollow:'Unfollow',request:'Add friend',accept:'Accept',decline:'Decline',cancel:'Cancel request',remove:'Remove friendship',block:'Block',unblock:'Unblock'};
export function profileActions(state:Relationship|null):SocialAction[]{
 if(!state||state.self)return [];
 const result:SocialAction[]=[state.following?'unfollow':'follow'];
 if(state.friendship==='friends')result.push('remove');
 else if(state.friendship==='incoming')result.push('accept','decline');
 else if(state.friendship==='outgoing')result.push('cancel');
 else if(state.can_request)result.push('request');
 return [...result,'block'];
}
export function listActions(kind:SocialKind,available:boolean):SocialAction[]{
 if(kind==='blocked')return ['unblock'];
 if(kind==='people')return [];
 const actions:SocialAction[]=kind==='friends'?['remove']:kind==='incoming'?(available?['accept','decline']:['decline']):kind==='outgoing'?['cancel']:kind==='following'?['unfollow']:[];
 return [...actions,'block'];
}
export function socialListPath(kind:SocialKind,page:number,owner?:number){return `${owner===undefined?'/me/social/lists':`/community/members/${owner}/social`}/${kind}?page=${page}&size=12`;}
