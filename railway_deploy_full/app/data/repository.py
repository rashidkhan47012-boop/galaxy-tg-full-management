"""High-level CRUD helpers operating on SQLModel entities."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Iterable, Sequence, Dict, List, Set, Tuple

from sqlalchemy.orm import selectinload
from sqlmodel import delete, select

from app.data.database import get_session
from app.data.models import (
    Account,
    Group,
    GroupAccountLink,
    GroupInviteEntry,
    GroupInviteTask,
    GroupCloneEntry,
    GroupCloneTask,
    GroupJoinLog,
    MarketingCampaign,
    MarketingTarget,
    MemberSnapshot,
    MessageActivity,
    MessageStat,
    ActiveUserTask,
    ActiveUserHit,
    ActiveUserProgress,
    PhoneActivityEntry,
    PhoneActivityTask,
    PhoneCheckEntry,
    PhoneCheckTask,
    Proxy,
    KeywordMonitorTask,
    KeywordMonitorHit,
    KeywordMonitorProgress,
    MentionTask,
    MentionHit,
    MentionProgress,
    LinkAnalysisTask,
    LinkAnalysisResult,
    AccountScopeMonitorTask,
    AccountScopeMonitorHit,
    AccountScopeMonitorProgress,
    ImportedGroup,
    AccountJoinedGroup,
    AccountGroupStat,
    ContactEntry,
    PhoneInviteTask,
    PhoneInviteEntry,
)


class AccountRepository:
    def add_or_update(
        self,
        *,
        session_path: str,
        display_name: str | None = None,
        phone: str | None = None,
        api_id: int | None = None,
        api_hash: str | None = None,
    ) -> Account:
        with get_session() as session:
            statement = select(Account).where(Account.session_path == session_path)
            result = session.exec(statement).first()
            if result:
                if display_name:
                    result.display_name = display_name
                if phone:
                    result.phone = phone
                result.touch()
                session.add(result)
            else:
                result = Account(
                    session_path=session_path,
                    display_name=display_name,
                    phone=phone,
                    api_id=api_id,
                    api_hash=api_hash,
                )
                session.add(result)
            session.commit()
            session.refresh(result)
            return result

    def list_accounts(self, *, enabled_only: bool = False, tags: str | None = None) -> Sequence[Account]:
        with get_session() as session:
            statement = select(Account).options(selectinload(Account.proxy))
            if enabled_only:
                statement = statement.where(Account.enabled.is_(True))
            if tags:
                statement = statement.where(Account.tags.contains(tags))
            return list(session.exec(statement))

    def get(self, account_id: int) -> Account | None:
        with get_session() as session:
            statement = (
                select(Account)
                .options(selectinload(Account.proxy))
                .where(Account.id == account_id)
            )
            return session.exec(statement).first()

    def assign_proxy(self, account_id: int, proxy_id: int | None) -> Account | None:
        with get_session() as session:
            account = session.get(Account, account_id)
            if not account:
                return None
            account.proxy_id = proxy_id
            account.touch()
            session.add(account)
            session.commit()
            session.refresh(account)
            return account

    def bulk_assign_proxy(
        self,
        account_ids: Iterable[int],
        proxy_ids: Iterable[int],
    ) -> int:
        accounts = [aid for aid in account_ids]
        proxies = [pid for pid in proxy_ids]
        if not accounts or not proxies:
            return 0
        import random

        random.shuffle(accounts)
        random.shuffle(proxies)

        assigned = 0
        with get_session() as session:
            # 第一轮：尽量让每个代理先绑定 1 个账号
            first_round_count = min(len(accounts), len(proxies))
            for i in range(first_round_count):
                account = session.get(Account, accounts[i])
                if not account:
                    continue
                proxy_id = proxies[i]
                account.proxy_id = proxy_id
                account.touch()
                session.add(account)
                assigned += 1

            remaining_accounts = accounts[first_round_count:]
            # 第二轮：对剩余账号进行轮询分配
            if remaining_accounts:
                proxy_cycle = proxies
                for idx, account_id in enumerate(remaining_accounts):
                    account = session.get(Account, account_id)
                    if not account:
                        continue
                    proxy_id = proxy_cycle[idx % len(proxy_cycle)]
                    account.proxy_id = proxy_id
                    account.touch()
                    session.add(account)
                    assigned += 1
            session.commit()
        return assigned

    def update_status(
        self,
        account_ids: Iterable[int],
        *,
        enabled: bool | None = None,
        tags: str | None = None,
        status_text: str | None = None,
        last_connected_at: datetime | None = None,
        status_message: str | None = None,
        status_checked_at: datetime | None = None,
        username: str | None = None,
        display_name: str | None = None,
        phone: str | None = None,
    ) -> int:
        ids = list(account_ids)
        if not ids:
            return 0
        with get_session() as session:
            statement = select(Account).where(Account.id.in_(ids))
            accounts = list(session.exec(statement))
            for account in accounts:
                if enabled is not None:
                    account.enabled = enabled
                if tags is not None:
                    account.tags = tags
                if status_text is not None:
                    account.status = status_text
                if username is not None:
                    account.username = username
                if display_name is not None:
                    account.display_name = display_name
                if phone is not None:
                    account.phone = phone
                if last_connected_at is not None:
                    account.last_connected_at = last_connected_at
                if status_message is not None:
                    account.status_message = status_message
                if status_checked_at is not None:
                    account.status_checked_at = status_checked_at
                account.touch()
                session.add(account)
            session.commit()
        return len(ids)

    def update_api(self, account_id: int, *, api_id: int | None, api_hash: str | None) -> None:
        with get_session() as session:
            account = session.get(Account, account_id)
            if not account:
                return
            account.api_id = api_id
            account.api_hash = api_hash
            account.touch()
            session.add(account)
            session.commit()

    def bulk_update_usernames(self, mapping: dict[int, str]) -> int:
        if not mapping:
            return 0
        with get_session() as session:
            updated = 0
            for acc_id, uname in mapping.items():
                account = session.get(Account, acc_id)
                if not account or not uname:
                    continue
                account.username = uname
                if not account.display_name:
                    account.display_name = uname
                account.touch()
                session.add(account)
                updated += 1
            session.commit()
        return updated

    def import_usernames(self, rows: Iterable[tuple[str, str]]) -> int:
        """rows: (id_or_phone, username)"""
        with get_session() as session:
            updated = 0
            for key, uname in rows:
                uname = (uname or "").strip()
                if not uname or not key:
                    continue
                account = None
                if key.isdigit():
                    account = session.get(Account, int(key))
                if not account:
                    account = session.exec(
                        select(Account).where(Account.phone == key)
                    ).first()
                if not account:
                    continue
                account.username = uname
                if not account.display_name:
                    account.display_name = uname
                account.touch()
                session.add(account)
                updated += 1
            session.commit()
        return updated

    def delete_accounts(self, account_ids: Iterable[int]) -> int:
        ids = list(account_ids)
        if not ids:
            return 0
        with get_session() as session:
            session.exec(
                delete(GroupAccountLink).where(GroupAccountLink.account_id.in_(ids))
            )
            result = session.exec(delete(Account).where(Account.id.in_(ids)))
            session.commit()
        return len(ids)


class ProxyRepository:
    def bulk_upsert(self, proxies: Iterable[Proxy]) -> list[Proxy]:
        stored: list[Proxy] = []
        with get_session() as session:
            for proxy in proxies:
                statement = select(Proxy).where(
                    Proxy.host == proxy.host, Proxy.port == proxy.port
                )
                current = session.exec(statement).first()
                if current:
                    current.scheme = proxy.scheme
                    current.username = proxy.username
                    current.password = proxy.password
                    current.enabled = proxy.enabled
                    current.tags = proxy.tags
                    current.touch()
                    session.add(current)
                    stored.append(current)
                else:
                    session.add(proxy)
                    stored.append(proxy)
            session.commit()
            for proxy in stored:
                session.refresh(proxy)
        return stored

    def list_all(
        self,
        *,
        enabled_only: bool = False,
        keyword: str | None = None,
        status: str | None = None,
        bound_filter: str | None = None,
    ) -> Sequence[Proxy]:
        with get_session() as session:
            statement = select(Proxy)
            if status == "enabled":
                statement = statement.where(Proxy.enabled.is_(True))
            elif status == "disabled":
                statement = statement.where(Proxy.enabled.is_(False))
            elif enabled_only:
                statement = statement.where(Proxy.enabled.is_(True))
            if keyword:
                statement = statement.where(
                    Proxy.host.contains(keyword) | Proxy.tags.contains(keyword)
                )
            statement = statement.order_by(Proxy.created_at.desc())
            proxies = list(session.exec(statement))

            # fetch bound accounts per proxy
            proxy_ids = [p.id for p in proxies if p.id]
            bound: Dict[int, List[str]] = {}
            if proxy_ids:
                rows = session.exec(
                    select(Account).where(Account.proxy_id.in_(proxy_ids))
                ).all()
                for acc in rows:
                    display = acc.display_name or acc.phone or str(acc.id)
                    bound.setdefault(acc.proxy_id or 0, []).append(display)
            filtered: List[Proxy] = []
            for proxy in proxies:
                acct_list = bound.get(proxy.id or 0, [])
                try:
                    object.__setattr__(proxy, "bound_accounts", acct_list)
                except Exception:
                    # SQLModel models are pydantic-based; fallback to __dict__ injection
                    proxy.__dict__["bound_accounts"] = acct_list
                if bound_filter == "bound" and not acct_list:
                    continue
                if bound_filter == "unbound" and acct_list:
                    continue
                filtered.append(proxy)
            return filtered

    def get(self, proxy_id: int) -> Proxy | None:
        with get_session() as session:
            return session.get(Proxy, proxy_id)

    def create(
        self,
        *,
        scheme: str,
        host: str,
        port: int,
        username: str | None = None,
        password: str | None = None,
        tags: str | None = None,
    ) -> Proxy:
        with get_session() as session:
            statement = select(Proxy).where(Proxy.host == host, Proxy.port == port)
            existing = session.exec(statement).first()
            if existing:
                existing.scheme = scheme
                existing.username = username
                existing.password = password
                existing.tags = tags
                existing.enabled = True
                existing.touch()
                proxy = existing
            else:
                proxy = Proxy(
                    scheme=scheme,
                    host=host,
                    port=port,
                    username=username,
                    password=password,
                    tags=tags,
                )
            session.add(proxy)
            session.commit()
            session.refresh(proxy)
            return proxy

    def update_status(self, proxy_ids: Iterable[int], *, enabled: bool) -> None:
        ids = [pid for pid in proxy_ids if pid]
        if not ids:
            return
        with get_session() as session:
            statement = select(Proxy).where(Proxy.id.in_(ids))
            proxies = list(session.exec(statement))
            for proxy in proxies:
                proxy.enabled = enabled
                proxy.touch()
                session.add(proxy)
            session.commit()

    def delete_proxies(self, proxy_ids: Iterable[int]) -> None:
        ids = [pid for pid in proxy_ids if pid]
        if not ids:
            return
        with get_session() as session:
            session.exec(delete(Proxy).where(Proxy.id.in_(ids)))
            session.commit()

    def update_health(self, proxy_id: int, *, latency_ms: int | None, success: bool) -> None:
        with get_session() as session:
            proxy = session.get(Proxy, proxy_id)
            if not proxy:
                return
            proxy.last_latency_ms = latency_ms
            if success:
                proxy.failure_count = 0
            else:
                proxy.failure_count += 1
            proxy.last_checked_at = datetime.utcnow()
            session.add(proxy)
            session.commit()


class GroupRepository:
    def add_or_get(
        self,
        *,
        invite_link: str | None,
        telegram_id: int | None,
        title: str | None,
    ) -> Group:
        filters = []
        if telegram_id:
            filters.append(Group.telegram_id == telegram_id)
        if invite_link:
            filters.append(Group.invite_link == invite_link)

        with get_session() as session:
            statement = select(Group)
            for filter_clause in filters:
                statement = statement.where(filter_clause)
            result = session.exec(statement).first()
            if result:
                if title:
                    result.title = title
                session.add(result)
            else:
                result = Group(
                    telegram_id=telegram_id,
                    invite_link=invite_link,
                    title=title,
                )
                session.add(result)
            session.commit()
            session.refresh(result)
            return result

    def delete_groups(self, group_ids: Iterable[int]) -> int:
        ids = list(group_ids)
        if not ids:
            return 0
        with get_session() as session:
            session.exec(
                delete(GroupAccountLink).where(GroupAccountLink.group_id.in_(ids))
            )
            session.exec(delete(MemberSnapshot).where(MemberSnapshot.group_id.in_(ids)))
            session.exec(delete(MessageStat).where(MessageStat.group_id.in_(ids)))
            result = session.exec(delete(Group).where(Group.id.in_(ids)))
            session.commit()
        return len(ids)

    def get(self, group_id: int) -> Group | None:
        with get_session() as session:
            return session.get(Group, group_id)

    def list_monitored(self) -> Sequence[Group]:
        with get_session() as session:
            statement = select(Group).options(selectinload(Group.accounts)).where(Group.monitored.is_(True))
            return list(session.exec(statement))

    def list_all(self) -> Sequence[Group]:
        with get_session() as session:
            statement = select(Group).options(selectinload(Group.accounts))
            return list(session.exec(statement))

    def link_account(self, group_id: int, account_id: int) -> GroupAccountLink:
        with get_session() as session:
            statement = select(GroupAccountLink).where(
                GroupAccountLink.group_id == group_id,
                GroupAccountLink.account_id == account_id,
            )
            link = session.exec(statement).first()
            if not link:
                link = GroupAccountLink(group_id=group_id, account_id=account_id)
            session.add(link)
            session.commit()
            session.refresh(link)
            return link

    def record_message_stat(
        self, group_id: int, message_count: int, unique_users: int
    ) -> MessageStat:
        stat = MessageStat(
            group_id=group_id,
            message_count=message_count,
            unique_users=unique_users,
        )
        with get_session() as session:
            session.add(stat)
            session.commit()
            session.refresh(stat)
            return stat

    def get_last_message_id(self, group_id: int) -> int:
        with get_session() as session:
            statement = (
                select(MessageActivity.message_id)
                .where(MessageActivity.group_id == group_id)
                .order_by(MessageActivity.message_id.desc())
            )
            result = session.exec(statement).first()
            return result or 0

    def record_message_activity(
        self,
        *,
        group_id: int,
        message_id: int,
        sender_id: int,
        username: str | None,
        display_name: str | None,
        text_excerpt: str | None,
        message_date: datetime,
    ) -> MessageActivity | None:
        with get_session() as session:
            statement = select(MessageActivity).where(
                MessageActivity.group_id == group_id,
                MessageActivity.message_id == message_id,
            )
            existing = session.exec(statement).first()
            if existing:
                return existing
            activity = MessageActivity(
                group_id=group_id,
                message_id=message_id,
                sender_id=sender_id,
                username=username,
                display_name=display_name,
                text_excerpt=text_excerpt,
                message_date=message_date,
            )
            session.add(activity)
            group = session.get(Group, group_id)
            if group:
                group.last_message_at = message_date
                session.add(group)
            session.commit()
            session.refresh(activity)
            return activity

    def record_member_snapshot(
        self,
        *,
        group_id: int,
        user_id: int,
        username: str | None,
        display_name: str | None,
        last_active_at: datetime | None,
    ) -> MemberSnapshot:
        snapshot = MemberSnapshot(
            group_id=group_id,
            user_id=user_id,
            username=username,
            display_name=display_name,
            last_active_at=last_active_at,
        )
        with get_session() as session:
            session.add(snapshot)
            session.commit()
            session.refresh(snapshot)
            return snapshot

    def clear_history(self) -> None:
        with get_session() as session:
            session.exec(delete(MessageStat))
            session.exec(delete(MemberSnapshot))
            session.exec(delete(MessageActivity))
            session.commit()

    def cleanup_retention(self, retention_days: int) -> None:
        cutoff = datetime.utcnow() - timedelta(days=retention_days)
        with get_session() as session:
            session.exec(
                delete(MessageActivity).where(MessageActivity.message_date < cutoff)
            )
            session.exec(
                delete(MemberSnapshot).where(MemberSnapshot.recorded_at < cutoff)
            )
            session.exec(
                delete(MessageStat).where(MessageStat.captured_at < cutoff)
            )
            session.commit()

    def list_active_users(
        self,
        group_id: int,
        *,
        window_minutes: int = 120,
        skip_bots: bool = True,
        limit: int = 500,
    ) -> list[MessageActivity]:
        cutoff = datetime.utcnow() - timedelta(minutes=window_minutes)
        with get_session() as session:
            statement = (
                select(MessageActivity)
                .where(
                    MessageActivity.group_id == group_id,
                    MessageActivity.message_date >= cutoff,
                )
                .order_by(MessageActivity.message_date.desc())
            )
            activities = list(session.exec(statement))
        results: dict[int, MessageActivity] = {}
        for activity in activities:
            username = (activity.username or "").lower()
            display_name = (activity.display_name or "").lower()
            if skip_bots and (username.endswith("bot") or display_name.endswith("bot")):
                continue
            if activity.sender_id not in results:
                results[activity.sender_id] = activity
            if len(results) >= limit:
                break
        return list(results.values())


class PhoneCheckRepository:
    def create_task(self, name: str, phone_numbers: list[str]) -> PhoneCheckTask:
        numbers = [num.strip() for num in phone_numbers if num.strip()]
        task = PhoneCheckTask(name=name or "号码检测任务", total_numbers=len(numbers))
        with get_session() as session:
            session.add(task)
            session.commit()
            session.refresh(task)
            entries = [
                PhoneCheckEntry(task_id=task.id, phone_number=number, status="pending")
                for number in numbers
            ]
            if entries:
                session.add_all(entries)
                session.commit()
        return task

    def list_tasks(self) -> list[PhoneCheckTask]:
        with get_session() as session:
            return list(session.exec(select(PhoneCheckTask).order_by(PhoneCheckTask.created_at.desc())))

    def get_task(self, task_id: int) -> PhoneCheckTask | None:
        with get_session() as session:
            return session.get(PhoneCheckTask, task_id)

    def list_entries(
        self,
        *,
        task_id: int,
        status: str | None = None,
        limit: int = 100,
    ) -> list[PhoneCheckEntry]:
        with get_session() as session:
            statement = select(PhoneCheckEntry).where(PhoneCheckEntry.task_id == task_id)
            if status:
                statement = statement.where(PhoneCheckEntry.status == status)
            statement = statement.order_by(PhoneCheckEntry.id).limit(limit)
            return list(session.exec(statement))

    def assign_entry(self, entry_id: int, account_id: int) -> None:
        with get_session() as session:
            entry = session.get(PhoneCheckEntry, entry_id)
            if not entry:
                return
            entry.account_id = account_id
            entry.status = "processing"
            session.add(entry)
            session.commit()

    def update_entry_result(
        self,
        *,
        entry_id: int,
        status: str,
        account_id: int,
        username: str | None,
        first_name: str | None,
        last_name: str | None,
        error_message: str | None = None,
    ) -> None:
        with get_session() as session:
            entry = session.get(PhoneCheckEntry, entry_id)
            if not entry:
                return
            entry.status = status
            entry.account_id = account_id
            entry.username = username
            entry.first_name = first_name
            entry.last_name = last_name
            entry.error_message = error_message
            entry.checked_at = datetime.utcnow()
            session.add(entry)
            task = session.get(PhoneCheckTask, entry.task_id)
            if task:
                processed_entries = list(
                    session.exec(
                        select(PhoneCheckEntry.id).where(
                            PhoneCheckEntry.task_id == task.id,
                            PhoneCheckEntry.status.in_(["found", "not_found", "error"]),
                        )
                    )
                )
                task.processed_numbers = len(processed_entries)
                pending_exists = session.exec(
                    select(PhoneCheckEntry.id).where(
                        PhoneCheckEntry.task_id == task.id,
                        PhoneCheckEntry.status == "pending",
                    )
                ).first()
                if not pending_exists:
                    task.status = "completed"
                    task.completed_at = datetime.utcnow()
                else:
                    task.status = "in_progress"
                session.add(task)
            session.commit()

    def delete_tasks(self, task_ids: list[int]) -> int:
        ids = [tid for tid in task_ids if tid]
        if not ids:
            return 0
        with get_session() as session:
            session.exec(delete(PhoneInviteEntry).where(PhoneInviteEntry.task_id.in_(ids)))
            session.exec(delete(PhoneInviteTask).where(PhoneInviteTask.id.in_(ids)))
            session.commit()
        return len(ids)

    def clear_all(self) -> None:
        with get_session() as session:
            session.exec(delete(PhoneCheckEntry))
            session.exec(delete(PhoneCheckTask))
            session.commit()

    def delete_tasks(self, task_ids: list[int]) -> int:
        ids = [task_id for task_id in task_ids if task_id]
        if not ids:
            return 0
        with get_session() as session:
            session.exec(delete(PhoneCheckEntry).where(PhoneCheckEntry.task_id.in_(ids)))
            session.exec(delete(PhoneCheckTask).where(PhoneCheckTask.id.in_(ids)))
            session.commit()
        return len(ids)


class PhoneInviteRepository:
    def create_task(
        self,
        *,
        name: str,
        target_group: str,
        phones: list[str],
        delay_min: int = 1,
        delay_max: int = 3,
        batch_size: int = 1,
        per_account_limit: int = 50,
        per_group_limit: int = 500,
        stop_on_risk: bool = True,
        risk_on_flood: bool = True,
        risk_on_rpc_error: bool = True,
    ) -> PhoneInviteTask:
        numbers = [p.strip() for p in phones if p.strip()]
        task = PhoneInviteTask(
            name=name or "手机号邀请任务",
            target_group=target_group,
            total_numbers=len(numbers),
            delay_min=delay_min,
            delay_max=delay_max,
            batch_size=batch_size,
            per_account_limit=per_account_limit,
            per_group_limit=per_group_limit,
            stop_on_risk=stop_on_risk,
            risk_on_flood=risk_on_flood,
            risk_on_rpc_error=risk_on_rpc_error,
        )
        with get_session() as session:
            session.add(task)
            session.commit()
            session.refresh(task)
            entries = [
                PhoneInviteEntry(task_id=task.id, phone_number=number, status="pending")
                for number in numbers
            ]
            if entries:
                session.add_all(entries)
                session.commit()
        return task

    def list_tasks(self) -> list[PhoneInviteTask]:
        with get_session() as session:
            statement = select(PhoneInviteTask).order_by(PhoneInviteTask.created_at.desc())
            return list(session.exec(statement))

    def get_task(self, task_id: int) -> PhoneInviteTask | None:
        with get_session() as session:
            return session.get(PhoneInviteTask, task_id)

    def list_entries(
        self,
        *,
        task_id: int,
        status: str | None = None,
        limit: int = 500,
    ) -> list[PhoneInviteEntry]:
        with get_session() as session:
            statement = select(PhoneInviteEntry).where(PhoneInviteEntry.task_id == task_id)
            if status:
                statement = statement.where(PhoneInviteEntry.status == status)
            statement = statement.order_by(PhoneInviteEntry.id).limit(limit)
            return list(session.exec(statement))

    def assign_entry(self, entry_id: int, account_id: int) -> None:
        with get_session() as session:
            entry = session.get(PhoneInviteEntry, entry_id)
            if not entry:
                return
            entry.account_id = account_id
            entry.status = "processing"
            session.add(entry)
            session.commit()

    def update_entry_result(
        self,
        *,
        entry_id: int,
        status: str,
        account_id: int,
        user_id: int | None = None,
        username: str | None = None,
        access_hash: int | None = None,
        error_message: str | None = None,
    ) -> None:
        with get_session() as session:
            entry = session.get(PhoneInviteEntry, entry_id)
            if not entry:
                return
            entry.status = status
            entry.account_id = account_id
            entry.user_id = user_id
            entry.username = username
            entry.access_hash = access_hash
            entry.invited_at = datetime.utcnow()
            entry.error_message = error_message
            session.add(entry)
            task = session.get(PhoneInviteTask, entry.task_id)
            if task:
                processed = session.exec(
                    select(PhoneInviteEntry.id).where(
                        PhoneInviteEntry.task_id == task.id,
                        PhoneInviteEntry.status.in_(["success", "error", "skipped"]),
                    )
                ).all()
                task.processed_numbers = len(processed)
                pending = session.exec(
                    select(PhoneInviteEntry.id).where(
                        PhoneInviteEntry.task_id == task.id, PhoneInviteEntry.status == "pending"
                    )
                ).first()
                if not pending:
                    task.status = "completed"
                    task.completed_at = datetime.utcnow()
                else:
                    task.status = "in_progress"
                session.add(task)
            session.commit()


class PhoneActivityRepository:
    def create_task(self, name: str, phone_numbers: list[str]) -> PhoneActivityTask:
        numbers = [num.strip() for num in phone_numbers if num.strip()]
        task = PhoneActivityTask(
            name=name or "活跃检测任务",
            total_numbers=len(numbers),
        )
        with get_session() as session:
            session.add(task)
            session.commit()
            session.refresh(task)
            entries = [
                PhoneActivityEntry(task_id=task.id, phone_number=number, status="pending")
                for number in numbers
            ]
            if entries:
                session.add_all(entries)
                session.commit()
        return task

    def get_task(self, task_id: int) -> PhoneActivityTask | None:
        with get_session() as session:
            return session.get(PhoneActivityTask, task_id)

    def delete_tasks(self, task_ids: list[int]) -> int:
        if not task_ids:
            return 0
        with get_session() as session:
            session.exec(delete(PhoneActivityEntry).where(PhoneActivityEntry.task_id.in_(task_ids)))
            session.exec(delete(PhoneActivityTask).where(PhoneActivityTask.id.in_(task_ids)))
            session.commit()
        return len(task_ids)

    def list_tasks(self) -> list[PhoneActivityTask]:
        with get_session() as session:
            statement = select(PhoneActivityTask).order_by(PhoneActivityTask.created_at.desc())
            return list(session.exec(statement))

    def list_entries(
        self,
        *,
        task_id: int,
        status: str | None = None,
        limit: int = 500,
    ) -> list[PhoneActivityEntry]:
        with get_session() as session:
            statement = select(PhoneActivityEntry).where(PhoneActivityEntry.task_id == task_id)
            if status:
                statement = statement.where(PhoneActivityEntry.status == status)
            statement = statement.order_by(PhoneActivityEntry.id).limit(limit)
            return list(session.exec(statement))

    def assign_entry(self, entry_id: int, account_id: int) -> None:
        with get_session() as session:
            entry = session.get(PhoneActivityEntry, entry_id)
            if not entry:
                return
            entry.account_id = account_id
            entry.status = "processing"
            session.add(entry)
            session.commit()

    def update_entry_result(
        self,
        *,
        entry_id: int,
        status: str,
        account_id: int,
        user_id: int | None,
        username: str | None,
        first_name: str | None,
        last_name: str | None,
        last_seen: datetime | None,
        was_recently_online: bool,
        error_message: str | None = None,
        status_label: str | None = None,
    ) -> None:
        with get_session() as session:
            entry = session.get(PhoneActivityEntry, entry_id)
            if not entry:
                return
            entry.status = status
            entry.account_id = account_id
            entry.user_id = user_id
            entry.username = username
            entry.first_name = first_name
            entry.last_name = last_name
            entry.last_seen = last_seen
            entry.was_recently_online = was_recently_online
            entry.error_message = error_message
            entry.status_label = status_label
            entry.checked_at = datetime.utcnow()
            session.add(entry)
            task = session.get(PhoneActivityTask, entry.task_id)
            if task:
                completed = list(
                    session.exec(
                        select(PhoneActivityEntry.id).where(
                            PhoneActivityEntry.task_id == task.id,
                            PhoneActivityEntry.status.in_(["found", "not_found", "error"]),
                        )
                    )
                )
                task.processed_numbers = len(completed)
                has_pending = session.exec(
                    select(PhoneActivityEntry.id).where(
                        PhoneActivityEntry.task_id == task.id,
                        PhoneActivityEntry.status == "pending",
                    )
                ).first()
                task.status = "completed" if not has_pending else "in_progress"
                if task.status == "completed":
                    task.completed_at = datetime.utcnow()
            session.add(task)
            session.commit()


class GroupInviteRepository:
    def create_task(
        self,
        *,
        name: str,
        target_group: str,
        users: list[dict],
        delay_min: int = 1,
        delay_max: int = 3,
        batch_size: int = 1,
        per_account_limit: int = 50,
        per_group_limit: int = 500,
        stop_on_risk: bool = True,
        risk_on_flood: bool = True,
        risk_on_rpc_error: bool = True,
    ) -> GroupInviteTask:
        task = GroupInviteTask(
            name=name or "群邀请任务",
            target_group=target_group,
            total_users=len(users),
            delay_min=delay_min,
            delay_max=delay_max,
            batch_size=batch_size,
            per_account_limit=per_account_limit,
            per_group_limit=per_group_limit,
            stop_on_risk=stop_on_risk,
            risk_on_flood=risk_on_flood,
            risk_on_rpc_error=risk_on_rpc_error,
        )
        with get_session() as session:
            session.add(task)
            session.commit()
            session.refresh(task)
            entries = [
                GroupInviteEntry(
                    task_id=task.id,
                    user_id=user.get("user_id") or 0,
                    username=user.get("username"),
                    display_name=user.get("display_name"),
                    source_group=user.get("source_group"),
                    access_hash=user.get("access_hash"),
                    status="pending",
                )
                for user in users
            ]
            if entries:
                session.add_all(entries)
                session.commit()
        return task

    def list_tasks(self) -> list[GroupInviteTask]:
        with get_session() as session:
            statement = select(GroupInviteTask).order_by(GroupInviteTask.created_at.desc())
            return list(session.exec(statement))

    def get_task(self, task_id: int) -> GroupInviteTask | None:
        with get_session() as session:
            return session.get(GroupInviteTask, task_id)

    def list_entries(
        self,
        *,
        task_id: int,
        status: str | None = None,
        limit: int = 500,
    ) -> list[GroupInviteEntry]:
        with get_session() as session:
            statement = select(GroupInviteEntry).where(GroupInviteEntry.task_id == task_id)
            if status:
                statement = statement.where(GroupInviteEntry.status == status)
            statement = statement.order_by(GroupInviteEntry.id).limit(limit)
            return list(session.exec(statement))

    def assign_entry(self, entry_id: int, account_id: int) -> None:
        with get_session() as session:
            entry = session.get(GroupInviteEntry, entry_id)
            if not entry:
                return
            entry.account_id = account_id
            entry.status = "inviting"
            session.add(entry)
            session.commit()

    def update_entry_identity(
        self,
        entry_id: int,
        *,
        user_id: int | None = None,
        access_hash: int | None = None,
        username: str | None = None,
        display_name: str | None = None,
    ) -> None:
        if (
            access_hash is None
            and not username
            and not display_name
            and user_id is None
        ):
            return
        with get_session() as session:
            entry = session.get(GroupInviteEntry, entry_id)
            if not entry:
                return
            if user_id is not None:
                entry.user_id = user_id
            if access_hash is not None:
                entry.access_hash = access_hash
            if username:
                entry.username = username
            if display_name:
                entry.display_name = display_name
            session.add(entry)
            session.commit()

    def update_entry_result(
        self,
        *,
        entry_id: int,
        status: str,
        account_id: int,
        error_message: str | None = None,
    ) -> None:
        with get_session() as session:
            entry = session.get(GroupInviteEntry, entry_id)
            if not entry:
                return
            entry.status = status
            entry.account_id = account_id
            entry.error_message = error_message
            entry.invited_at = datetime.utcnow()
            session.add(entry)
            task = session.get(GroupInviteTask, entry.task_id)
            if task:
                finished = list(
                    session.exec(
                        select(GroupInviteEntry.id).where(
                            GroupInviteEntry.task_id == task.id,
                            GroupInviteEntry.status.in_(["success", "error", "skipped"]),
                        )
                    )
                )
                task.processed_users = len(finished)
                has_pending = session.exec(
                    select(GroupInviteEntry.id).where(
                        GroupInviteEntry.task_id == task.id,
                        GroupInviteEntry.status.in_(["pending", "inviting"]),
                    )
                ).first()
                task.status = "completed" if not has_pending else "in_progress"
                if task.status == "completed":
                    task.completed_at = datetime.utcnow()
                session.add(task)
            session.commit()

    def delete_tasks(self, task_ids: list[int]) -> int:
        if not task_ids:
            return 0
        with get_session() as session:
            session.exec(
                delete(GroupInviteEntry).where(GroupInviteEntry.task_id.in_(task_ids))
            )
            session.exec(delete(GroupInviteTask).where(GroupInviteTask.id.in_(task_ids)))
            session.commit()
        return len(task_ids)


class GroupCloneRepository:
    def create_task(
        self,
        *,
        source_group_id: int | None,
        target_group: str,
        users: list[dict],
        skip_bots: bool,
        skip_empty_usernames: bool,
        recent_minutes: int,
        delay_min: int,
        delay_max: int,
        batch_size: int,
        per_account_limit: int,
    ) -> GroupCloneTask:
        task = GroupCloneTask(
            source_group_id=source_group_id,
            target_group=target_group,
            skip_bots=skip_bots,
            skip_empty_usernames=skip_empty_usernames,
            recent_minutes=recent_minutes,
            total_users=len(users),
            delay_min=delay_min,
            delay_max=delay_max,
            batch_size=batch_size,
            per_account_limit=per_account_limit,
        )
        with get_session() as session:
            session.add(task)
            session.commit()
            session.refresh(task)
            entries = [
                GroupCloneEntry(
                    task_id=task.id,
                    user_id=user["user_id"],
                    access_hash=user.get("access_hash"),
                    username=user.get("username"),
                    display_name=user.get("display_name"),
                    status="pending",
                )
                for user in users
            ]
            if entries:
                session.add_all(entries)
                session.commit()
        return task

    def list_tasks(self) -> list[GroupCloneTask]:
        with get_session() as session:
            statement = select(GroupCloneTask).order_by(GroupCloneTask.created_at.desc())
            return list(session.exec(statement))

    def get_task(self, task_id: int) -> GroupCloneTask | None:
        with get_session() as session:
            return session.get(GroupCloneTask, task_id)

    def list_entries(
        self,
        task_id: int,
        *,
        status: str | None = None,
        limit: int = 500,
    ) -> list[GroupCloneEntry]:
        with get_session() as session:
            statement = select(GroupCloneEntry).where(GroupCloneEntry.task_id == task_id)
            if status:
                statement = statement.where(GroupCloneEntry.status == status)
            statement = statement.order_by(GroupCloneEntry.id).limit(limit)
            return list(session.exec(statement))

    def assign_entry(self, entry_id: int, account_id: int) -> None:
        with get_session() as session:
            entry = session.get(GroupCloneEntry, entry_id)
            if not entry:
                return
            entry.account_id = account_id
            entry.status = "inviting"
            session.add(entry)
            session.commit()

    def update_entry_access(
        self,
        entry_id: int,
        *,
        access_hash: int | None = None,
        username: str | None = None,
        display_name: str | None = None,
    ) -> None:
        with get_session() as session:
            entry = session.get(GroupCloneEntry, entry_id)
            if not entry:
                return
            if access_hash is not None:
                entry.access_hash = access_hash
            if username:
                entry.username = username
            if display_name:
                entry.display_name = display_name
            session.add(entry)
            session.commit()

    def update_entry_result(
        self,
        entry_id: int,
        *,
        status: str,
        account_id: int,
        error_message: str | None = None,
    ) -> None:
        with get_session() as session:
            entry = session.get(GroupCloneEntry, entry_id)
            if not entry:
                return
            entry.status = status
            entry.account_id = account_id
            entry.error_message = error_message
            entry.invited_at = datetime.utcnow()
            session.add(entry)
            task = session.get(GroupCloneTask, entry.task_id)
            if task:
                processed = list(
                    session.exec(
                        select(GroupCloneEntry.id).where(
                            GroupCloneEntry.task_id == task.id,
                            GroupCloneEntry.status.in_(["success", "error"]),
                        )
                    )
                )
                task.processed_users = len(processed)
                pending = session.exec(
                    select(GroupCloneEntry.id).where(
                        GroupCloneEntry.task_id == task.id,
                        GroupCloneEntry.status.in_(["pending", "inviting"]),
                    )
                ).first()
                task.status = "completed" if not pending else "in_progress"
                if task.status == "completed":
                    task.updated_at = datetime.utcnow()
                session.add(task)
            session.commit()

    def delete_tasks(self, task_ids: list[int]) -> int:
        if not task_ids:
            return 0
        with get_session() as session:
            session.exec(delete(GroupCloneEntry).where(GroupCloneEntry.task_id.in_(task_ids)))
            session.exec(delete(GroupCloneTask).where(GroupCloneTask.id.in_(task_ids)))
            session.commit()
        return len(task_ids)


class GroupJoinRepository:
    def add_log(
        self,
        *,
        account_id: int,
        target: str,
        action: str,
        status: str,
        message: str | None = None,
        group_name: str | None = None,
    ) -> GroupJoinLog:
        log = GroupJoinLog(
            account_id=account_id,
            target=target,
            action=action,
            status=status,
            message=message,
            group_name=group_name,
        )
        with get_session() as session:
            session.add(log)
            session.commit()
            session.refresh(log)
            return log

    def list_logs(self, limit: int = 200) -> list[GroupJoinLog]:
        with get_session() as session:
            statement = select(GroupJoinLog).order_by(GroupJoinLog.created_at.desc()).limit(limit)
            return list(session.exec(statement))

    def clear_logs(self) -> None:
        with get_session() as session:
            session.exec(delete(GroupJoinLog))
            session.commit()


class MarketingRepository:
    """Persistence helpers for marketing campaigns and targets."""

    def create_campaign(
        self,
        *,
        name: str,
        message_template: str | None,
        delay_min: int,
        delay_max: int,
        per_group_limit: int,
        per_account_limit: int,
        daily_window: str,
        account_ids: list[int] | None,
    ) -> MarketingCampaign:
        payload = MarketingCampaign(
            name=name or "群营销计划",
            message_template=message_template,
            delay_min=delay_min,
            delay_max=delay_max,
            per_group_limit=per_group_limit,
            per_account_limit=per_account_limit,
            daily_window=daily_window,
            account_ids=",".join(str(a) for a in account_ids) if account_ids else None,
        )
        with get_session() as session:
            session.add(payload)
            session.commit()
            session.refresh(payload)
            return payload

    def list_campaigns(self) -> list[MarketingCampaign]:
        with get_session() as session:
            statement = select(MarketingCampaign).order_by(MarketingCampaign.created_at.desc())
            return list(session.exec(statement))

    def get_campaign(self, campaign_id: int) -> MarketingCampaign | None:
        with get_session() as session:
            return session.get(MarketingCampaign, campaign_id)

    def delete_campaigns(self, campaign_ids: Iterable[int]) -> int:
        ids = [cid for cid in campaign_ids if cid]
        if not ids:
            return 0
        with get_session() as session:
            session.exec(delete(MarketingTarget).where(MarketingTarget.campaign_id.in_(ids)))
            session.exec(delete(MarketingCampaign).where(MarketingCampaign.id.in_(ids)))
            session.commit()
        return len(ids)

    def update_campaign(
        self,
        campaign_id: int,
        *,
        name: str | None = None,
        message_template: str | None = None,
        delay_min: int | None = None,
        delay_max: int | None = None,
        per_group_limit: int | None = None,
        per_account_limit: int | None = None,
        daily_window: str | None = None,
        account_ids: list[int] | None = None,
        status: str | None = None,
    ) -> MarketingCampaign | None:
        with get_session() as session:
            campaign = session.get(MarketingCampaign, campaign_id)
            if not campaign:
                return None
            if name is not None:
                campaign.name = name
            if message_template is not None:
                campaign.message_template = message_template
            if delay_min is not None:
                campaign.delay_min = delay_min
            if delay_max is not None:
                campaign.delay_max = delay_max
            if per_group_limit is not None:
                campaign.per_group_limit = per_group_limit
            if per_account_limit is not None:
                campaign.per_account_limit = per_account_limit
            if daily_window is not None:
                campaign.daily_window = daily_window
            if account_ids is not None:
                campaign.account_ids = ",".join(str(a) for a in account_ids) if account_ids else None
            if status is not None:
                campaign.status = status
            campaign.touch()
            session.add(campaign)
            session.commit()
            session.refresh(campaign)
            return campaign

    def add_targets(self, campaign_id: int, links: Iterable[str], account_ids: list[int] | None = None) -> dict:
        """Add unique links to campaign; returns counts and new ids."""
        cleaned: list[str] = []
        seen: Set[str] = set()
        for link in links:
            norm = (link or "").strip()
            if not norm:
                continue
            norm = norm.rstrip("/")
            if norm in seen:
                continue
            seen.add(norm)
            cleaned.append(norm)
        if not cleaned:
            return {"added": 0, "duplicates": 0}
        with get_session() as session:
            existing = {
                row[0]
                for row in session.exec(
                    select(MarketingTarget.group_link).where(
                        MarketingTarget.campaign_id == campaign_id
                    )
                )
            }
            to_insert: list[MarketingTarget] = []
            duplicates = 0
            for link in cleaned:
                if link in existing:
                    duplicates += 1
                    continue
                group = session.exec(select(Group).where(Group.invite_link == link)).first()
                if not group:
                    group = Group(invite_link=link, title=None)
                    session.add(group)
                    session.commit()
                    session.refresh(group)
                value = ",".join(str(a) for a in account_ids) if account_ids else None
                target = MarketingTarget(
                    campaign_id=campaign_id,
                    group_id=group.id,
                    group_link=link,
                    title=group.title,
                    account_ids=value,
                )
                to_insert.append(target)
            if to_insert:
                session.add_all(to_insert)
                session.commit()
            return {"added": len(to_insert), "duplicates": duplicates, "ids": [t.id for t in to_insert if t.id]}

    def list_targets(self, campaign_id: int, limit: int = 500) -> list[MarketingTarget]:
        with get_session() as session:
            statement = (
                select(MarketingTarget)
                .where(MarketingTarget.campaign_id == campaign_id)
                .order_by(MarketingTarget.id.desc())
                .limit(limit)
            )
            return list(session.exec(statement))

    def update_target_status(
        self,
        target_ids: Iterable[int],
        *,
        status: str,
        error_message: str | None = None,
        next_send_at: datetime | None = None,
        mark_sent: bool = False,
        increment_fail: bool = False,
    ) -> int:
        ids = [tid for tid in target_ids if tid]
        if not ids:
            return 0
        with get_session() as session:
            statement = select(MarketingTarget).where(MarketingTarget.id.in_(ids))
            targets = list(session.exec(statement))
            for target in targets:
                target.status = status
                target.last_error = error_message
                if mark_sent:
                    target.attempts += 1
                    target.last_sent_at = datetime.utcnow()
                if increment_fail:
                    target.fail_count += 1
                if next_send_at is not None:
                    target.next_send_at = next_send_at
                session.add(target)
            session.commit()
        return len(ids)

    def reset_targets(self, campaign_id: int) -> int:
        with get_session() as session:
            statement = select(MarketingTarget).where(MarketingTarget.campaign_id == campaign_id)
            targets = list(session.exec(statement))
            for target in targets:
                target.status = "pending"
                target.attempts = 0
                target.last_error = None
                target.last_sent_at = None
                target.next_send_at = None
                session.add(target)
            session.commit()
            return len(targets)

    def update_target_accounts(self, target_ids: Iterable[int], account_ids: list[int] | None) -> int:
        ids = [tid for tid in target_ids if tid]
        if not ids:
            return 0
        value = ",".join(str(a) for a in account_ids) if account_ids else None
        with get_session() as session:
            statement = select(MarketingTarget).where(MarketingTarget.id.in_(ids))
            targets = list(session.exec(statement))
            for target in targets:
                target.account_ids = value
                session.add(target)
            session.commit()
            return len(targets)


class ActiveUserRepository:
    """Persistence for active user monitoring tasks and hits."""

    def create_task(
        self,
        *,
        name: str,
        group_links: str,
        account_ids: list[int],
        poll_interval: int = 10,
        poll_limit: int = 50,
        recent_minutes: int = 60,
        ignore_bots: bool = True,
        ignore_empty_bio: bool = True,
        username_dedup: bool = False,
        bio_request_delay: int = 0,
        flood_wait_padding: int = 3,
    ) -> ActiveUserTask:
        payload = ActiveUserTask(
            name=name or "活跃用户监控",
            group_links=group_links.strip(),
            account_ids=",".join(str(a) for a in account_ids) if account_ids else None,
            poll_interval=max(3, poll_interval),
            poll_limit=max(1, poll_limit),
            recent_minutes=max(1, recent_minutes),
            ignore_bots=ignore_bots,
            ignore_empty_bio=ignore_empty_bio,
            username_dedup=username_dedup,
            bio_request_delay=max(0, bio_request_delay),
            max_concurrent_groups=1,
            flood_wait_padding=max(0, flood_wait_padding),
            status="running",
        )
        with get_session() as session:
            session.add(payload)
            session.commit()
            session.refresh(payload)
            return payload

    def list_tasks(self, status: str | None = None) -> list[ActiveUserTask]:
        with get_session() as session:
            statement = select(ActiveUserTask).order_by(ActiveUserTask.created_at.desc())
            if status:
                statement = statement.where(ActiveUserTask.status == status)
            return list(session.exec(statement))

    def update_task(
        self,
        task_id: int,
        *,
        status: str | None = None,
        group_links: str | None = None,
        account_ids: list[int] | None = None,
        poll_interval: int | None = None,
        poll_limit: int | None = None,
        recent_minutes: int | None = None,
        ignore_bots: bool | None = None,
        ignore_empty_bio: bool | None = None,
        username_dedup: bool | None = None,
        bio_request_delay: int | None = None,
        flood_wait_padding: int | None = None,
    ) -> ActiveUserTask | None:
        with get_session() as session:
            task = session.get(ActiveUserTask, task_id)
            if not task:
                return None
            if status is not None:
                task.status = status
            if group_links is not None:
                task.group_links = group_links.strip()
            if account_ids is not None:
                task.account_ids = ",".join(str(a) for a in account_ids) if account_ids else None
            if poll_interval is not None:
                task.poll_interval = max(1, poll_interval)
            if poll_limit is not None:
                task.poll_limit = max(1, poll_limit)
            if recent_minutes is not None:
                task.recent_minutes = max(1, recent_minutes)
            if ignore_bots is not None:
                task.ignore_bots = ignore_bots
            if ignore_empty_bio is not None:
                task.ignore_empty_bio = ignore_empty_bio
            if username_dedup is not None:
                task.username_dedup = username_dedup
            if bio_request_delay is not None:
                task.bio_request_delay = max(0, bio_request_delay)
            # legacy compatibility: ensure column has a value
            if task.max_concurrent_groups is None:
                task.max_concurrent_groups = 1
            if flood_wait_padding is not None:
                task.flood_wait_padding = max(0, flood_wait_padding)
            task.touch()
            session.add(task)
            session.commit()
            session.refresh(task)
            return task

    def delete_tasks(self, task_ids: Iterable[int]) -> int:
        ids = [tid for tid in task_ids if tid]
        if not ids:
            return 0
        with get_session() as session:
            session.exec(delete(ActiveUserHit).where(ActiveUserHit.task_id.in_(ids)))
            session.exec(delete(ActiveUserProgress).where(ActiveUserProgress.task_id.in_(ids)))
            session.exec(delete(ActiveUserTask).where(ActiveUserTask.id.in_(ids)))
            session.commit()
        return len(ids)

    def add_hits(self, hits: list[ActiveUserHit]) -> int:
        if not hits:
            return 0
        with get_session() as session:
            session.add_all(hits)
            session.commit()
        return len(hits)

    def list_hits(self, task_id: int, limit: int | None = 200) -> list[ActiveUserHit]:
        with get_session() as session:
            statement = (
                select(ActiveUserHit)
                .where(ActiveUserHit.task_id == task_id)
                .order_by(ActiveUserHit.captured_at.desc())
            )
            if limit:
                statement = statement.limit(limit)
            return list(session.exec(statement))

    def existing_message_ids(self, task_id: int, group_link: str, message_ids: Iterable[int]) -> set[int]:
        ids = [mid for mid in message_ids if mid]
        if not ids:
            return set()
        with get_session() as session:
            statement = (
                select(ActiveUserHit.message_id)
                .where(
                    ActiveUserHit.task_id == task_id,
                    ActiveUserHit.group_link == group_link,
                    ActiveUserHit.message_id.in_(ids),
                )
            )
            return {row[0] for row in session.exec(statement)}

    def get_progress(self, task_id: int) -> dict[str, int]:
        with get_session() as session:
            statement = select(ActiveUserProgress).where(ActiveUserProgress.task_id == task_id)
            rows = session.exec(statement).all()
            return {row.group_link: row.last_message_id for row in rows}

    def update_progress(self, task_id: int, updates: dict[str, int]) -> None:
        if not updates:
            return
        with get_session() as session:
            for group_link, last_id in updates.items():
                if not group_link:
                    continue
                row = (
                    session.exec(
                        select(ActiveUserProgress).where(
                            ActiveUserProgress.task_id == task_id,
                            ActiveUserProgress.group_link == group_link,
                        )
                    )
                    .first()
                )
                if not row:
                    row = ActiveUserProgress(
                        task_id=task_id,
                        group_link=group_link,
                        last_message_id=last_id,
                    )
                else:
                    row.last_message_id = max(row.last_message_id or 0, last_id)
                session.add(row)
            session.commit()

    def existing_usernames(self, task_id: int) -> set[str]:
        with get_session() as session:
            statement = select(ActiveUserHit.username).where(
                ActiveUserHit.task_id == task_id, ActiveUserHit.username.is_not(None)
            )
            return {row[0] for row in session.exec(statement) if row[0]}


class AccountScopeMonitorRepository:
    """Persistence for account-scoped keyword/bio monitoring."""

    def create_task(
        self,
        *,
        name: str,
        keywords: str,
        account_ids: list[int],
        poll_interval: int = 10,
        poll_limit: int = 50,
        recent_minutes: int = 60,
        case_sensitive: bool = False,
        whole_word: bool = False,
        use_regex: bool = False,
        ignore_bots: bool = True,
        monitor_messages: bool = True,
        monitor_bio: bool = True,
        bio_request_delay: int = 0,
        flood_wait_padding: int = 3,
        dialogs_refresh_minutes: int = 20,
    ) -> AccountScopeMonitorTask:
        payload = AccountScopeMonitorTask(
            name=name or "账号范围监控",
            keywords=keywords.strip(),
            account_ids=",".join(str(a) for a in account_ids) if account_ids else None,
            poll_interval=max(1, poll_interval),
            poll_limit=max(1, poll_limit),
            recent_minutes=max(1, recent_minutes),
            case_sensitive=case_sensitive,
            whole_word=whole_word,
            use_regex=use_regex,
            ignore_bots=ignore_bots,
            monitor_messages=monitor_messages,
            monitor_bio=monitor_bio,
            bio_request_delay=max(0, bio_request_delay),
            flood_wait_padding=max(0, flood_wait_padding),
            dialogs_refresh_minutes=max(1, dialogs_refresh_minutes),
            status="running",
        )
        with get_session() as session:
            session.add(payload)
            session.commit()
            session.refresh(payload)
            return payload

    def list_tasks(self, status: str | None = None) -> list[AccountScopeMonitorTask]:
        with get_session() as session:
            statement = select(AccountScopeMonitorTask).order_by(AccountScopeMonitorTask.created_at.desc())
            if status:
                statement = statement.where(AccountScopeMonitorTask.status == status)
            return list(session.exec(statement))

    def update_task(
        self,
        task_id: int,
        *,
        name: str | None = None,
        status: str | None = None,
        keywords: str | None = None,
        account_ids: list[int] | None = None,
        poll_interval: int | None = None,
        poll_limit: int | None = None,
        recent_minutes: int | None = None,
        case_sensitive: bool | None = None,
        whole_word: bool | None = None,
        use_regex: bool | None = None,
        ignore_bots: bool | None = None,
        monitor_messages: bool | None = None,
        monitor_bio: bool | None = None,
        bio_request_delay: int | None = None,
        flood_wait_padding: int | None = None,
        dialogs_refresh_minutes: int | None = None,
    ) -> AccountScopeMonitorTask | None:
        with get_session() as session:
            task = session.get(AccountScopeMonitorTask, task_id)
            if not task:
                return None
            if name is not None:
                task.name = name
            if status is not None:
                task.status = status
            if keywords is not None:
                task.keywords = keywords.strip()
            if account_ids is not None:
                task.account_ids = ",".join(str(a) for a in account_ids) if account_ids else None
            if poll_interval is not None:
                task.poll_interval = max(1, poll_interval)
            if poll_limit is not None:
                task.poll_limit = max(1, poll_limit)
            if recent_minutes is not None:
                task.recent_minutes = max(1, recent_minutes)
            if case_sensitive is not None:
                task.case_sensitive = case_sensitive
            if whole_word is not None:
                task.whole_word = whole_word
            if use_regex is not None:
                task.use_regex = use_regex
            if ignore_bots is not None:
                task.ignore_bots = ignore_bots
            if monitor_messages is not None:
                task.monitor_messages = monitor_messages
            if monitor_bio is not None:
                task.monitor_bio = monitor_bio
            if bio_request_delay is not None:
                task.bio_request_delay = max(0, bio_request_delay)
            if flood_wait_padding is not None:
                task.flood_wait_padding = max(0, flood_wait_padding)
            if dialogs_refresh_minutes is not None:
                task.dialogs_refresh_minutes = max(1, dialogs_refresh_minutes)
            task.touch()
            session.add(task)
            session.commit()
            session.refresh(task)
            return task

    def delete_tasks(self, task_ids: Iterable[int]) -> int:
        ids = [tid for tid in task_ids if tid]
        if not ids:
            return 0
        with get_session() as session:
            session.exec(delete(AccountScopeMonitorHit).where(AccountScopeMonitorHit.task_id.in_(ids)))
            session.exec(delete(AccountScopeMonitorProgress).where(AccountScopeMonitorProgress.task_id.in_(ids)))
            session.exec(delete(AccountScopeMonitorTask).where(AccountScopeMonitorTask.id.in_(ids)))
            session.commit()
        return len(ids)

    def add_hits(self, hits: list[AccountScopeMonitorHit]) -> int:
        if not hits:
            return 0
        with get_session() as session:
            session.add_all(hits)
            session.commit()
        return len(hits)

    def list_hits(self, task_id: int, limit: int = 200) -> list[AccountScopeMonitorHit]:
        with get_session() as session:
            statement = (
                select(AccountScopeMonitorHit)
                .where(AccountScopeMonitorHit.task_id == task_id)
                .order_by(AccountScopeMonitorHit.hit_at.desc())
                .limit(limit)
            )
            return list(session.exec(statement))

    def existing_message_ids(
        self,
        task_id: int,
        account_id: int,
        group_ref: str,
        message_ids: Iterable[int],
    ) -> set[int]:
        ids = [mid for mid in message_ids if mid]
        if not ids:
            return set()
        with get_session() as session:
            statement = (
                select(AccountScopeMonitorHit.message_id)
                .where(
                    AccountScopeMonitorHit.task_id == task_id,
                    AccountScopeMonitorHit.account_id == account_id,
                    AccountScopeMonitorHit.group_ref == group_ref,
                    AccountScopeMonitorHit.message_id.in_(ids),
                )
            )
            return {row[0] for row in session.exec(statement)}

    def existing_bio_senders(
        self,
        task_id: int,
        account_id: int,
        sender_ids: Iterable[int],
    ) -> set[int]:
        ids = [sid for sid in sender_ids if sid]
        if not ids:
            return set()
        with get_session() as session:
            statement = (
                select(AccountScopeMonitorHit.sender_id)
                .where(
                    AccountScopeMonitorHit.task_id == task_id,
                    AccountScopeMonitorHit.account_id == account_id,
                    AccountScopeMonitorHit.hit_type == "bio",
                    AccountScopeMonitorHit.sender_id.in_(ids),
                )
            )
            rows = session.exec(statement).all()
            return {row[0] if isinstance(row, tuple) else row for row in rows if row}

    def existing_bio_sender_set(self, task_id: int, account_id: int) -> set[int]:
        with get_session() as session:
            statement = (
                select(AccountScopeMonitorHit.sender_id)
                .where(
                    AccountScopeMonitorHit.task_id == task_id,
                    AccountScopeMonitorHit.account_id == account_id,
                    AccountScopeMonitorHit.hit_type == "bio",
                )
            )
            rows = session.exec(statement).all()
            return {row[0] if isinstance(row, tuple) else row for row in rows if row}

    def get_progress(self, task_id: int) -> dict[tuple[int, str], int]:
        with get_session() as session:
            statement = select(AccountScopeMonitorProgress).where(AccountScopeMonitorProgress.task_id == task_id)
            rows = session.exec(statement).all()
            return {(row.account_id, row.group_ref): row.last_message_id for row in rows}

    def update_progress(self, task_id: int, updates: dict[tuple[int, str], int]) -> None:
        if not updates:
            return
        with get_session() as session:
            for (account_id, group_ref), last_id in updates.items():
                if not group_ref or not account_id:
                    continue
                row = (
                    session.exec(
                        select(AccountScopeMonitorProgress).where(
                            AccountScopeMonitorProgress.task_id == task_id,
                            AccountScopeMonitorProgress.account_id == account_id,
                            AccountScopeMonitorProgress.group_ref == group_ref,
                        )
                    )
                    .first()
                )
                if not row:
                    row = AccountScopeMonitorProgress(
                        task_id=task_id,
                        account_id=account_id,
                        group_ref=group_ref,
                        last_message_id=last_id,
                    )
                else:
                    row.last_message_id = max(row.last_message_id or 0, last_id)
                session.add(row)
            session.commit()


class GroupDirectoryRepository:
    """Persistence for imported group links and account coverage snapshots."""

    def import_groups(self, links: Iterable[str]) -> int:
        cleaned = self._clean_links(links)
        if not cleaned:
            return 0
        created = 0
        with get_session() as session:
            for link in cleaned:
                exists = (
                    session.exec(select(ImportedGroup).where(ImportedGroup.link == link))
                    .first()
                )
                if exists:
                    continue
                session.add(ImportedGroup(link=link, group_type=None))
                created += 1
            session.commit()
        return created

    def list_imported(self) -> list[ImportedGroup]:
        with get_session() as session:
            statement = select(ImportedGroup).order_by(ImportedGroup.imported_at.desc())
            return list(session.exec(statement))

    def update_imported(
        self,
        link: str,
        *,
        title: str | None = None,
        group_type: str | None = None,
        last_checked_at: datetime | None = None,
        note: str | None = None,
    ) -> None:
        with get_session() as session:
            row = session.exec(select(ImportedGroup).where(ImportedGroup.link == link)).first()
            if not row:
                return
            if title is not None:
                row.title = title
            if group_type is not None:
                row.group_type = group_type
            if last_checked_at is not None:
                row.last_checked_at = last_checked_at
            if note is not None:
                row.note = note
            session.add(row)
            session.commit()

    def clear_account_snapshot(self, account_ids: Iterable[int]) -> int:
        ids = [aid for aid in account_ids if aid]
        if not ids:
            return 0
        with get_session() as session:
            session.exec(delete(AccountJoinedGroup).where(AccountJoinedGroup.account_id.in_(ids)))
            session.exec(delete(AccountGroupStat).where(AccountGroupStat.account_id.in_(ids)))
            session.commit()
        return len(ids)

    def save_account_snapshot(self, account_id: int, entries: list[tuple[str, str | None]]) -> None:
        now = datetime.utcnow()
        with get_session() as session:
            session.exec(delete(AccountJoinedGroup).where(AccountJoinedGroup.account_id == account_id))
            for link, title in entries:
                session.add(
                    AccountJoinedGroup(
                        account_id=account_id,
                        link=link,
                        title=title,
                        captured_at=now,
                    )
                )
            stat = (
                session.exec(
                    select(AccountGroupStat).where(AccountGroupStat.account_id == account_id)
                ).first()
            )
            if not stat:
                stat = AccountGroupStat(account_id=account_id)
            stat.joined_count = len(entries)
            stat.last_scanned_at = now
            session.add(stat)
            session.commit()

    def list_account_groups(self, account_id: int | None = None) -> list[AccountJoinedGroup]:
        with get_session() as session:
            statement = select(AccountJoinedGroup).order_by(AccountJoinedGroup.captured_at.desc())
            if account_id:
                statement = statement.where(AccountJoinedGroup.account_id == account_id)
            return list(session.exec(statement))

    def list_stats(self) -> list[AccountGroupStat]:
        with get_session() as session:
            statement = select(AccountGroupStat).order_by(AccountGroupStat.account_id.asc())
            return list(session.exec(statement))

    def coverage_diff(self) -> tuple[set[str], set[str]]:
        """Return (imported_not_joined, joined_not_imported)."""
        with get_session() as session:
            imported_rows = session.exec(select(ImportedGroup.link)).all()
            joined_rows = session.exec(select(AccountJoinedGroup.link)).all()
        def _val(row):
            # row can be a scalar or a tuple
            if row is None:
                return None
            if isinstance(row, tuple):
                return row[0]
            return row
        imported = {_val(r) for r in imported_rows if _val(r)}
        joined = {_val(r) for r in joined_rows if _val(r)}
        return imported - joined, joined - imported

    @staticmethod
    def _clean_links(links: Iterable[str]) -> list[str]:
        cleaned: list[str] = []
        for link in links:
            if not link:
                continue
            val = link.strip()
            if not val:
                continue
            if val.startswith("https://"):
                val = val.replace("https://", "")
            if val.startswith("http://"):
                val = val.replace("http://", "")
            val = val.rstrip("/")
            if not val:
                continue
            if val.startswith("t.me/"):
                val = val[len("t.me/") :]
            cleaned.append(val)
        # deduplicate preserving order
        seen = set()
        deduped = []
        for val in cleaned:
            if val in seen:
                continue
            seen.add(val)
            deduped.append(val)
        return deduped


class ContactRepository:
    """CRUD for contact entries."""

    def add_contact(
        self,
        *,
        account_id: int,
        phone: str | None = None,
        username: str | None = None,
        display_name: str | None = None,
        note: str | None = None,
        source: str | None = None,
    ) -> ContactEntry:
        with get_session() as session:
            entry = ContactEntry(
                account_id=account_id,
                phone=phone.strip() if phone else None,
                username=username.strip() if username else None,
                display_name=display_name,
                note=note,
                source=source,
            )
            session.add(entry)
            session.commit()
            session.refresh(entry)
            return entry

    def bulk_add(self, account_id: int, contacts: list[dict]) -> int:
        if not contacts:
            return 0
        with get_session() as session:
            for c in contacts:
                entry = ContactEntry(
                    account_id=account_id,
                    phone=(c.get("phone") or "").strip() or None,
                    username=(c.get("username") or "").strip() or None,
                    display_name=c.get("display_name"),
                    note=c.get("note"),
                    source=c.get("source"),
                )
                session.add(entry)
            session.commit()
            return len(contacts)

    def list_contacts(self, account_id: int | None = None, limit: int = 500) -> list[ContactEntry]:
        with get_session() as session:
            statement = select(ContactEntry).order_by(ContactEntry.created_at.desc())
            if account_id:
                statement = statement.where(ContactEntry.account_id == account_id)
            if limit:
                statement = statement.limit(limit)
            return list(session.exec(statement))

    def delete_contacts(self, ids: Iterable[int]) -> int:
        ids = [i for i in ids if i]
        if not ids:
            return 0
        with get_session() as session:
            session.exec(delete(ContactEntry).where(ContactEntry.id.in_(ids)))
            session.commit()
        return len(ids)

    def clear_account(self, account_id: int) -> int:
        with get_session() as session:
            result = session.exec(delete(ContactEntry).where(ContactEntry.account_id == account_id))
            session.commit()
            return result.rowcount or 0

    def clear_accounts(self, account_ids: Iterable[int]) -> int:
        ids = [i for i in account_ids if i]
        if not ids:
            return 0
        with get_session() as session:
            result = session.exec(delete(ContactEntry).where(ContactEntry.account_id.in_(ids)))
            session.commit()
            return result.rowcount or 0


class KeywordMonitorRepository:
    """Persistence for keyword monitoring tasks and hits."""

    def create_task(
        self,
        *,
        name: str,
        keywords: str,
        group_links: str,
        account_ids: list[int],
        poll_interval: int = 5,
        poll_limit: int = 50,
        case_sensitive: bool = False,
        whole_word: bool = False,
        use_regex: bool = False,
        ignore_bots: bool = True,
        whitelist_users: str | None = None,
        blacklist_users: str | None = None,
        max_concurrent_groups: int = 5,
        flood_wait_padding: int = 3,
        username_dedup: bool = False,
    ) -> KeywordMonitorTask:
        payload = KeywordMonitorTask(
            name=name or "关键词监控",
            keywords=keywords.strip(),
            group_links=group_links.strip(),
            account_ids=",".join(str(a) for a in account_ids) if account_ids else None,
            poll_interval=max(1, poll_interval),
            poll_limit=max(1, poll_limit),
            case_sensitive=case_sensitive,
            whole_word=whole_word,
            use_regex=use_regex,
            ignore_bots=ignore_bots,
            whitelist_users=whitelist_users,
            blacklist_users=blacklist_users,
            max_concurrent_groups=max(1, max_concurrent_groups),
            flood_wait_padding=max(0, flood_wait_padding),
            status="running",
            username_dedup=username_dedup,
        )
        with get_session() as session:
            session.add(payload)
            session.commit()
            session.refresh(payload)
            return payload

    def list_tasks(self, status: str | None = None) -> list[KeywordMonitorTask]:
        with get_session() as session:
            statement = select(KeywordMonitorTask).order_by(KeywordMonitorTask.created_at.desc())
            if status:
                statement = statement.where(KeywordMonitorTask.status == status)
            return list(session.exec(statement))

    def update_task(
        self,
        task_id: int,
        *,
        status: str | None = None,
        poll_interval: int | None = None,
        poll_limit: int | None = None,
        case_sensitive: bool | None = None,
        whole_word: bool | None = None,
        use_regex: bool | None = None,
        ignore_bots: bool | None = None,
        whitelist_users: str | None = None,
        blacklist_users: str | None = None,
        max_concurrent_groups: int | None = None,
        flood_wait_padding: int | None = None,
        keywords: str | None = None,
        group_links: str | None = None,
        account_ids: list[int] | None = None,
        username_dedup: bool | None = None,
    ) -> KeywordMonitorTask | None:
        with get_session() as session:
            task = session.get(KeywordMonitorTask, task_id)
            if not task:
                return None
            if status is not None:
                task.status = status
            if poll_interval is not None:
                task.poll_interval = max(1, poll_interval)
            if poll_limit is not None:
                task.poll_limit = max(1, poll_limit)
            if case_sensitive is not None:
                task.case_sensitive = case_sensitive
            if whole_word is not None:
                task.whole_word = whole_word
            if use_regex is not None:
                task.use_regex = use_regex
            if ignore_bots is not None:
                task.ignore_bots = ignore_bots
            if whitelist_users is not None:
                task.whitelist_users = whitelist_users
            if blacklist_users is not None:
                task.blacklist_users = blacklist_users
            if max_concurrent_groups is not None:
                task.max_concurrent_groups = max(1, max_concurrent_groups)
            if flood_wait_padding is not None:
                task.flood_wait_padding = max(0, flood_wait_padding)
            if keywords is not None:
                task.keywords = keywords.strip()
            if group_links is not None:
                task.group_links = group_links.strip()
            if account_ids is not None:
                task.account_ids = ",".join(str(a) for a in account_ids) if account_ids else None
            if username_dedup is not None:
                task.username_dedup = username_dedup
            task.touch()
            session.add(task)
            session.commit()
            session.refresh(task)
            return task

    def delete_tasks(self, task_ids: Iterable[int]) -> int:
        ids = [tid for tid in task_ids if tid]
        if not ids:
            return 0
        with get_session() as session:
            session.exec(delete(KeywordMonitorHit).where(KeywordMonitorHit.task_id.in_(ids)))
            session.exec(delete(KeywordMonitorProgress).where(KeywordMonitorProgress.task_id.in_(ids)))
            session.exec(delete(KeywordMonitorTask).where(KeywordMonitorTask.id.in_(ids)))
            session.commit()
        return len(ids)

    def add_hits(self, hits: list[KeywordMonitorHit]) -> int:
        if not hits:
            return 0
        with get_session() as session:
            session.add_all(hits)
            session.commit()
        return len(hits)

    def list_hits(self, task_id: int, limit: int | None = 200) -> list[KeywordMonitorHit]:
        with get_session() as session:
            statement = (
                select(KeywordMonitorHit)
                .where(KeywordMonitorHit.task_id == task_id)
                .order_by(KeywordMonitorHit.hit_at.desc())
            )
            if limit:
                statement = statement.limit(limit)
            return list(session.exec(statement))

    def existing_hit_ids(self, task_id: int, group_link: str, message_ids: Iterable[int]) -> set[int]:
        ids = [mid for mid in message_ids if mid]
        if not ids:
            return set()
        with get_session() as session:
            statement = (
                select(KeywordMonitorHit.message_id)
                .where(
                    KeywordMonitorHit.task_id == task_id,
                    KeywordMonitorHit.group_link == group_link,
                    KeywordMonitorHit.message_id.in_(ids),
                )
            )
            return {row[0] for row in session.exec(statement)}

    def get_progress(self, task_id: int) -> dict[str, int]:
        with get_session() as session:
            statement = select(KeywordMonitorProgress).where(KeywordMonitorProgress.task_id == task_id)
            rows = session.exec(statement).all()
            return {row.group_link: row.last_message_id for row in rows}

    def update_progress(self, task_id: int, updates: dict[str, int]) -> None:
        if not updates:
            return
        with get_session() as session:
            for group_link, last_id in updates.items():
                if not group_link:
                    continue
                row = (
                    session.exec(
                        select(KeywordMonitorProgress).where(
                            KeywordMonitorProgress.task_id == task_id,
                            KeywordMonitorProgress.group_link == group_link,
                        )
                    )
                    .first()
                )
                if not row:
                    row = KeywordMonitorProgress(
                        task_id=task_id,
                        group_link=group_link,
                        last_message_id=last_id,
                    )
                else:
                    row.last_message_id = max(row.last_message_id or 0, last_id)
                session.add(row)
            session.commit()


class MentionRepository:
    """Persistence for mention capture tasks and hits."""

    def create_task(
        self,
        *,
        name: str,
        channels: str,
        account_ids: list[int],
        poll_interval: int = 10,
        poll_limit: int = 50,
        ignore_bots: bool = True,
        username_dedup: bool = False,
        keywords: str = "",
        max_channels_per_round: int = 20,
        daily_window: str = "00:00-24:00",
    ) -> MentionTask:
        self._ensure_mention_schema()
        payload = MentionTask(
            name=name or "提及抓取",
            channels=channels.strip(),
            account_ids=",".join(str(a) for a in account_ids) if account_ids else None,
            poll_interval=max(3, poll_interval),
            poll_limit=max(10, poll_limit),
            ignore_bots=ignore_bots,
            username_dedup=username_dedup,
            keywords=keywords.strip(),
            max_channels_per_round=max(1, max_channels_per_round),
            daily_window=daily_window or "00:00-24:00",
            status="running",
        )
        with get_session() as session:
            session.add(payload)
            session.commit()
            session.refresh(payload)
            return payload

    def list_tasks(self) -> list[MentionTask]:
        self._ensure_mention_schema()
        with get_session() as session:
            statement = select(MentionTask).order_by(MentionTask.created_at.desc())
            return list(session.exec(statement))

    def update_task(self, task_id: int, **kwargs) -> MentionTask | None:
        self._ensure_mention_schema()
        with get_session() as session:
            task = session.get(MentionTask, task_id)
            if not task:
                return None
            for key, value in kwargs.items():
                if value is None:
                    continue
                if key in {"poll_interval", "poll_limit"}:
                    setattr(task, key, int(value))
                elif hasattr(task, key):
                    setattr(task, key, value)
            task.touch()
            session.add(task)
            session.commit()
            session.refresh(task)
            return task

    def delete_tasks(self, task_ids: Iterable[int]) -> int:
        ids = [tid for tid in task_ids if tid]
        if not ids:
            return 0
        with get_session() as session:
            session.exec(delete(MentionHit).where(MentionHit.task_id.in_(ids)))
            session.exec(delete(MentionProgress).where(MentionProgress.task_id.in_(ids)))
            session.exec(delete(MentionTask).where(MentionTask.id.in_(ids)))
            session.commit()
        return len(ids)

    def _ensure_mention_schema(self) -> None:
        """Add new columns if missing (non-destructive)."""
        from sqlalchemy import text

        with get_session() as session:
            cols = {row[1] for row in session.exec(text("PRAGMA table_info(mentiontask)")).all()}
            alter_sqls = []
            if "username_dedup" not in cols:
                alter_sqls.append("ALTER TABLE mentiontask ADD COLUMN username_dedup INTEGER DEFAULT 0")
            if "keywords" not in cols:
                alter_sqls.append("ALTER TABLE mentiontask ADD COLUMN keywords TEXT DEFAULT ''")
            if "max_channels_per_round" not in cols:
                alter_sqls.append("ALTER TABLE mentiontask ADD COLUMN max_channels_per_round INTEGER DEFAULT 20")
            if "daily_window" not in cols:
                alter_sqls.append("ALTER TABLE mentiontask ADD COLUMN daily_window TEXT DEFAULT '00:00-24:00'")
            for sql in alter_sqls:
                session.exec(text(sql))
            if alter_sqls:
                session.commit()

            pcols = {row[1] for row in session.exec(text("PRAGMA table_info(mentionprogress)")).all()}
            alter_progress = []
            if "backfill_offset_id" not in pcols:
                alter_progress.append("ALTER TABLE mentionprogress ADD COLUMN backfill_offset_id INTEGER DEFAULT 0")
            if "backfill_done" not in pcols:
                alter_progress.append("ALTER TABLE mentionprogress ADD COLUMN backfill_done INTEGER DEFAULT 0")
            for sql in alter_progress:
                session.exec(text(sql))
            if alter_progress:
                session.commit()

            hcols = {row[1] for row in session.exec(text("PRAGMA table_info(mentionhit)")).all()}
            alter_hits = []
            if "matched_keywords" not in hcols:
                alter_hits.append("ALTER TABLE mentionhit ADD COLUMN matched_keywords TEXT")
            for sql in alter_hits:
                session.exec(text(sql))
            if alter_hits:
                session.commit()

    def list_hits(self, task_id: int, limit: int | None = 200) -> list[MentionHit]:
        with get_session() as session:
            statement = (
                select(MentionHit)
                .where(MentionHit.task_id == task_id)
                .order_by(MentionHit.hit_at.desc())
            )
            if limit:
                statement = statement.limit(limit)
            return list(session.exec(statement))

    def add_hits(self, hits: list[MentionHit]) -> int:
        if not hits:
            return 0
        with get_session() as session:
            session.add_all(hits)
            session.commit()
        return len(hits)

    def get_progress(self, task_id: int) -> dict[str, MentionProgress]:
        with get_session() as session:
            statement = select(MentionProgress).where(MentionProgress.task_id == task_id)
            rows = session.exec(statement).all()
            return {row.channel_link: row for row in rows}

    def update_progress(self, task_id: int, updates: dict[str, dict]) -> None:
        if not updates:
            return
        with get_session() as session:
            for channel_link, payload in updates.items():
                if not channel_link:
                    continue
                last_id = payload.get("last_message_id")
                backfill_offset_id = payload.get("backfill_offset_id")
                backfill_done = payload.get("backfill_done")
                row = (
                    session.exec(
                        select(MentionProgress).where(
                            MentionProgress.task_id == task_id,
                            MentionProgress.channel_link == channel_link,
                        )
                    )
                    .first()
                )
                if not row:
                    row = MentionProgress(
                        task_id=task_id,
                        channel_link=channel_link,
                        last_message_id=last_id or 0,
                        backfill_offset_id=backfill_offset_id or 0,
                        backfill_done=bool(backfill_done),
                    )
                else:
                    if last_id is not None:
                        row.last_message_id = max(row.last_message_id or 0, last_id)
                    if backfill_offset_id is not None:
                        row.backfill_offset_id = backfill_offset_id
                    if backfill_done is not None:
                        row.backfill_done = bool(backfill_done)
                session.add(row)
            session.commit()

    def existing_mentions(self, task_id: int, channel_link: str, message_ids: Iterable[int]) -> set[tuple[int, str]]:
        ids = [mid for mid in message_ids if mid]
        if not ids:
            return set()
        with get_session() as session:
            statement = (
                select(MentionHit.message_id, MentionHit.mentioned)
                .where(
                    MentionHit.task_id == task_id,
                    MentionHit.channel_link == channel_link,
                    MentionHit.message_id.in_(ids),
                )
            )
            return {(row[0], (row[1] or "").lower()) for row in session.exec(statement)}
