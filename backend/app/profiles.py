"""Privacy-aware community profiles, independent of catalog people."""
from base64 import b64encode
from io import BytesIO
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool
from PIL import Image, ImageOps, UnidentifiedImageError

from .db import get_db
from .models import User
from .security import authenticate, aware, current_user, now, optional_user
from .social_access import visible_to
from .catalog_lock import lock_catalog

router = APIRouter(prefix='/api', tags=['community profiles'])
MAX_UPLOAD = 2 * 1024 * 1024
MAX_DIMENSION = 4096
AVATAR_SIZE = 256
FORMATS = {'image/jpeg': 'JPEG', 'image/png': 'PNG', 'image/webp': 'WEBP'}


class ProfileUpdate(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    display_name: str = Field(max_length=80)
    bio: str = Field(max_length=1000)
    profile_public: bool

    @field_validator('display_name', 'bio')
    @classmethod
    def no_controls(cls, value):
        if any(ord(c) < 32 and c not in '\n\t' for c in value) or '\x7f' in value:
            raise ValueError('Unsupported control character')
        return value


def identity(user):
    return {'id': user.id, 'username': user.username, 'display_name': user.display_name}


def profile(user, owner=False):
    data = {**identity(user), 'bio': user.bio,
            'avatar': 'data:image/jpeg;base64,' + b64encode(user.avatar).decode('ascii') if user.avatar else None}
    if owner:
        data['profile_public'] = user.profile_public
    return data


@router.get('/me/profile')
def own_profile(user: User = Depends(current_user)):
    return profile(user, owner=True)


@router.patch('/me/profile')
def update_profile(payload: ProfileUpdate, user: User = Depends(current_user), db: Session = Depends(get_db)):
    lock_catalog(db)
    db.refresh(user)
    if not user.is_active: raise HTTPException(401, "Account unavailable")
    for key, value in payload.model_dump().items():
        setattr(user, key, value)
    db.commit()
    return profile(user, owner=True)


@router.get('/community/members')
def members(q: str = Query('', max_length=80), page: int = Query(1, ge=1, le=100000), size: int = Query(12, ge=1, le=24), viewer: User | None = Depends(optional_user), db: Session = Depends(get_db)):
    q = q.strip()
    if len(q) < 2:
        return {'items': [], 'total': 0, 'page': page, 'size': size}
    stmt = select(User).where(User.is_active.is_(True), User.profile_public.is_(True),
                              or_(User.username.icontains(q, autoescape=True), User.display_name.icontains(q, autoescape=True)))
    stmt = visible_to(stmt, User.id, viewer)
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = db.scalars(stmt.order_by(func.lower(User.username), User.id).offset((page-1)*size).limit(size))
    return {'items': [identity(u) for u in rows], 'total': total, 'page': page, 'size': size}


@router.get('/community/members/{user_id}')
def public_profile(user_id: int, viewer: User | None = Depends(optional_user), db: Session = Depends(get_db)):
    user = db.scalar(visible_to(select(User).where(User.id == user_id, User.is_active.is_(True), User.profile_public.is_(True)), User.id, viewer))
    if user is None:
        raise HTTPException(404, 'Profile not available')
    return profile(user)


def normalize_avatar(data: bytes, content_type: str) -> bytes:
    """Never retain original bytes, metadata, animated frames, or external URLs."""
    try:
        with Image.open(BytesIO(data), formats=list(FORMATS.values())) as source:
            if source.format != FORMATS[content_type]:
                raise HTTPException(415, 'Image content does not match its format')
            if max(source.size) > MAX_DIMENSION or min(source.size) < 1:
                raise HTTPException(422, 'Image dimensions must be between 1 and 4096 pixels')
            if getattr(source, 'n_frames', 1) != 1:
                raise HTTPException(422, 'Animated images are not supported')
            source.load()
            image = ImageOps.exif_transpose(source).convert('RGBA')
            image.thumbnail((AVATAR_SIZE, AVATAR_SIZE), Image.Resampling.LANCZOS)
            # Composite onto a fresh canvas; discard every source metadata field.
            canvas = Image.new('RGB', (AVATAR_SIZE, AVATAR_SIZE), (237, 237, 232))
            canvas.paste(image, ((AVATAR_SIZE-image.width)//2, (AVATAR_SIZE-image.height)//2), image)
            output = BytesIO()
            canvas.save(output, format='JPEG', quality=85, optimize=True)
            return output.getvalue()
    except (UnidentifiedImageError, OSError, ValueError, SyntaxError, Image.DecompressionBombError):
        raise HTTPException(422, 'Could not decode a supported image') from None


@router.put('/me/profile/avatar')
async def upload_avatar(request: Request, auth=Depends(authenticate), db: Session = Depends(get_db)):
    content_type = request.headers.get('content-type', '').split(';', 1)[0].strip().lower()
    if content_type not in FORMATS:
        raise HTTPException(415, 'Choose a JPEG, PNG or WebP image')
    length = request.headers.get('content-length')
    if length is not None:
        try:
            if int(length) < 0 or int(length) > MAX_UPLOAD:
                raise HTTPException(413, 'Image must be at most 2 MiB')
        except ValueError:
            raise HTTPException(400, 'Invalid content length') from None
    data = bytearray()
    async for chunk in request.stream():
        if len(data) + len(chunk) > MAX_UPLOAD:
            raise HTTPException(413, 'Image must be at most 2 MiB')
        data.extend(chunk)
    avatar = await run_in_threadpool(normalize_avatar, bytes(data), content_type)
    session, user = auth
    # Recheck after potentially slow decoding, under the account lock.
    target = db.scalar(select(User).where(User.id == user.id).with_for_update().execution_options(populate_existing=True))
    db.refresh(session)
    if not target or not target.is_active or session.revoked_at is not None or aware(session.expires_at) <= now():
        raise HTTPException(401, 'Session expired; sign in again')
    target.avatar = avatar
    db.commit()
    return profile(target, owner=True)


@router.delete('/me/profile/avatar')
def remove_avatar(user: User = Depends(current_user), db: Session = Depends(get_db)):
    user.avatar = None
    db.commit()
    return profile(user, owner=True)
