"""REST fallback and bounded WebSocket sessions, without a third-party provider."""
import asyncio
import json
from uuid import UUID
from fastapi import APIRouter, Depends, HTTPException, Response, WebSocket, WebSocketDisconnect
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool
from app.database import get_db, SessionLocal
from app.security import get_current_driver, get_current_passenger
from app.own_api_service import passenger_snapshot, driver_snapshot
from app.models import User

router = APIRouter(tags=['VEXA Live'])
# Per API process. Each snapshot uses a short-lived DB connection, never an idle transaction.
_slots = asyncio.Semaphore(100)

@router.get('/api/v1/live/passenger/orders/{order_id}')
def passenger_live(order_id: UUID, response: Response, user: User = Depends(get_current_passenger), db: Session = Depends(get_db)):
    response.headers['Cache-Control'] = 'private, no-store'
    return passenger_snapshot(db, user.id, order_id)

from app.live_route49 import RouteUpdate, publish_route

@router.post('/api/v1/live/driver/orders/{order_id}/route')
def driver_route(order_id: UUID, payload: RouteUpdate, response: Response, user: User = Depends(get_current_driver), db: Session = Depends(get_db)):
    response.headers['Cache-Control'] = 'private, no-store'
    publish_route(db, user.id, order_id, payload)
    return {'success': True}

@router.get('/api/v1/live/driver')
def driver_live(response: Response, user: User = Depends(get_current_driver), db: Session = Depends(get_db)):
    response.headers['Cache-Control'] = 'private, no-store'
    return driver_snapshot(db, user.id)


def _snapshot(token, role, order_id):
    with SessionLocal() as db:
        auth = HTTPAuthorizationCredentials(scheme='Bearer', credentials=token)
        user = (get_current_passenger if role == 'passenger' else get_current_driver)(auth, db)
        return passenger_snapshot(db, user.id, order_id) if role == 'passenger' else driver_snapshot(db, user.id)


async def _stream(ws, role, order_id=None):
    # No access token in URLs/logs; require first-frame authentication and recheck every update.
    if _slots.locked():
        await ws.close(code=1013)
        return
    async with _slots:
        await ws.accept()
        try:
            raw = await asyncio.wait_for(ws.receive_text(), 5)
            if len(raw) > 8192:
                await ws.close(code=1009); return
            data = json.loads(raw)
            token = data.get('token') if isinstance(data, dict) else None
            if not isinstance(token, str) or not token or len(token) > 4096:
                await ws.close(code=1008); return
            # Max session lifetime 5 minutes; reconnect with current token.
            previous = None
            for _ in range(100):
                snapshot = await run_in_threadpool(_snapshot, token, role, order_id)
                if snapshot != previous:
                    await asyncio.wait_for(ws.send_json({'type': 'snapshot', 'data': snapshot}), 5)
                    previous = snapshot
                else:
                    await asyncio.wait_for(ws.send_json({'type': 'heartbeat'}), 5)
                if role == 'passenger' and snapshot['status'] in ('completed', 'cancelled', 'no_driver_found'):
                    await ws.close(code=1000); return
                # Read/discard only a close frame; no client commands allowed after authentication.
                try:
                    message = await asyncio.wait_for(ws.receive(), 3)
                    if message['type'] == 'websocket.disconnect': return
                    await ws.close(code=1008); return
                except asyncio.TimeoutError:
                    pass
            await ws.close(code=1000)
        except WebSocketDisconnect:
            return
        except (HTTPException, ValueError, asyncio.TimeoutError):
            await ws.close(code=1008)
        except Exception:
            # Do not disclose server errors or credentials to the client.
            await ws.close(code=1011)

@router.websocket('/api/v1/live/ws/passenger/orders/{order_id}')
async def passenger_stream(ws: WebSocket, order_id: UUID):
    await _stream(ws, 'passenger', order_id)

@router.websocket('/api/v1/live/ws/driver')
async def driver_stream(ws: WebSocket):
    await _stream(ws, 'driver')
