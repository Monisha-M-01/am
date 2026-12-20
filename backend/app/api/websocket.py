"""WebSocket streaming endpoint for real-time simulation snapshots."""

from __future__ import annotations

import logging

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from backend.app.services.simulation_service import SimulationService

logger = logging.getLogger(__name__)
ws_router = APIRouter(tags=["Streaming"])


@ws_router.websocket("/ws/simulation")
async def simulation_stream(websocket: WebSocket) -> None:
    """Push real-time SimulationSnapshot payloads to connected dashboards."""
    service: SimulationService = websocket.app.state.simulation_service
    await service.ws_manager.connect(websocket)
    try:
        # Immediately transmit current state so UI renders honestly on connect
        initial = service.get_snapshot()
        await websocket.send_json(
            {"type": "snapshot", "data": initial.model_dump(mode="json")}
        )
        while True:
            message = await websocket.receive_json()
            action = message.get("action") if isinstance(message, dict) else None
            if action == "ping":
                await websocket.send_json({"type": "pong"})
            elif action == "sync":
                current = service.get_snapshot()
                await websocket.send_json(
                    {"type": "snapshot", "data": current.model_dump(mode="json")}
                )
    except WebSocketDisconnect:
        pass
    except Exception as exc:
        logger.debug("WebSocket closed: %s", exc)
    finally:
        service.ws_manager.disconnect(websocket)
