"""aiogram holatlarini (buyurtma bosqichlari va h.k.) bazada saqlaydi.

Serverless (Vercel) muhitda xotira har so'rovdan keyin o'chadi,
shuning uchun holat bazada turishi kerak.
"""
import json
from typing import Any, Mapping

from aiogram.fsm.state import State
from aiogram.fsm.storage.base import BaseStorage, StateType, StorageKey

import db


def _key(key: StorageKey) -> str:
    return f"{key.bot_id}:{key.chat_id}:{key.user_id}:{key.thread_id or 0}:{key.destiny}"


class DBStorage(BaseStorage):
    async def set_state(self, key: StorageKey, state: StateType = None) -> None:
        value = state.state if isinstance(state, State) else state
        db.fsm_set_state(_key(key), value)

    async def get_state(self, key: StorageKey) -> str | None:
        row = db.fsm_get(_key(key))
        return row[0] if row else None

    async def set_data(self, key: StorageKey, data: Mapping[str, Any]) -> None:
        db.fsm_set_data(_key(key), dict(data))

    async def get_data(self, key: StorageKey) -> dict[str, Any]:
        row = db.fsm_get(_key(key))
        return json.loads(row[1]) if row and row[1] else {}

    async def close(self) -> None:
        pass
