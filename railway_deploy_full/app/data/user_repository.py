"""User management repository for CRUD operations."""

from __future__ import annotations

import logging
from datetime import datetime, timedelta
from typing import List, Optional, Dict, Any

from sqlmodel import Session, select, and_, or_, desc, func
from sqlalchemy import text

from app.data.database import get_session
from app.data.auth_models import (
    User, UserSession, UsageRecord, PermissionRule, 
    LicenseToken, UserRole, PermissionLevel
)

logger = logging.getLogger(__name__)


class UserRepository:
    """Repository for user management operations."""
    
    def get_all_users(self, limit: Optional[int] = None, 
                     offset: Optional[int] = None,
                     search: Optional[str] = None,
                     role_filter: Optional[UserRole] = None) -> List[User]:
        """Get all users with optional filtering and pagination."""
        with get_session() as db:
            query = select(User)
            
            # Apply search filter
            if search:
                search_pattern = f"%{search}%"
                query = query.where(
                    or_(
                        User.username.like(search_pattern),
                        User.email.like(search_pattern)
                    )
                )
            
            # Apply role filter
            if role_filter:
                query = query.where(User.role == role_filter)
            
            # Add ordering
            query = query.order_by(desc(User.created_at))
            
            # Apply pagination
            if offset:
                query = query.offset(offset)
            if limit:
                query = query.limit(limit)
            
            return db.exec(query).all()
    
    def get_user_count(self, search: Optional[str] = None,
                      role_filter: Optional[UserRole] = None) -> int:
        """Get total count of users with optional filtering."""
        with get_session() as db:
            query = select(func.count(User.id))
            
            if search:
                search_pattern = f"%{search}%"
                query = query.where(
                    or_(
                        User.username.like(search_pattern),
                        User.email.like(search_pattern)
                    )
                )
            
            if role_filter:
                query = query.where(User.role == role_filter)
            
            return db.exec(query).first() or 0
    
    def get_user_by_id(self, user_id: int) -> Optional[User]:
        """Get user by ID."""
        with get_session() as db:
            return db.get(User, user_id)
    
    def get_user_by_username(self, username: str) -> Optional[User]:
        """Get user by username."""
        with get_session() as db:
            return db.exec(
                select(User).where(User.username == username)
            ).first()
    
    def get_user_by_email(self, email: str) -> Optional[User]:
        """Get user by email."""
        with get_session() as db:
            return db.exec(
                select(User).where(User.email == email)
            ).first()
    
    def create_user(self, user: User) -> User:
        """Create a new user."""
        with get_session() as db:
            # Check for existing username
            existing = db.exec(
                select(User).where(User.username == user.username)
            ).first()
            if existing:
                raise ValueError(f"Username '{user.username}' already exists")
            
            # Check for existing email
            if user.email:
                existing_email = db.exec(
                    select(User).where(User.email == user.email)
                ).first()
                if existing_email:
                    raise ValueError(f"Email '{user.email}' already exists")
            
            db.add(user)
            db.commit()
            db.refresh(user)
            
            logger.info(f"Created user: {user.username} ({user.role.value})")
            return user
    
    def update_user(self, user_id: int, updates: Dict[str, Any]) -> Optional[User]:
        """Update user with given changes."""
        with get_session() as db:
            user = db.get(User, user_id)
            if not user:
                return None
            
            # Check for username conflicts
            if "username" in updates and updates["username"] != user.username:
                existing = db.exec(
                    select(User).where(
                        and_(
                            User.username == updates["username"],
                            User.id != user_id
                        )
                    )
                ).first()
                if existing:
                    raise ValueError(f"Username '{updates['username']}' already exists")
            
            # Check for email conflicts
            if "email" in updates and updates["email"] != user.email:
                if updates["email"]:  # Only check if email is not empty
                    existing_email = db.exec(
                        select(User).where(
                            and_(
                                User.email == updates["email"],
                                User.id != user_id
                            )
                        )
                    ).first()
                    if existing_email:
                        raise ValueError(f"Email '{updates['email']}' already exists")
            
            # Apply updates
            for key, value in updates.items():
                if hasattr(user, key):
                    setattr(user, key, value)
            
            user.updated_at = datetime.now()
            db.add(user)
            db.commit()
            db.refresh(user)
            
            logger.info(f"Updated user: {user.username}")
            return user
    
    def delete_user(self, user_id: int) -> bool:
        """Delete a user and related data."""
        with get_session() as db:
            user = db.get(User, user_id)
            if not user:
                return False
            
            # Delete related sessions
            sessions = db.exec(
                select(UserSession).where(UserSession.user_id == user_id)
            ).all()
            for session in sessions:
                db.delete(session)
            
            # Delete related usage records
            usage_records = db.exec(
                select(UsageRecord).where(UsageRecord.user_id == user_id)
            ).all()
            for record in usage_records:
                db.delete(record)
            
            # Delete related license tokens
            tokens = db.exec(
                select(LicenseToken).where(LicenseToken.user_id == user_id)
            ).all()
            for token in tokens:
                db.delete(token)
            
            # Delete user
            db.delete(user)
            db.commit()
            
            logger.info(f"Deleted user: {user.username}")
            return True
    
    def get_user_sessions(self, user_id: int, active_only: bool = False) -> List[UserSession]:
        """Get user sessions."""
        with get_session() as db:
            query = select(UserSession).where(UserSession.user_id == user_id)
            
            if active_only:
                query = query.where(UserSession.is_active == True)
            
            query = query.order_by(desc(UserSession.started_at))
            return db.exec(query).all()
    
    def terminate_user_sessions(self, user_id: int) -> int:
        """Terminate all active sessions for a user."""
        with get_session() as db:
            sessions = db.exec(
                select(UserSession).where(
                    and_(
                        UserSession.user_id == user_id,
                        UserSession.is_active == True
                    )
                )
            ).all()
            
            count = 0
            for session in sessions:
                session.is_active = False
                session.ended_at = datetime.now()
                db.add(session)
                count += 1
            
            if count > 0:
                db.commit()
                logger.info(f"Terminated {count} sessions for user {user_id}")
            
            return count
    
    def get_user_usage_summary(self, user_id: int, days: int = 30) -> Dict[str, Any]:
        """Get usage summary for a user."""
        with get_session() as db:
            start_date = datetime.now() - timedelta(days=days)
            
            # Get usage records
            usage_records = db.exec(
                select(UsageRecord).where(
                    and_(
                        UsageRecord.user_id == user_id,
                        UsageRecord.date >= start_date
                    )
                ).order_by(UsageRecord.date)
            ).all()
            
            total_minutes = sum(record.usage_minutes for record in usage_records)
            active_days = len(usage_records)
            avg_daily = total_minutes / days if days > 0 else 0
            
            # Get today's usage
            today = datetime.now().date()
            today_record = db.exec(
                select(UsageRecord).where(
                    and_(
                        UsageRecord.user_id == user_id,
                        UsageRecord.date >= datetime.combine(today, datetime.min.time()),
                        UsageRecord.date < datetime.combine(today, datetime.min.time()) + timedelta(days=1)
                    )
                )
            ).first()
            
            today_minutes = today_record.usage_minutes if today_record else 0
            
            return {
                "total_minutes": total_minutes,
                "active_days": active_days,
                "average_daily": round(avg_daily, 2),
                "today_minutes": today_minutes,
                "period_days": days
            }
    
    def get_users_statistics(self) -> Dict[str, Any]:
        """Get overall user statistics."""
        with get_session() as db:
            # Count by role
            role_counts = {}
            for role in UserRole:
                count = db.exec(
                    select(func.count(User.id)).where(User.role == role)
                ).first() or 0
                role_counts[role.value] = count
            
            # Active users (logged in within last 7 days)
            week_ago = datetime.now() - timedelta(days=7)
            active_users = db.exec(
                select(func.count(func.distinct(UserSession.user_id))).where(
                    UserSession.last_activity >= week_ago
                )
            ).first() or 0
            
            # Expired licenses
            expired_licenses = db.exec(
                select(func.count(User.id)).where(
                    and_(
                        User.license_expires_at.is_not(None),
                        User.license_expires_at < datetime.now()
                    )
                )
            ).first() or 0
            
            # Total usage today
            today = datetime.now().date()
            today_usage = db.exec(
                select(func.sum(UsageRecord.usage_minutes)).where(
                    UsageRecord.date >= datetime.combine(today, datetime.min.time())
                )
            ).first() or 0
            
            return {
                "total_users": sum(role_counts.values()),
                "role_distribution": role_counts,
                "active_users_week": active_users,
                "expired_licenses": expired_licenses,
                "today_total_usage": today_usage
            }


