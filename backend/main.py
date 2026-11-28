import asyncio
import os
import random
import secrets
import string
from dataclasses import dataclass, field

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel


MAX_PLAYERS = 12
MAX_NAME_LENGTH = 24
MAX_DARE_LENGTH = 240
ROOM_CODE_LENGTH = 6
ROOM_CODE_ALPHABET = string.ascii_uppercase + string.digits


@dataclass
class Player:
    player_id: str
    name: str
    is_host: bool = False


@dataclass
class Room:
    code: str
    players: dict[str, Player] = field(default_factory=dict)
    connections: dict[str, WebSocket] = field(default_factory=dict)
    phase: str = "lobby"
    round_number: int = 0
    gandu_id: str | None = None
    dares: dict[str, str] = field(default_factory=dict)
    selected_dare: str | None = None
    approved_by: set[str] = field(default_factory=set)


rooms: dict[str, Room] = {}
room_locks: dict[str, asyncio.Lock] = {}

app = FastAPI(title="Dare Game API")

cors_origins = os.getenv("CORS_ORIGINS", "*")
app.add_middleware(
    CORSMiddleware,
    allow_origins=[origin.strip() for origin in cors_origins.split(",") if origin.strip()],
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type"],
)


class NameRequest(BaseModel):
    name: str


def new_room_code() -> str:
    while True:
        code = "".join(secrets.choice(ROOM_CODE_ALPHABET) for _ in range(ROOM_CODE_LENGTH))
        if code not in rooms:
            return code


def clean_name(name: str) -> str:
    name = name.strip()
    if not name or len(name) > MAX_NAME_LENGTH:
        raise ValueError(f"Name must be between 1 and {MAX_NAME_LENGTH} characters.")
    return name


def reset_round(room: Room) -> None:
    room.phase = "lobby"
    room.gandu_id = None
    room.dares.clear()
    room.selected_dare = None
    room.approved_by.clear()


def all_non_gandu_players_approved(room: Room) -> bool:
    expected = set(room.players) - {room.gandu_id}
    return bool(expected) and expected.issubset(room.approved_by)


def state_for(room: Room, player_id: str) -> dict:
    return {
        "type": "state",
        "room_code": room.code,
        "phase": room.phase,
        "round_number": room.round_number,
        "gandu_id": room.gandu_id,
        "players": [
            {
                "id": player.player_id,
                "name": player.name,
                "is_host": player.is_host,
            }
            for player in room.players.values()
        ],
        "dare_count": len(room.dares),
        "my_dare_submitted": player_id in room.dares,
        "selected_dare": room.selected_dare,
        "approved_count": len(room.approved_by),
        "approval_count": max(0, len(room.players) - (1 if room.gandu_id else 0)),
        "my_approved": player_id in room.approved_by,
    }


async def broadcast_state(room: Room) -> None:
    stale_connections = []
    for player_id, connection in list(room.connections.items()):
        try:
            await connection.send_json(state_for(room, player_id))
        except (RuntimeError, WebSocketDisconnect):
            stale_connections.append(player_id)
    for player_id in stale_connections:
        room.connections.pop(player_id, None)


def action_error(message: str) -> dict:
    return {"type": "error", "message": message}


@app.get("/health")
async def health() -> dict:
    return {"status": "ok"}


@app.post("/api/rooms")
async def create_room(request: NameRequest):
    try:
        name = clean_name(request.name)
    except ValueError as error:
        return JSONResponse(status_code=400, content={"error": str(error)})

    code = new_room_code()
    player_id = secrets.token_urlsafe(18)
    host = Player(player_id=player_id, name=name, is_host=True)
    rooms[code] = Room(code=code, players={player_id: host})
    room_locks[code] = asyncio.Lock()
    return {"room_code": code, "player_id": player_id}


@app.post("/api/rooms/{room_code}/join")
async def join_room(room_code: str, request: NameRequest):
    code = room_code.strip().upper()
    room = rooms.get(code)
    if not room:
        return JSONResponse(status_code=404, content={"error": "Room not found. Check the code and try again."})

    try:
        name = clean_name(request.name)
    except ValueError as error:
        return JSONResponse(status_code=400, content={"error": str(error)})

    async with room_locks[code]:
        if len(room.players) >= MAX_PLAYERS:
            return JSONResponse(status_code=409, content={"error": "This room is full."})
        if room.phase != "lobby":
            return JSONResponse(status_code=409, content={"error": "A round is in progress. Try again after it ends."})
        player_id = secrets.token_urlsafe(18)
        room.players[player_id] = Player(player_id=player_id, name=name)

    await broadcast_state(room)
    return {"room_code": code, "player_id": player_id}


