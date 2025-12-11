"""Usage tracking service for TG operations."""

from __future__ import annotations

import json
import logging
from datetime import datetime, timedelta
from typing import Optional, Dict, Any, List
from contextlib import contextmanager

from sqlalchemy.orm import Session
from sqlalchemy import func, and_

from app.data.database import get_session
from app.data.models import UsageLog, UserQuota


logger = logging.getLogger(__name__)


class UsageTrackingService:
    """Service for tracking user operations and enforcing quotas."""
    
    def __init__(self):
        self.logger = logging.getLogger(self.__class__.__name__)
    
    @contextmanager
    def track_operation(self, user_id: int, username: str, operation_type: str, 
                       operation_name: str, target_count: int = 0, metadata: dict = None):
        """Context manager for tracking an operation from start to finish."""
        
        # Create initial log entry
        log_entry = self.start_operation(
            user_id=user_id,
            username=username, 
            operation_type=operation_type,
            operation_name=operation_name,
            target_count=target_count,
            metadata=metadata
        )
        
        try:
            yield log_entry
            
        except Exception as e:
            # Mark operation as failed
            self.mark_operation_failed(log_entry.id, str(e))
            raise
    
    def start_operation(self, user_id: int, username: str, operation_type: str,
                       operation_name: str, target_count: int = 0, 
                       accounts_used: int = 0, proxies_used: int = 0,
                       metadata: dict = None) -> UsageLog:
        """Start tracking a new operation."""
        
        with get_session() as session:
            log_entry = UsageLog(
                user_id=user_id,
                username=username,
                operation_type=operation_type,
                operation_name=operation_name,
                target_count=target_count,
                accounts_used=accounts_used,
                proxies_used=proxies_used,
                operation_metadata=json.dumps(metadata or {}),
                status="running",
                start_time=datetime.utcnow()
            )
            
            session.add(log_entry)
            session.commit()
            session.refresh(log_entry)
            
            self.logger.info(f"Started tracking operation: {operation_type} for user {username}")
            return log_entry
    
    def update_operation(self, log_id: int, success_count: int = None, 
                        error_count: int = None, api_calls_made: int = None,
                        metadata: dict = None):
        """Update an ongoing operation."""
        
        with get_session() as session:
            log_entry = session.get(UsageLog, log_id)
            if not log_entry:
                self.logger.error(f"Usage log entry not found: {log_id}")
                return
            
            if success_count is not None:
                log_entry.success_count = success_count
            if error_count is not None:
                log_entry.error_count = error_count
            if api_calls_made is not None:
                log_entry.api_calls_made = api_calls_made
            if metadata:
                import json
                existing = json.loads(log_entry.operation_metadata) if log_entry.operation_metadata else {}
                log_entry.operation_metadata = json.dumps({**existing, **metadata})
            
            session.commit()
    
    def mark_operation_completed(self, log_id: int, success_count: int = 0, 
                               error_count: int = 0, metadata: dict = None):
        """Mark an operation as completed."""
        
        with get_session() as session:
            log_entry = session.get(UsageLog, log_id)
            if not log_entry:
                self.logger.error(f"Usage log entry not found: {log_id}")
                return
            
            log_entry.mark_completed(success_count, error_count, metadata)
            session.commit()
            
            # Update user quota consumption
            self._update_user_quota(log_entry.user_id, log_entry.username, 
                                   log_entry.operation_type, success_count + error_count)
            
            self.logger.info(f"Completed operation {log_id}: {success_count} success, {error_count} errors")
    
    def mark_operation_failed(self, log_id: int, error_message: str, metadata: dict = None):
        """Mark an operation as failed."""
        
        with get_session() as session:
            log_entry = session.get(UsageLog, log_id)
            if not log_entry:
                self.logger.error(f"Usage log entry not found: {log_id}")
                return
            
            log_entry.mark_failed(error_message, metadata)
            session.commit()
            
            self.logger.warning(f"Failed operation {log_id}: {error_message}")
    
    def check_user_quota(self, user_id: int, username: str, operation_type: str, 
                        count: int = 1) -> tuple[bool, str]:
        """Check if user has quota for the operation."""
        
        with get_session() as session:
            quota = session.query(UserQuota).filter_by(user_id=user_id).first()
            
            if not quota:
                # Create default quota for new user
                quota = self._create_default_quota(session, user_id, username)
            
            # Reset daily limits if needed
            if quota.last_reset_date.date() < datetime.utcnow().date():
                quota.reset_daily_limits()
                session.commit()
            
            return quota.check_quota(operation_type, count)
    
    def _update_user_quota(self, user_id: int, username: str, operation_type: str, count: int):
        """Update user quota consumption."""
        
        with get_session() as session:
            quota = session.query(UserQuota).filter_by(user_id=user_id).first()
            
            if not quota:
                quota = self._create_default_quota(session, user_id, username)
            
            quota.consume_quota(operation_type, count)
            session.commit()
    
    def _create_default_quota(self, session: Session, user_id: int, username: str) -> UserQuota:
        """Create default quota for a new user."""
        
        quota = UserQuota(
            user_id=user_id,
            username=username,
            daily_api_calls_limit=1000,
            daily_group_joins_limit=50,
            daily_invites_limit=100,
            daily_messages_limit=200
        )
        
        session.add(quota)
        session.commit()
        session.refresh(quota)
        
        self.logger.info(f"Created default quota for user {username}")
        return quota
    
    def get_user_stats(self, user_id: int, days: int = 30) -> Dict[str, Any]:
        """Get usage statistics for a user."""
        
        with get_session() as session:
            start_date = datetime.utcnow() - timedelta(days=days)
            
            # Get quota info
            quota = session.query(UserQuota).filter_by(user_id=user_id).first()
            
            # Get operation stats
            stats_query = session.query(
                UsageLog.operation_type,
                func.count(UsageLog.id).label('total_operations'),
                func.sum(UsageLog.success_count).label('total_success'),
                func.sum(UsageLog.error_count).label('total_errors'),
                func.avg(UsageLog.duration_seconds).label('avg_duration')
            ).filter(
                and_(
                    UsageLog.user_id == user_id,
                    UsageLog.start_time >= start_date
                )
            ).group_by(UsageLog.operation_type).all()
            
            # Get recent activity
            recent_activity = session.query(UsageLog).filter(
                and_(
                    UsageLog.user_id == user_id,
                    UsageLog.start_time >= start_date
                )
            ).order_by(UsageLog.start_time.desc()).limit(10).all()
            
            return {
                "quota": {
                    "daily_api_calls": f"{quota.daily_api_calls_used}/{quota.daily_api_calls_limit}" if quota else "N/A",
                    "daily_group_joins": f"{quota.daily_group_joins_used}/{quota.daily_group_joins_limit}" if quota else "N/A",
                    "daily_invites": f"{quota.daily_invites_used}/{quota.daily_invites_limit}" if quota else "N/A",
                    "daily_messages": f"{quota.daily_messages_used}/{quota.daily_messages_limit}" if quota else "N/A",
                    "total_operations": quota.total_operations_used if quota else 0
                },
                "operation_stats": [
                    {
                        "operation_type": stat.operation_type,
                        "total_operations": stat.total_operations,
                        "total_success": stat.total_success or 0,
                        "total_errors": stat.total_errors or 0,
                        "avg_duration": round(stat.avg_duration or 0, 2)
                    }
                    for stat in stats_query
                ],
                "recent_activity": [
                    {
                        "operation_name": activity.operation_name,
                        "start_time": activity.start_time.isoformat(),
                        "status": activity.status,
                        "success_count": activity.success_count,
                        "error_count": activity.error_count,
                        "duration": round(activity.duration_seconds or 0, 2) if activity.duration_seconds else None
                    }
                    for activity in recent_activity
                ]
            }
    
    def get_system_stats(self, days: int = 7) -> Dict[str, Any]:
        """Get system-wide usage statistics."""
        
        with get_session() as session:
            start_date = datetime.utcnow() - timedelta(days=days)
            
            # Overall stats
            total_operations = session.query(func.count(UsageLog.id)).filter(
                UsageLog.start_time >= start_date
            ).scalar()
            
            total_success = session.query(func.sum(UsageLog.success_count)).filter(
                UsageLog.start_time >= start_date
            ).scalar() or 0
            
            total_errors = session.query(func.sum(UsageLog.error_count)).filter(
                UsageLog.start_time >= start_date
            ).scalar() or 0
            
            # Top users
            top_users = session.query(
                UsageLog.username,
                func.count(UsageLog.id).label('operation_count')
            ).filter(
                UsageLog.start_time >= start_date
            ).group_by(UsageLog.username).order_by(
                func.count(UsageLog.id).desc()
            ).limit(5).all()
            
            # Operation type breakdown
            operation_breakdown = session.query(
                UsageLog.operation_type,
                func.count(UsageLog.id).label('count')
            ).filter(
                UsageLog.start_time >= start_date
            ).group_by(UsageLog.operation_type).all()
            
            return {
                "summary": {
                    "total_operations": total_operations,
                    "total_success": total_success,
                    "total_errors": total_errors,
                    "success_rate": round((total_success / max(total_success + total_errors, 1)) * 100, 2)
                },
                "top_users": [
                    {"username": user.username, "operations": user.operation_count}
                    for user in top_users
                ],
                "operation_breakdown": [
                    {"operation_type": op.operation_type, "count": op.count}
                    for op in operation_breakdown
                ]
            }