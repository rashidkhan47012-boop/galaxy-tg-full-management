"""User session management with usage tracking."""

from __future__ import annotations

import json
import logging
from datetime import datetime, timedelta
from typing import Optional, Dict, Any, List

from sqlmodel import Session, select, and_

from app.data.database import get_db_session
from app.data.auth_models import User, UserSession, UsageRecord, UserRole
from app.auth.crypto_utils import CryptoUtils
from app.auth.hardware_fingerprint import HardwareFingerprint

logger = logging.getLogger(__name__)


class UserSessionManager:
    """Manages user sessions and usage tracking."""
    
    def __init__(self, secret_key: str = "default-secret-key"):
        self.secret_key = secret_key
    
    def create_session(self, user: User, hardware_fingerprint: str,
                      ip_address: Optional[str] = None) -> UserSession:
        """Create new user session."""
        with get_db_session() as db:
            # Check for existing active sessions
            existing_sessions = db.exec(
                select(UserSession).where(
                    and_(
                        UserSession.user_id == user.id,
                        UserSession.is_active == True
                    )
                )
            ).all()
            
            # Terminate excess sessions (keep only max_concurrent_sessions - 1)
            if len(existing_sessions) >= user.max_concurrent_sessions:
                sessions_to_terminate = existing_sessions[:len(existing_sessions) - user.max_concurrent_sessions + 1]
                for session in sessions_to_terminate:
                    session.is_active = False
                    session.ended_at = datetime.now()
                    db.add(session)
            
            # Create new session
            session_token = CryptoUtils.generate_session_token()
            session = UserSession(
                user_id=user.id,
                session_token=session_token,
                hardware_fingerprint=hardware_fingerprint,
                ip_address=ip_address,
                auto_logout_at=datetime.now() + timedelta(hours=24)  # 24h session
            )
            
            db.add(session)
            db.commit()
            db.refresh(session)
            
            logger.info(f"Created session for user {user.username}")
            return session
    
    def get_session(self, session_token: str) -> Optional[UserSession]:
        """Get session by token."""
        with get_db_session() as db:
            session = db.exec(
                select(UserSession).where(
                    UserSession.session_token == session_token
                )
            ).first()
            
            if session and session.is_active:
                # Check if session expired
                if session.auto_logout_at and datetime.now() > session.auto_logout_at:
                    session.is_active = False
                    session.ended_at = datetime.now()
                    db.add(session)
                    db.commit()
                    return None
                
                # Update last activity
                session.last_activity = datetime.now()
                db.add(session)
                db.commit()
                
            return session if session and session.is_active else None
    
    def terminate_session(self, session_token: str) -> bool:
        """Terminate user session."""
        with get_db_session() as db:
            session = db.exec(
                select(UserSession).where(
                    UserSession.session_token == session_token
                )
            ).first()
            
            if session and session.is_active:
                session.is_active = False
                session.ended_at = datetime.now()
                db.add(session)
                db.commit()
                
                logger.info(f"Terminated session for user {session.user_id}")
                return True
            
            return False
    
    def get_user_by_session(self, session_token: str) -> Optional[User]:
        """Get user by session token."""
        with get_db_session() as db:
            result = db.exec(
                select(User, UserSession).where(
                    and_(
                        UserSession.session_token == session_token,
                        UserSession.user_id == User.id,
                        UserSession.is_active == True
                    )
                )
            ).first()
            
            return result[0] if result else None
    
    def record_usage(self, session_token: str, feature_name: str, 
                    usage_minutes: int) -> bool:
        """Record feature usage."""
        session = self.get_session(session_token)
        if not session:
            return False
        
        with get_db_session() as db:
            today = datetime.now().date()
            
            # Get or create today's usage record
            usage_record = db.exec(
                select(UsageRecord).where(
                    and_(
                        UsageRecord.user_id == session.user_id,
                        UsageRecord.date >= datetime.combine(today, datetime.min.time()),
                        UsageRecord.date < datetime.combine(today, datetime.min.time()) + timedelta(days=1)
                    )
                )
            ).first()
            
            if not usage_record:
                usage_record = UsageRecord(
                    user_id=session.user_id,
                    date=datetime.combine(today, datetime.min.time()),
                    features_used="[]"
                )
            
            # Update usage
            usage_record.usage_minutes += usage_minutes
            usage_record.updated_at = datetime.now()
            
            # Update features used
            try:
                features_used = json.loads(usage_record.features_used)
                if feature_name not in features_used:
                    features_used.append(feature_name)
                    usage_record.features_used = json.dumps(features_used)
            except json.JSONDecodeError:
                usage_record.features_used = json.dumps([feature_name])
            
            db.add(usage_record)
            db.commit()
            
            logger.debug(f"Recorded {usage_minutes} minutes usage for {feature_name}")
            return True
    
    def get_daily_usage(self, user_id: int, date: Optional[datetime] = None) -> UsageRecord:
        """Get daily usage for user."""
        if date is None:
            date = datetime.now().date()
        
        with get_db_session() as db:
            usage_record = db.exec(
                select(UsageRecord).where(
                    and_(
                        UsageRecord.user_id == user_id,
                        UsageRecord.date >= datetime.combine(date, datetime.min.time()),
                        UsageRecord.date < datetime.combine(date, datetime.min.time()) + timedelta(days=1)
                    )
                )
            ).first()
            
            if not usage_record:
                # Return empty record
                usage_record = UsageRecord(
                    user_id=user_id,
                    date=datetime.combine(date, datetime.min.time()),
                    usage_minutes=0,
                    session_count=0,
                    features_used="[]"
                )
            
            return usage_record
    
    def check_usage_limit(self, user_id: int) -> Dict[str, Any]:
        """Check if user has exceeded usage limits."""
        with get_db_session() as db:
            user = db.get(User, user_id)
            if not user:
                return {"allowed": False, "reason": "User not found"}
            
            # Check license expiration
            if user.license_expires_at and datetime.now() > user.license_expires_at:
                return {"allowed": False, "reason": "License expired"}
            
            # Check daily usage limit
            daily_usage = self.get_daily_usage(user_id)
            if daily_usage.usage_minutes >= user.daily_usage_limit:
                return {
                    "allowed": False,
                    "reason": "Daily usage limit exceeded",
                    "used_minutes": daily_usage.usage_minutes,
                    "limit_minutes": user.daily_usage_limit
                }
            
            # Check total usage limit (if set)
            if user.total_usage_limit:
                total_usage = db.exec(
                    select(UsageRecord.usage_minutes).where(
                        UsageRecord.user_id == user_id
                    )
                ).all()
                
                total_minutes = sum(total_usage)
                if total_minutes >= user.total_usage_limit:
                    return {
                        "allowed": False,
                        "reason": "Total usage limit exceeded",
                        "used_minutes": total_minutes,
                        "limit_minutes": user.total_usage_limit
                    }
            
            # Usage is within limits
            remaining_daily = user.daily_usage_limit - daily_usage.usage_minutes
            return {
                "allowed": True,
                "remaining_daily_minutes": remaining_daily,
                "used_today": daily_usage.usage_minutes,
                "daily_limit": user.daily_usage_limit
            }
    
    def get_usage_statistics(self, user_id: int, days: int = 30) -> Dict[str, Any]:
        """Get usage statistics for the past N days."""
        with get_db_session() as db:
            start_date = datetime.now() - timedelta(days=days)
            
            usage_records = db.exec(
                select(UsageRecord).where(
                    and_(
                        UsageRecord.user_id == user_id,
                        UsageRecord.date >= start_date
                    )
                ).order_by(UsageRecord.date)
            ).all()
            
            total_minutes = sum(record.usage_minutes for record in usage_records)
            avg_daily = total_minutes / days if days > 0 else 0
            
            # Feature usage statistics
            all_features = []
            for record in usage_records:
                try:
                    features = json.loads(record.features_used)
                    all_features.extend(features)
                except json.JSONDecodeError:
                    continue
            
            feature_counts = {}
            for feature in all_features:
                feature_counts[feature] = feature_counts.get(feature, 0) + 1
            
            return {
                "total_minutes": total_minutes,
                "average_daily_minutes": round(avg_daily, 2),
                "active_days": len(usage_records),
                "feature_usage": feature_counts,
                "daily_breakdown": [
                    {
                        "date": record.date.date().isoformat(),
                        "minutes": record.usage_minutes,
                        "features": json.loads(record.features_used)
                    }
                    for record in usage_records
                ]
            }