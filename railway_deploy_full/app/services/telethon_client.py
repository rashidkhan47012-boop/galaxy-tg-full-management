"""Telethon client factory with proxy support."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

from telethon import TelegramClient
from telethon.errors import AuthKeyUnregisteredError

from app.core import settings
from app.data.models import Account, Proxy


class TelethonClientFactory:
    def __init__(self) -> None:
        self._clients: dict[int, TelegramClient] = {}
        self._lock: asyncio.Lock | None = None

    def _key(self, account: Account) -> int:
        return account.id or hash(account.session_path)

    async def get_client(self, account: Account) -> TelegramClient:
        if self._lock is None or self._lock.locked() and self._lock._loop is not asyncio.get_event_loop():  # type: ignore[attr-defined]
            # create lock bound to current loop to avoid cross-loop errors
            self._lock = asyncio.Lock()
        async with self._lock:
            client = self._clients.get(self._key(account))
            if client:
                return client
            client = await self._create_client(account)
            self._clients[self._key(account)] = client
            return client

    async def _create_client(self, account: Account) -> TelegramClient:
        api_id = account.api_id or settings.telegram_api_id
        api_hash = account.api_hash or settings.telegram_api_hash
        if not api_id or not api_hash:
            raise RuntimeError(
                "TELEGRAM_API_ID and TELEGRAM_API_HASH must be configured (global or per account)."
            )
        session_path = Path(account.session_path)
        proxy = self._convert_proxy(account.proxy)
        client = TelegramClient(
            session=str(session_path),
            api_id=api_id,
            api_hash=api_hash,
            proxy=proxy,
            device_model="TG Desktop Monitor",
            system_version="1.0",
            app_version="0.1",
        )
        await client.connect()
        if not await client.is_user_authorized():
            raise AuthKeyUnregisteredError("Session not authorized. Please login via CLI.")
        return client

    def _convert_proxy(self, proxy: Proxy | None) -> Any:
        if not proxy:
            return None
        return (proxy.scheme, proxy.host, proxy.port, True, proxy.username, proxy.password)

    async def release(self, account: Account) -> None:
        async with self._lock:
            client = self._clients.pop(self._key(account), None)
        if client:
            await client.disconnect()

    async def disconnect_all(self) -> None:
        async with self._lock:
            clients = list(self._clients.values())
            self._clients.clear()
        for client in clients:
            await client.disconnect()
            self._clients.clear()
