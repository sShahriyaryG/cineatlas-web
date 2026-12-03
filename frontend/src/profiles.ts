export const MAX_AVATAR_BYTES=2*1024*1024;
export const AVATAR_TYPES=['image/jpeg','image/png','image/webp'];
export function avatarError(file:{size:number;type:string}){
 if(!AVATAR_TYPES.includes(file.type))return 'Choose a JPEG, PNG or WebP image.';
 if(file.size===0)return 'The image is empty.';
 if(file.size>MAX_AVATAR_BYTES)return 'Image must be at most 2 MiB.';
 return '';
}
export function avatarSource(value:string|null){return value&&/^data:image\/jpeg;base64,[A-Za-z0-9+/]+={0,2}$/.test(value)?value:undefined;}
export function memberSearchPath(query:string,page:number){const q=query.trim();return q.length<2?null:`/community/members?${new URLSearchParams({q,page:String(page),size:'12'})}`;}
