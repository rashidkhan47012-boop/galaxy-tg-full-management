"""Permission management and feature access control."""

from __future__ import annotations

import json
import logging
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Set
from functools import wraps

from sqlmodel import Session, select

from app.data.database import get_db_session
from app.data.auth_models import User, PermissionRule, UserRole, PermissionLevel, UsageRecord
from app.auth.user_session_manager import UserSessionManager

logger = logging.getLogger(__name__)


class PermissionManager:
    """Manages user permissions and feature access control."""
    
    def __init__(self, session_manager: UserSessionManager):
        self.session_manager = session_manager
        self._feature_registry: Dict[str, Dict[str, any]] = {}
        self._initialize_default_permissions()
    
    def _initialize_default_permissions(self) -> None:
        """Initialize default permission rules."""
        default_rules = [
            # Admin permissions (full access)
            {"role": UserRole.ADMIN, "feature": "account_management", "level": PermissionLevel.FULL},
            {"role": UserRole.ADMIN, "feature": "group_monitoring", "level": PermissionLevel.FULL},
            {"role": UserRole.ADMIN, "feature": "marketing", "level": PermissionLevel.FULL},
            {"role": UserRole.ADMIN, "feature": "phone_checking", "level": PermissionLevel.FULL},
            {"role": UserRole.ADMIN, "feature": "group_invites", "level": PermissionLevel.FULL},
            {"role": UserRole.ADMIN, "feature": "message_fetching", "level": PermissionLevel.FULL},
            {"role": UserRole.ADMIN, "feature": "session_generator", "level": PermissionLevel.FULL},
            
            # VIP permissions (most features)
            {"role": UserRole.VIP, "feature": "account_management", "level": PermissionLevel.FULL, "daily_limit": 480},
            {"role": UserRole.VIP, "feature": "group_monitoring", "level": PermissionLevel.FULL, "daily_limit": 360},
            {"role": UserRole.VIP, "feature": "marketing", "level": PermissionLevel.FULL, "daily_limit": 240},
            {"role": UserRole.VIP, "feature": "phone_checking", "level": PermissionLevel.FULL, "daily_limit": 120},
            {"role": UserRole.VIP, "feature": "group_invites", "level": PermissionLevel.FULL, "daily_limit": 180},
            {"role": UserRole.VIP, "feature": "message_fetching", "level": PermissionLevel.FULL, "daily_limit": 240},
            {"role": UserRole.VIP, "feature": "session_generator", "level": PermissionLevel.LIMITED, "daily_limit": 60},
            
            # Basic permissions (limited features)
            {"role": UserRole.BASIC, "feature": "account_management", "level": PermissionLevel.LIMITED, "daily_limit": 180},
            {"role": UserRole.BASIC, "feature": "group_monitoring", "level": PermissionLevel.LIMITED, "daily_limit": 120},
            {"role": UserRole.BASIC, "feature": "marketing", "level": PermissionLevel.DENIED},
            {"role": UserRole.BASIC, "feature": "phone_checking", "level": PermissionLevel.LIMITED, "daily_limit": 60},
            {"role": UserRole.BASIC, "feature": "group_invites", "level": PermissionLevel.LIMITED, "daily_limit": 30},
            {"role": UserRole.BASIC, "feature": "message_fetching", "level": PermissionLevel.READ_ONLY, "daily_limit": 60},
            {"role": UserRole.BASIC, "feature": "session_generator", "level": PermissionLevel.DENIED},
            
            # Trial permissions (very limited)
            {"role": UserRole.TRIAL, "feature": "account_management", "level": PermissionLevel.READ_ONLY, "daily_limit": 30},
            {"role": UserRole.TRIAL, "feature": "group_monitoring", "level": PermissionLevel.READ_ONLY, "daily_limit": 30},
            {"role": UserRole.TRIAL, "feature": "marketing", "level": PermissionLevel.DENIED},
            {"role": UserRole.TRIAL, "feature": "phone_checking", "level": PermissionLevel.DENIED},
            {"role": UserRole.TRIAL, "feature": "group_invites", "level": PermissionLevel.DENIED},
            {"role": UserRole.TRIAL, "feature": "message_fetching", "level": PermissionLevel.READ_ONLY, "daily_limit": 15},
            {"role": UserRole.TRIAL, "feature": "session_generator", "level": PermissionLevel.DENIED},
        ]
        
        with get_db_session() as db:
            # Check if rules already exist
            existing_count = db.exec(select(PermissionRule)).first()
            if existing_count is None:
                # Create default rules
                for rule_data in default_rules:
                    rule = PermissionRule(
                        role=rule_data["role"],
                        feature_name=rule_data["feature"],
                        permission_level=rule_data["level"],
                        daily_usage_limit=rule_data.get("daily_limit"),
                        max_concurrent_operations=1
                    )
                    db.add(rule)
                
                db.commit()
                logger.info("Initialized default permission rules")
    
    def register_feature(self, feature_name: str, display_name: str, 
                        description: str, category: str = "general") -> None:
        """Register a feature for permission management."""
        self._feature_registry[feature_name] = {
            "display_name": display_name,
            "description": description,
            "category": category
        }
    
    def check_permission(self, session_token: str, feature_name: str, 
                        operation: str = "use") -> Dict[str, any]:
        """
        Check if user has permission for a specific feature operation.
        
        Args:
            session_token: User session token
            feature_name: Name of the feature
            operation: Type of operation (use, read, write, admin)
            
        Returns:
            Dictionary with permission status and details
        """
        # Get user from session
        user = self.session_manager.get_user_by_session(session_token)
        if not user:
            return {"allowed": False, "reason": "Invalid session"}
        
        # Check license expiration
        if user.license_expires_at and datetime.now() > user.license_expires_at:
            return {"allowed": False, "reason": "License expired"}
        
        # Get permission rule for user role and feature
        with get_db_session() as db:
            permission_rule = db.exec(
                select(PermissionRule).where(
                    PermissionRule.role == user.role,
                    PermissionRule.feature_name == feature_name
                )
            ).first()
        
        if not permission_rule:
            return {"allowed": False, "reason": "Feature not available for your role"}
        
        # Check permission level
        if permission_rule.permission_level == PermissionLevel.DENIED:
            return {"allowed": False, "reason": "Feature access denied"}
        
        if operation in ["write", "admin"] and permission_rule.permission_level == PermissionLevel.READ_ONLY:
            return {"allowed": False, "reason": "Read-only access only"}
        
        # Check daily usage limit
        if permission_rule.daily_usage_limit:
            daily_usage = self.session_manager.get_daily_usage(user.id)
            
            # Get feature-specific usage (simplified - using total usage)
            if daily_usage.usage_minutes >= permission_rule.daily_usage_limit:
                return {
                    "allowed": False,
                    "reason": "Daily usage limit exceeded for this feature",
                    "used_minutes": daily_usage.usage_minutes,
                    "limit_minutes": permission_rule.daily_usage_limit
                }
        
        # Check global usage limits
        usage_check = self.session_manager.check_usage_limit(user.id)
        if not usage_check.get("allowed"):
            return usage_check
        
        # Permission granted
        return {
            "allowed": True,
            "permission_level": permission_rule.permission_level.value,
            "daily_limit": permission_rule.daily_usage_limit,
            "remaining_minutes": usage_check.get("remaining_daily_minutes"),
            "max_concurrent": permission_rule.max_concurrent_operations
        }
    
    def require_permission(self, feature_name: str, operation: str = "use"):
        """
        Decorator to require permission for a method.
        
        Usage:
            @permission_manager.require_permission("marketing", "write")
            def start_marketing_campaign(self, session_token, ...):
                # Method implementation
        """
        def decorator(func):
            @wraps(func)
            def wrapper(*args, **kwargs):
                # Extract session_token from args or kwargs
                session_token = None
                if args and len(args) > 1:
                    session_token = args[1]  # Assume second argument is session_token
                elif "session_token" in kwargs:
                    session_token = kwargs["session_token"]
                
                if not session_token:
                    raise PermissionError("Session token required")
                
                # Check permission
                permission = self.check_permission(session_token, feature_name, operation)
                if not permission["allowed"]:
                    raise PermissionError(permission["reason"])
                
                return func(*args, **kwargs)
            return wrapper
        return decorator
    
    def get_user_permissions(self, session_token: str) -> Dict[str, Dict[str, any]]:
        """Get all permissions for a user."""
        user = self.session_manager.get_user_by_session(session_token)
        if not user:
            return {}
        
        with get_db_session() as db:
            rules = db.exec(
                select(PermissionRule).where(PermissionRule.role == user.role)
            ).all()
        
        permissions = {}
        for rule in rules:
            permissions[rule.feature_name] = {
                "level": rule.permission_level.value,
                "daily_limit": rule.daily_usage_limit,
                "monthly_limit": rule.monthly_usage_limit,
                "max_concurrent": rule.max_concurrent_operations
            }
        
        return permissions
    
    def update_permission_rule(self, role: UserRole, feature_name: str, 
                             permission_level: PermissionLevel,
                             daily_limit: Optional[int] = None,
                             monthly_limit: Optional[int] = None,
                             max_concurrent: Optional[int] = None) -> bool:
        """Update permission rule for a role and feature."""
        with get_db_session() as db:
            rule = db.exec(
                select(PermissionRule).where(
                    PermissionRule.role == role,
                    PermissionRule.feature_name == feature_name
                )
            ).first()
            
            if not rule:
                rule = PermissionRule(
                    role=role,
                    feature_name=feature_name,
                    permission_level=permission_level
                )
            else:
                rule.permission_level = permission_level
            
            if daily_limit is not None:
                rule.daily_usage_limit = daily_limit
            if monthly_limit is not None:
                rule.monthly_usage_limit = monthly_limit
            if max_concurrent is not None:
                rule.max_concurrent_operations = max_concurrent
            
            db.add(rule)
            db.commit()
            
            logger.info(f"Updated permission rule: {role.value}.{feature_name} = {permission_level.value}")
            return True
    
    def get_feature_usage_stats(self, feature_name: str, days: int = 30) -> Dict[str, any]:
        """Get usage statistics for a specific feature."""
        with get_db_session() as db:
            start_date = datetime.now() - timedelta(days=days)
            
            # Get all usage records for the period
            records = db.exec(
                select(UsageRecord).where(
                    UsageRecord.date >= start_date
                )
            ).all()
            
            feature_usage = []
            total_users = set()
            
            for record in records:
                try:
                    features_used = json.loads(record.features_used)
                    if feature_name in features_used:
                        feature_usage.append({
                            "user_id": record.user_id,
                            "date": record.date.date(),
                            "usage_minutes": record.usage_minutes
                        })
                        total_users.add(record.user_id)
                except json.JSONDecodeError:
                    continue
            
            total_minutes = sum(usage["usage_minutes"] for usage in feature_usage)
            
            return {
                "feature_name": feature_name,
                "period_days": days,
                "total_usage_minutes": total_minutes,
                "unique_users": len(total_users),
                "usage_sessions": len(feature_usage),
                "average_session_minutes": total_minutes / len(feature_usage) if feature_usage else 0,
                "daily_breakdown": feature_usage
            }
    
    def get_all_features(self) -> Dict[str, Dict[str, any]]:
        """Get all registered features with their metadata."""
        return self._feature_registry.copy()


# Global permission manager instance
_permission_manager: Optional[PermissionManager] = None


def get_permission_manager() -> PermissionManager:
    """Get global permission manager instance."""
    global _permission_manager
    if _permission_manager is None:
        from app.auth.user_session_manager import UserSessionManager
        session_manager = UserSessionManager()
        _permission_manager = PermissionManager(session_manager)
    return _permission_manager