async def send_error(connection: WebSocket, message: str) -> None:
    await connection.send_json(action_error(message))


async def handle_action(room: Room, player_id: str, connection: WebSocket, payload: object) -> None:
    if not isinstance(payload, dict) or not isinstance(payload.get("type"), str):
        await send_error(connection, "Invalid action.")
        return

    player = room.players.get(player_id)
    if not player:
        await send_error(connection, "You are no longer in this room.")
        return

    action = payload["type"]
    async with room_locks[room.code]:
        if action == "start_round":
            if not player.is_host:
                await send_error(connection, "Only the host can start a round.")
                return
            if room.phase != "lobby":
                await send_error(connection, "A round is already in progress.")
                return
            if len(room.players) < 2:
                await send_error(connection, "At least two players are needed to start.")
                return
            room.round_number += 1
            room.gandu_id = random.choice(list(room.players))
            room.phase = "submitting"
            room.dares.clear()
            room.selected_dare = None
            room.approved_by.clear()

        elif action == "submit_dare":
            if room.phase != "submitting":
                await send_error(connection, "Dares can only be submitted during the dare-submission phase.")
                return
            if player_id == room.gandu_id:
                await send_error(connection, "The selected player cannot submit a dare this round.")
                return
            dare = payload.get("dare")
            if not isinstance(dare, str) or not dare.strip() or len(dare.strip()) > MAX_DARE_LENGTH:
                await send_error(connection, f"Dare must be between 1 and {MAX_DARE_LENGTH} characters.")
                return
            room.dares[player_id] = dare.strip()

        elif action == "select_dare":
            if not player.is_host:
                await send_error(connection, "Only the host can draw a dare.")
                return
            if room.phase != "submitting":
                await send_error(connection, "There is no dare draw in progress.")
                return
            if not room.dares:
                await send_error(connection, "Wait for at least one dare to be submitted.")
                return
            room.selected_dare = random.choice(list(room.dares.values()))
            room.phase = "performing"

        elif action == "mark_done":
            if player_id != room.gandu_id or room.phase != "performing":
                await send_error(connection, "Only the selected player can mark the dare as done.")
                return
            room.phase = "approval"
            room.approved_by.clear()
            if all_non_gandu_players_approved(room):
                reset_round(room)

        elif action == "approve":
            if room.phase != "approval":
                await send_error(connection, "Approval is available after the selected player marks the dare as done.")
                return
            if player_id == room.gandu_id:
                await send_error(connection, "The selected player cannot approve their own dare.")
                return
            room.approved_by.add(player_id)
            if all_non_gandu_players_approved(room):
                reset_round(room)

        else:
            await send_error(connection, "Unknown action.")
            return

    await broadcast_state(room)


@app.websocket("/ws/{room_code}/{player_id}")
async def room_socket(websocket: WebSocket, room_code: str, player_id: str):
    code = room_code.strip().upper()
    room = rooms.get(code)
    if not room or player_id not in room.players:
        await websocket.close(code=4004, reason="Room or player not found")
        return

    await websocket.accept()
    room.connections[player_id] = websocket
    await broadcast_state(room)

    try:
        while True:
            try:
                payload = await websocket.receive_json()
            except ValueError:
                await send_error(websocket, "Actions must be valid JSON.")
                continue
            await handle_action(room, player_id, websocket, payload)
    except WebSocketDisconnect:
        pass
    finally:
        async with room_locks[code]:
            if room.connections.get(player_id) is websocket:
                room.connections.pop(player_id, None)
                room.players.pop(player_id, None)
                if room.players:
                    if not any(member.is_host for member in room.players.values()):
                        next(iter(room.players.values())).is_host = True
                    reset_round(room)
                    await broadcast_state(room)
                else:
                    rooms.pop(code, None)
                    room_locks.pop(code, None)
