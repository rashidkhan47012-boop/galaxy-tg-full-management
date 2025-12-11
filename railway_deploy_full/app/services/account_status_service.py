"""Service to verify account health by connecting via Telethon."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import datetime
from typing import Iterable, List

import logging

from telethon import functions, types
from telethon.errors import (
    AuthKeyUnregisteredError,
    FloodWaitError,
    UserDeactivatedBanError,
    RPCError,
    FrozenMethodInvalidError,
    UsernameOccupiedError,
)
from telethon.errors.rpcerrorlist import UsernameNotOccupiedError, UsernameInvalidError

from app.data.repository import AccountRepository
from app.data.models import Account
from .telethon_client import TelethonClientFactory

logger = logging.getLogger(__name__)


@dataclass
class AccountStatusResult:
    account_id: int
    status: str
    message: str | None = None


class AccountStatusService:
    def __init__(
        self,
        account_repo: AccountRepository | None = None,
        client_factory: TelethonClientFactory | None = None,
    ) -> None:
        self.account_repo = account_repo or AccountRepository()
        self.client_factory = client_factory or TelethonClientFactory()

    async def check_account(self, account: Account) -> AccountStatusResult:
        try:
            client = await self.client_factory.get_client(account)
            try:
                await client.get_me()
                ping_contact = types.InputPhoneContact(
                    client_id=account.id or 0,
                    phone="+10000000000",
                    first_name="Ping",
                    last_name="Check",
                )
                result = await client(
                    functions.contacts.ImportContactsRequest(contacts=[ping_contact])
                )
                if result.users:
                    delete_ids = [
                        types.InputUser(user.id, user.access_hash)  # type: ignore[arg-type]
                        for user in result.users
                    ]
                    await client(functions.contacts.DeleteContactsRequest(id=delete_ids))
                now = datetime.utcnow()
                self.account_repo.update_status(
                    [account.id],
                    status_text="正常",
                    last_connected_at=now,
                    status_message="连接成功",
                    status_checked_at=now,
                )
                logger.info("Account %s check OK", account.id)
                return AccountStatusResult(account.id or 0, "正常", "连接成功")
            finally:
                await self.client_factory.release(account)
        except AuthKeyUnregisteredError:
            now = datetime.utcnow()
            self.account_repo.update_status(
                [account.id],
                enabled=False,
                status_text="封禁/失效",
                status_message="Session 无效或已封",
                status_checked_at=now,
            )
            logger.warning("Account %s session invalid", account.id)
            return AccountStatusResult(account.id or 0, "封禁/失效", "Session 无效或已封")
        except UserDeactivatedBanError:
            now = datetime.utcnow()
            self.account_repo.update_status(
                [account.id],
                enabled=False,
                status_text="封禁/失效",
                status_message="账号被封禁",
                status_checked_at=now,
            )
            logger.warning("Account %s banned/deactivated", account.id)
            return AccountStatusResult(account.id or 0, "封禁/失效", "账号被封禁")
        except FloodWaitError as exc:
            now = datetime.utcnow()
            self.account_repo.update_status(
                [account.id],
                status_text="等待",
                status_message=f"需等待 {exc.seconds}s",
                status_checked_at=now,
            )
            logger.warning("Account %s flood wait %s s", account.id, exc.seconds)
            return AccountStatusResult(
                account.id or 0,
                "等待",
                f"需等待 {exc.seconds}s 后再连接",
            )
        except FrozenMethodInvalidError:
            now = datetime.utcnow()
            self.account_repo.update_status(
                [account.id],
                status_text="受限",
                status_message="账号被冻结，无法导入联系人",
                status_checked_at=now,
            )
            logger.warning("Account %s frozen: unable to import contacts", account.id)
            return AccountStatusResult(account.id or 0, "受限", "账号被冻结，无法导入联系人")
        except RPCError as exc:
            now = datetime.utcnow()
            self.account_repo.update_status(
                [account.id],
                status_text="错误",
                status_message=str(exc),
                status_checked_at=now,
            )
            logger.error("Account %s RPC error: %s", account.id, exc)
            return AccountStatusResult(account.id or 0, "异常", str(exc))
        except Exception as exc:  # noqa: BLE001
            now = datetime.utcnow()
            self.account_repo.update_status(
                [account.id],
                status_text="网络异常",
                status_message=str(exc),
                status_checked_at=now,
            )
            logger.error("Account %s network error: %s", account.id, exc)
            return AccountStatusResult(account.id or 0, "网络异常", str(exc))

    async def check_accounts(self, account_ids: Iterable[int]) -> List[AccountStatusResult]:
        ids = list(account_ids)
        if not ids:
            return []
        results: List[AccountStatusResult] = []
        for account_id in ids:
            account = self.account_repo.get(account_id)
            if not account:
                continue
            result = await self.check_account(account)
            results.append(result)
        return results

    def check_accounts_sync(self, account_ids: Iterable[int]) -> List[AccountStatusResult]:
        return asyncio.run(self.check_accounts(account_ids))

    async def fill_usernames(self, account_ids: Iterable[int], delay_seconds: float = 1.0) -> dict:
        ids = list(account_ids)
        if not ids:
            return {"updated": 0, "skipped": 0, "errors": 0, "details": []}
        updated = skipped = errors = 0
        details: list[str] = []
        for acc_id in ids:
            account = self.account_repo.get(acc_id)
            if not account:
                skipped += 1
                details.append(f"{acc_id}: 未找到账号")
                continue
            try:
                client = await self.client_factory.get_client(account)
                me = await client.get_me()
                uname = getattr(me, "username", None)
                first = getattr(me, "first_name", None) or ""
                last = getattr(me, "last_name", None) or ""
                display = (first + " " + last).strip() or uname or None
                if uname or display:
                    self.account_repo.update_status([acc_id], username=uname or account.username, display_name=display)
                    updated += 1
                    details.append(f"{acc_id}: {uname or '-'} / {display or '-'}")
                else:
                    skipped += 1
                    details.append(f"{acc_id}: 无用户名/昵称")
            except FloodWaitError as exc:
                errors += 1
                details.append(f"{acc_id}: FloodWait {exc.seconds}s")
                await asyncio.sleep(exc.seconds + 1)
            except (UsernameInvalidError, UsernameNotOccupiedError):
                skipped += 1
                details.append(f"{acc_id}: 无用户名")
            except Exception as exc:  # noqa: BLE001
                errors += 1
                details.append(f"{acc_id}: {exc}")
            finally:
                try:
                    await self.client_factory.release(account)
                except Exception:
                    pass
            await asyncio.sleep(max(0.1, delay_seconds))
        return {"updated": updated, "skipped": skipped, "errors": errors, "details": details}

    async def fill_phones(self, account_ids: Iterable[int], delay_seconds: float = 1.0) -> dict:
        ids = list(account_ids)
        if not ids:
            return {"updated": 0, "skipped": 0, "errors": 0, "details": []}
        updated = skipped = errors = 0
        details: list[str] = []
        for acc_id in ids:
            account = self.account_repo.get(acc_id)
            if not account:
                skipped += 1
                details.append(f"{acc_id}: 未找到账号")
                continue
            if account.phone:
                skipped += 1
                details.append(f"{acc_id}: 已有手机号，跳过")
                continue
            try:
                client = await self.client_factory.get_client(account)
                me = await client.get_me()
                phone = getattr(me, "phone", None)
                first = getattr(me, "first_name", None) or ""
                last = getattr(me, "last_name", None) or ""
                display = (first + " " + last).strip() or account.display_name or phone or account.username
                if phone:
                    self.account_repo.update_status([acc_id], phone=phone, display_name=display)
                    updated += 1
                    details.append(f"{acc_id}: {phone}")
                else:
                    skipped += 1
                    details.append(f"{acc_id}: 无手机号")
            except FloodWaitError as exc:
                errors += 1
                details.append(f"{acc_id}: FloodWait {exc.seconds}s")
                await asyncio.sleep(exc.seconds + 1)
            except Exception as exc:  # noqa: BLE001
                errors += 1
                details.append(f"{acc_id}: {exc}")
            finally:
                try:
                    await self.client_factory.release(account)
                except Exception:
                    pass
            await asyncio.sleep(max(0.1, delay_seconds))
        return {"updated": updated, "skipped": skipped, "errors": errors, "details": details}

    async def fill_display_names(self, account_ids: Iterable[int], delay_seconds: float = 1.0) -> dict:
        ids = list(account_ids)
        if not ids:
            return {"updated": 0, "skipped": 0, "errors": 0, "details": []}
        updated = skipped = errors = 0
        details: list[str] = []
        for acc_id in ids:
            account = self.account_repo.get(acc_id)
            if not account:
                skipped += 1
                details.append(f"{acc_id}: 未找到账号")
                continue
            try:
                client = await self.client_factory.get_client(account)
                me = await client.get_me()
                uname = getattr(me, "username", None)
                first = getattr(me, "first_name", None) or ""
                last = getattr(me, "last_name", None) or ""
                display = (first + " " + last).strip() or uname or None
                if display or uname:
                    self.account_repo.update_status([acc_id], display_name=display, username=uname or account.username)
                    updated += 1
                    details.append(f"{acc_id}: {display or '-'} / {uname or '-'}")
                else:
                    skipped += 1
                    details.append(f"{acc_id}: 无昵称/用户名")
            except FloodWaitError as exc:
                errors += 1
                details.append(f"{acc_id}: FloodWait {exc.seconds}s")
                await asyncio.sleep(exc.seconds + 1)
            except Exception as exc:  # noqa: BLE001
                errors += 1
                details.append(f"{acc_id}: {exc}")
            finally:
                try:
                    await self.client_factory.release(account)
                except Exception:
                    pass
            await asyncio.sleep(max(0.1, delay_seconds))
        return {"updated": updated, "skipped": skipped, "errors": errors, "details": details}

    async def change_usernames(self, mapping: dict[int, str], delay_seconds: float = 1.0) -> dict:
        if not mapping:
            return {"updated": 0, "skipped": 0, "errors": 0, "details": []}
        updated = skipped = errors = 0
        details: list[str] = []
        for acc_id, uname in mapping.items():
            account = self.account_repo.get(acc_id)
            if not account or not uname:
                skipped += 1
                details.append(f"{acc_id}: 无账号或用户名")
                continue
            uname = uname.strip()
            try:
                client = await self.client_factory.get_client(account)
                try:
                    await client(functions.account.UpdateUsernameRequest(username=uname))
                    self.account_repo.update_status([acc_id], username=uname, display_name=account.display_name)
                    updated += 1
                    details.append(f"{acc_id}: 修改为 {uname}")
                finally:
                    await self.client_factory.release(account)
            except FloodWaitError as exc:
                errors += 1
                details.append(f"{acc_id}: FloodWait {exc.seconds}s")
                await asyncio.sleep(exc.seconds + 1)
            except UsernameOccupiedError:
                errors += 1
                details.append(f"{acc_id}: 用户名已被占用")
            except UsernameInvalidError:
                errors += 1
                details.append(f"{acc_id}: 用户名格式无效")
            except RPCError as exc:
                errors += 1
                details.append(f"{acc_id}: {exc}")
            except Exception as exc:  # noqa: BLE001
                errors += 1
                details.append(f"{acc_id}: {exc}")
            await asyncio.sleep(max(0.1, delay_seconds))
        return {"updated": updated, "skipped": skipped, "errors": errors, "details": details}
