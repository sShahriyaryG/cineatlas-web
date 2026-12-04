export const preferenceLabels={social:'Follows and friend requests',reactions:'Likes on my reviews and comments',comments:'Comments and replies',share_reviews:'Share new reviews with friends and followers',share_collections:'Share public collection updates with friends and followers'} as const;
export type Preferences=Record<keyof typeof preferenceLabels,boolean>;
export const notificationLabels={follow:'followed you.',friend_request:'sent you a friend request.',friend_accepted:'accepted your friend request.',review_like:'liked your review.',comment_like:'liked your comment.',review_comment:'commented on your review.',comment_reply:'replied to your comment.'} as const;
export type Notification={id:number;kind:keyof typeof notificationLabels;actor:string;href:string;created_at:string;read:boolean};
export type ActivityEvent={id:number;kind:'review'|'collection';actor:string;actor_id:number;title:string;href:string;spoiler:boolean;created_at:string};
export function notificationText(n:Notification){return `${n.actor} ${notificationLabels[n.kind]}`;}
export function notificationPath(page:number,unread:boolean){return `/me/notifications?page=${page}&size=12&unread=${unread}`;}
export function eventLink(path:string){return /^\/(movies|collections)\/[1-9]\d*$/.test(path)||path==='/community/connections'?path:null;}
export function unreadLabel(count:number|null){return count===null?'Notifications (count unavailable)':`Notifications (${count} unread)`;}
