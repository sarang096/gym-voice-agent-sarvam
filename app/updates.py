"""Tells open dashboards that something in their gym changed, over a WebSocket.

It only says "changed". The page then loads the data through the normal API, so what an owner
may see is still decided in one place."""
import asyncio
import contextlib

from fastapi import APIRouter, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.concurrency import run_in_threadpool
from sqlalchemy import event
from sqlalchemy.orm import Session

from . import security
from .models import GymOwner, SessionLocal

router = APIRouter()
BUNDLE_SECONDS = 0.3  # a campaign changes many calls at once: tell the page once, not 100 times
_pages: dict[asyncio.Event, tuple[int, asyncio.AbstractEventLoop]] = {}  # every open page, and its gym


def tell(gym_id: int) -> None:
    """Wake this gym's open pages. Works from any thread, because the worker runs in its own."""
    for wake, (gym, loop) in list(_pages.items()):
        if gym == gym_id:
            with contextlib.suppress(RuntimeError):  # the server is shutting down
                loop.call_soon_threadsafe(wake.set)


# Every save goes through these, so no endpoint has to remember to call tell()
@event.listens_for(Session, "after_flush")
def _note_gyms(db: Session, _):
    gyms = {getattr(row, "gym_id", None) for row in (*db.new, *db.dirty, *db.deleted)} - {None}
    db.info.setdefault("changed_gyms", set()).update(gyms)


@event.listens_for(Session, "after_commit")
def _tell_gyms(db: Session):
    if db.in_nested_transaction():
        return  # only a part of the save (an opt-out does this); other connections can't see it yet
    for gym_id in db.info.pop("changed_gyms", ()):
        tell(gym_id)


@event.listens_for(Session, "after_rollback")
def _forget_gyms(db: Session):
    if not db.in_nested_transaction():
        db.info.pop("changed_gyms", None)


def _gym_of(token: str) -> int:
    user = security.owner(f"Bearer {token}")
    with SessionLocal() as db:  # closed right away: an open page must not hold a database connection
        link = db.get(GymOwner, user.id)
    if not link:
        raise HTTPException(403, "no_gym")
    return link.gym_id


@router.websocket("/api/live")
async def live(ws: WebSocket):
    """The page's first message is its sign-in token. Browsers can't send it as a header here, and in the address
    it would end up in logs."""
    await ws.accept()
    try:
        gym_id = await run_in_threadpool(_gym_of, await asyncio.wait_for(ws.receive_text(), timeout=10))
    except WebSocketDisconnect:
        return
    except (HTTPException, TimeoutError, KeyError):  # KeyError: it sent bytes instead of text
        await ws.close(4401)
        return
    wake = asyncio.Event()
    _pages[wake] = (gym_id, asyncio.get_running_loop())
    gone = asyncio.create_task(ws.receive())  # the page sends nothing more, so this ends when it closes
    try:
        await ws.send_text("ready")
        while True:
            changed = asyncio.create_task(wake.wait())
            await asyncio.wait({gone, changed}, return_when=asyncio.FIRST_COMPLETED)
            if gone.done():
                changed.cancel()
                return
            await asyncio.sleep(BUNDLE_SECONDS)
            wake.clear()
            await ws.send_text("changed")
    except (WebSocketDisconnect, RuntimeError):
        pass  # it closed while we were sending
    finally:
        gone.cancel()
        del _pages[wake]
