"""Repository helpers for link analysis tasks/results."""

from __future__ import annotations

from typing import Iterable

from sqlmodel import select, delete

from app.data.database import get_session
from app.data.models import LinkAnalysisTask, LinkAnalysisResult


class LinkAnalysisRepository:
    def create_task(
        self,
        *,
        name: str,
        links: str,
        account_ids: list[int],
        per_request_delay: int = 5,
        flood_wait_padding: int = 3,
    ) -> LinkAnalysisTask:
        payload = LinkAnalysisTask(
            name=name or "群链接分析",
            links=links.strip(),
            account_ids=",".join(str(a) for a in account_ids) if account_ids else None,
            per_request_delay=max(0, per_request_delay),
            flood_wait_padding=max(0, flood_wait_padding),
            status="running",
        )
        with get_session() as session:
            session.add(payload)
            session.commit()
            session.refresh(payload)
            return payload

    def list_tasks(self) -> list[LinkAnalysisTask]:
        with get_session() as session:
            statement = select(LinkAnalysisTask).order_by(LinkAnalysisTask.created_at.desc())
            return list(session.exec(statement))

    def update_task(
        self,
        task_id: int,
        *,
        status: str | None = None,
        links: str | None = None,
        account_ids: list[int] | None = None,
        per_request_delay: int | None = None,
        flood_wait_padding: int | None = None,
    ) -> LinkAnalysisTask | None:
        with get_session() as session:
            task = session.get(LinkAnalysisTask, task_id)
            if not task:
                return None
            if status is not None:
                task.status = status
            if links is not None:
                task.links = links.strip()
            if account_ids is not None:
                task.account_ids = ",".join(str(a) for a in account_ids) if account_ids else None
            if per_request_delay is not None:
                task.per_request_delay = max(0, per_request_delay)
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
            session.exec(delete(LinkAnalysisResult).where(LinkAnalysisResult.task_id.in_(ids)))
            session.exec(delete(LinkAnalysisTask).where(LinkAnalysisTask.id.in_(ids)))
            session.commit()
        return len(ids)

    def add_results(self, results: list[LinkAnalysisResult]) -> int:
        if not results:
            return 0
        with get_session() as session:
            session.add_all(results)
            session.commit()
        return len(results)

    def list_results(self, task_id: int, limit: int = 500) -> list[LinkAnalysisResult]:
        with get_session() as session:
            statement = (
                select(LinkAnalysisResult)
                .where(LinkAnalysisResult.task_id == task_id)
                .order_by(LinkAnalysisResult.analyzed_at.desc())
                .limit(limit)
            )
            return list(session.exec(statement))

    def existing_links(self, task_id: int) -> set[str]:
        with get_session() as session:
            statement = select(LinkAnalysisResult.link).where(LinkAnalysisResult.task_id == task_id)
            return {row[0] for row in session.exec(statement) if row[0]}