class PermissionRuleRepository:
    """Repository for permission rule management."""
    
    def get_all_rules(self) -> List[PermissionRule]:
        """Get all permission rules."""
        with get_session() as db:
            return db.exec(
                select(PermissionRule).order_by(
                    PermissionRule.role, PermissionRule.feature_name
                )
            ).all()
    
    def get_rules_by_role(self, role: UserRole) -> List[PermissionRule]:
        """Get permission rules for specific role."""
        with get_session() as db:
            return db.exec(
                select(PermissionRule).where(PermissionRule.role == role)
            ).all()
    
    def get_rule(self, role: UserRole, feature_name: str) -> Optional[PermissionRule]:
        """Get specific permission rule."""
        with get_session() as db:
            return db.exec(
                select(PermissionRule).where(
                    and_(
                        PermissionRule.role == role,
                        PermissionRule.feature_name == feature_name
                    )
                )
            ).first()
    
    def create_or_update_rule(self, role: UserRole, feature_name: str,
                             permission_level: PermissionLevel,
                             daily_limit: Optional[int] = None,
                             monthly_limit: Optional[int] = None,
                             max_concurrent: Optional[int] = None) -> PermissionRule:
        """Create or update permission rule."""
        with get_session() as db:
            rule = db.exec(
                select(PermissionRule).where(
                    and_(
                        PermissionRule.role == role,
                        PermissionRule.feature_name == feature_name
                    )
                )
            ).first()
            
            if rule:
                # Update existing rule
                rule.permission_level = permission_level
                rule.daily_usage_limit = daily_limit
                rule.monthly_usage_limit = monthly_limit
                rule.max_concurrent_operations = max_concurrent
            else:
                # Create new rule
                rule = PermissionRule(
                    role=role,
                    feature_name=feature_name,
                    permission_level=permission_level,
                    daily_usage_limit=daily_limit,
                    monthly_usage_limit=monthly_limit,
                    max_concurrent_operations=max_concurrent
                )
            
            db.add(rule)
            db.commit()
            db.refresh(rule)
            
            logger.info(f"Updated permission rule: {role.value}.{feature_name}")
            return rule
    
    def delete_rule(self, role: UserRole, feature_name: str) -> bool:
        """Delete permission rule."""
        with get_session() as db:
            rule = db.exec(
                select(PermissionRule).where(
                    and_(
                        PermissionRule.role == role,
                        PermissionRule.feature_name == feature_name
                    )
                )
            ).first()
            
            if rule:
                db.delete(rule)
                db.commit()
                logger.info(f"Deleted permission rule: {role.value}.{feature_name}")
                return True
            
            return False
    
    def get_available_features(self) -> List[str]:
        """Get list of all available features."""
        with get_session() as db:
            features = db.exec(
                select(PermissionRule.feature_name).distinct()
            ).all()
            
            # Add some common features that might not have rules yet
            common_features = [
                "account_management", "group_monitoring", "marketing",
                "phone_checking", "group_invites", "message_fetching",
                "session_generator", "link_analysis", "keyword_monitoring"
            ]
            
            all_features = set(features + common_features)
            return sorted(list(all_features))
    
    def export_rules_to_dict(self) -> Dict[str, Dict[str, Any]]:
        """Export all rules to dictionary format."""
        rules = self.get_all_rules()
        
        result = {}
        for rule in rules:
            role_key = rule.role.value
            if role_key not in result:
                result[role_key] = {}
            
            result[role_key][rule.feature_name] = {
                "permission_level": rule.permission_level.value,
                "daily_limit": rule.daily_usage_limit,
                "monthly_limit": rule.monthly_usage_limit,
                "max_concurrent": rule.max_concurrent_operations
            }
        
        return result
    
    def import_rules_from_dict(self, rules_data: Dict[str, Dict[str, Any]]) -> int:
        """Import rules from dictionary format."""
        count = 0
        
        for role_name, features in rules_data.items():
            try:
                role = UserRole(role_name)
                
                for feature_name, rule_data in features.items():
                    permission_level = PermissionLevel(rule_data["permission_level"])
                    
                    self.create_or_update_rule(
                        role=role,
                        feature_name=feature_name,
                        permission_level=permission_level,
                        daily_limit=rule_data.get("daily_limit"),
                        monthly_limit=rule_data.get("monthly_limit"),
                        max_concurrent=rule_data.get("max_concurrent")
                    )
                    count += 1
                    
            except ValueError as e:
                logger.error(f"Error importing rule for {role_name}.{feature_name}: {e}")
                continue
        
        logger.info(f"Imported {count} permission rules")
        return count