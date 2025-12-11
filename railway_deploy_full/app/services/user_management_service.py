"""User management service with business logic."""

from __future__ import annotations

import logging
from datetime import datetime, timedelta
from typing import List, Optional, Dict, Any, Tuple

from app.data.user_repository import UserRepository, PermissionRuleRepository
from app.data.auth_models import User, UserRole, PermissionLevel
from app.auth.crypto_utils import CryptoUtils
from app.auth.hardware_fingerprint import HardwareFingerprint
from app.auth.user_session_manager import UserSessionManager

logger = logging.getLogger(__name__)


class UserManagementService:
    """Service for managing users and permissions."""
    
    def __init__(self):
        self.user_repo = UserRepository()
        self.permission_repo = PermissionRuleRepository()
        self.session_manager = UserSessionManager()
    
    def get_users_with_stats(self, page: int = 1, page_size: int = 50,
                           search: Optional[str] = None,
                           role_filter: Optional[UserRole] = None) -> Dict[str, Any]:
        """Get users with pagination and statistics."""
        offset = (page - 1) * page_size
        
        users = self.user_repo.get_all_users(
            limit=page_size,
            offset=offset,
            search=search,
            role_filter=role_filter
        )
        
        total_count = self.user_repo.get_user_count(
            search=search,
            role_filter=role_filter
        )
        
        # Add usage stats to each user
        users_with_stats = []
        for user in users:
            usage_summary = self.user_repo.get_user_usage_summary(user.id, 7)  # Last 7 days
            active_sessions = self.user_repo.get_user_sessions(user.id, active_only=True)
            
            user_data = {
                "user": user,
                "usage_summary": usage_summary,
                "active_sessions_count": len(active_sessions),
                "license_status": self._get_license_status(user),
                "last_login": self._get_last_login(user.id)
            }
            users_with_stats.append(user_data)
        
        total_pages = (total_count + page_size - 1) // page_size
        
        return {
            "users": users_with_stats,
            "pagination": {
                "current_page": page,
                "page_size": page_size,
                "total_count": total_count,
                "total_pages": total_pages,
                "has_next": page < total_pages,
                "has_prev": page > 1
            }
        }
    
    def create_user(self, username: str, email: Optional[str], 
                   password: str, role: UserRole,
                   daily_limit: Optional[int] = None,
                   license_days: Optional[int] = None) -> User:
        """Create a new user with proper defaults."""
        # Hash password
        password_hash, salt = CryptoUtils.hash_password(password)
        
        # Set default daily limits based on role
        if daily_limit is None:
            daily_limit = self._get_default_daily_limit(role)
        
        # Set license expiration
        license_expires_at = None
        if license_days and license_days > 0:
            license_expires_at = datetime.now() + timedelta(days=license_days)
        
        # Generate hardware fingerprint (will be updated on first login)
        hardware_fp = HardwareFingerprint.generate()
        
        # Create user
        user = User(
            username=username,
            email=email,
            password_hash=password_hash,
            password_salt=salt,
            role=role,
            daily_usage_limit=daily_limit,
            license_expires_at=license_expires_at,
            hardware_fingerprint=hardware_fp,
            is_active=True
        )
        
        # Generate license key if needed
        if license_expires_at:
            user.license_key = CryptoUtils.generate_license_token(
                user_id=hash(username) % 1000000,
                expires_at=license_expires_at,
                secret_key="demo-secret-key"  # In production, use proper secret
            )
        
        created_user = self.user_repo.create_user(user)
        
        logger.info(f"Created user {username} with role {role.value}")
        return created_user
    
    def update_user(self, user_id: int, updates: Dict[str, Any]) -> Optional[User]:
        """Update user with validation."""
        # Handle password update
        if "password" in updates and updates["password"]:
            password_hash, salt = CryptoUtils.hash_password(updates["password"])
            updates["password_hash"] = password_hash
            updates["password_salt"] = salt
            del updates["password"]  # Remove plain password
        
        # Handle license days update
        if "license_days" in updates:
            license_days = updates.pop("license_days")
            if license_days and license_days > 0:
                updates["license_expires_at"] = datetime.now() + timedelta(days=license_days)
            else:
                updates["license_expires_at"] = None
                updates["license_key"] = None
        
        # Generate new license key if expiration was updated
        if "license_expires_at" in updates and updates["license_expires_at"]:
            user = self.user_repo.get_user_by_id(user_id)
            if user:
                updates["license_key"] = CryptoUtils.generate_license_token(
                    user_id=user_id,
                    expires_at=updates["license_expires_at"],
                    secret_key="demo-secret-key"
                )
        
        return self.user_repo.update_user(user_id, updates)
    
    def delete_user(self, user_id: int, current_user_id: int) -> Tuple[bool, str]:
        """Delete user with safety checks."""
        if user_id == current_user_id:
            return False, "Cannot delete yourself"
        
        user = self.user_repo.get_user_by_id(user_id)
        if not user:
            return False, "User not found"
        
        # Check if user has active sessions
        active_sessions = self.user_repo.get_user_sessions(user_id, active_only=True)
        if active_sessions:
            # Terminate sessions first
            self.user_repo.terminate_user_sessions(user_id)
            logger.info(f"Terminated {len(active_sessions)} active sessions for user {user.username}")
        
        success = self.user_repo.delete_user(user_id)
        message = f"User {user.username} deleted successfully" if success else "Failed to delete user"
        
        return success, message
    
    def toggle_user_status(self, user_id: int) -> Optional[User]:
        """Toggle user active status."""
        user = self.user_repo.get_user_by_id(user_id)
        if not user:
            return None
        
        new_status = not user.is_active
        
        # If deactivating, terminate all sessions
        if not new_status:
            self.user_repo.terminate_user_sessions(user_id)
        
        return self.user_repo.update_user(user_id, {"is_active": new_status})
    
    def reset_user_password(self, user_id: int, new_password: str) -> bool:
        """Reset user password."""
        updated_user = self.update_user(user_id, {"password": new_password})
        return updated_user is not None
    
    def extend_license(self, user_id: int, days: int) -> Optional[User]:
        """Extend user license by specified days."""
        user = self.user_repo.get_user_by_id(user_id)
        if not user:
            return None
        
        current_expiry = user.license_expires_at or datetime.now()
        new_expiry = max(current_expiry, datetime.now()) + timedelta(days=days)
        
        return self.update_user(user_id, {"license_expires_at": new_expiry})
    
    def get_user_detailed_stats(self, user_id: int) -> Optional[Dict[str, Any]]:
        """Get detailed statistics for a user."""
        user = self.user_repo.get_user_by_id(user_id)
        if not user:
            return None
        
        # Usage statistics for different periods
        stats_7d = self.user_repo.get_user_usage_summary(user_id, 7)
        stats_30d = self.user_repo.get_user_usage_summary(user_id, 30)
        
        # Session information
        all_sessions = self.user_repo.get_user_sessions(user_id)
        active_sessions = self.user_repo.get_user_sessions(user_id, active_only=True)
        
        # License status
        license_status = self._get_license_status(user)
        
        # Recent activity
        recent_sessions = all_sessions[:10]  # Last 10 sessions
        
        return {
            "user": user,
            "usage_stats": {
                "7_days": stats_7d,
                "30_days": stats_30d
            },
            "sessions": {
                "total": len(all_sessions),
                "active": len(active_sessions),
                "recent": recent_sessions
            },
            "license_status": license_status,
            "last_login": self._get_last_login(user_id)
        }
    
    def get_system_statistics(self) -> Dict[str, Any]:
        """Get overall system statistics."""
        user_stats = self.user_repo.get_users_statistics()
        
        # Add permission rules count
        all_rules = self.permission_repo.get_all_rules()
        rules_by_role = {}
        for rule in all_rules:
            role_name = rule.role.value
            rules_by_role[role_name] = rules_by_role.get(role_name, 0) + 1
        
        return {
            "users": user_stats,
            "permission_rules": {
                "total": len(all_rules),
                "by_role": rules_by_role
            }
        }
    
    def bulk_update_users(self, user_ids: List[int], 
                         updates: Dict[str, Any]) -> Dict[str, Any]:
        """Bulk update multiple users."""
        results = {
            "success": [],
            "failed": [],
            "total": len(user_ids)
        }
        
        for user_id in user_ids:
            try:
                user = self.update_user(user_id, updates.copy())
                if user:
                    results["success"].append(user_id)
                else:
                    results["failed"].append((user_id, "User not found"))
            except Exception as e:
                results["failed"].append((user_id, str(e)))
        
        logger.info(f"Bulk update: {len(results['success'])} success, {len(results['failed'])} failed")
        return results
    
    def export_users_data(self, include_usage: bool = True) -> Dict[str, Any]:
        """Export users data for backup/analysis."""
        all_users = self.user_repo.get_all_users()
        
        export_data = {
            "export_time": datetime.now().isoformat(),
            "users": [],
            "statistics": self.get_system_statistics()
        }
        
        for user in all_users:
            user_data = {
                "id": user.id,
                "username": user.username,
                "email": user.email,
                "role": user.role.value,
                "is_active": user.is_active,
                "daily_usage_limit": user.daily_usage_limit,
                "license_expires_at": user.license_expires_at.isoformat() if user.license_expires_at else None,
                "created_at": user.created_at.isoformat(),
                "updated_at": user.updated_at.isoformat()
            }
            
            if include_usage:
                user_data["usage_summary"] = self.user_repo.get_user_usage_summary(user.id, 30)
            
            export_data["users"].append(user_data)
        
        return export_data
    
    def _get_default_daily_limit(self, role: UserRole) -> int:
        """Get default daily usage limit for role."""
        defaults = {
            UserRole.ADMIN: 999999,  # Unlimited
            UserRole.VIP: 480,       # 8 hours
            UserRole.BASIC: 180,     # 3 hours
            UserRole.TRIAL: 60       # 1 hour
        }
        return defaults.get(role, 60)
    
    def _get_license_status(self, user: User) -> Dict[str, Any]:
        """Get license status information."""
        if not user.license_expires_at:
            return {
                "status": "unlimited",
                "message": "Unlimited license",
                "days_remaining": None,
                "expired": False
            }
        
        now = datetime.now()
        if now > user.license_expires_at:
            return {
                "status": "expired",
                "message": "License expired",
                "days_remaining": 0,
                "expired": True
            }
        
        days_remaining = (user.license_expires_at - now).days
        
        if days_remaining <= 7:
            status = "expiring_soon"
            message = f"Expires in {days_remaining} days"
        elif days_remaining <= 30:
            status = "expiring"
            message = f"Expires in {days_remaining} days"
        else:
            status = "active"
            message = f"Valid for {days_remaining} days"
        
        return {
            "status": status,
            "message": message,
            "days_remaining": days_remaining,
            "expired": False
        }
    
    def _get_last_login(self, user_id: int) -> Optional[datetime]:
        """Get user's last login time."""
        sessions = self.user_repo.get_user_sessions(user_id)
        if sessions:
            return max(session.started_at for session in sessions)
        return None


class PermissionManagementService:
    """Service for managing permission rules."""
    
    def __init__(self):
        self.permission_repo = PermissionRuleRepository()
    
    def get_permission_matrix(self) -> Dict[str, Any]:
        """Get complete permission matrix."""
        all_rules = self.permission_repo.get_all_rules()
        features = self.permission_repo.get_available_features()
        
        # Create matrix structure
        matrix = {}
        for role in UserRole:
            matrix[role.value] = {}
            for feature in features:
                matrix[role.value][feature] = {
                    "permission_level": "denied",
                    "daily_limit": None,
                    "monthly_limit": None,
                    "max_concurrent": None
                }
        
        # Fill in actual rules
        for rule in all_rules:
            matrix[rule.role.value][rule.feature_name] = {
                "permission_level": rule.permission_level.value,
                "daily_limit": rule.daily_usage_limit,
                "monthly_limit": rule.monthly_usage_limit,
                "max_concurrent": rule.max_concurrent_operations
            }
        
        return {
            "features": features,
            "roles": [role.value for role in UserRole],
            "matrix": matrix,
            "permission_levels": [level.value for level in PermissionLevel]
        }
    
    def update_permission_rule(self, role: UserRole, feature_name: str,
                              permission_level: PermissionLevel,
                              daily_limit: Optional[int] = None,
                              monthly_limit: Optional[int] = None,
                              max_concurrent: Optional[int] = None) -> bool:
        """Update permission rule."""
        try:
            self.permission_repo.create_or_update_rule(
                role=role,
                feature_name=feature_name,
                permission_level=permission_level,
                daily_limit=daily_limit,
                monthly_limit=monthly_limit,
                max_concurrent=max_concurrent
            )
            return True
        except Exception as e:
            logger.error(f"Failed to update permission rule: {e}")
            return False
    
    def bulk_update_role_permissions(self, role: UserRole, 
                                   permissions: Dict[str, Dict[str, Any]]) -> Dict[str, Any]:
        """Bulk update all permissions for a role."""
        results = {"success": [], "failed": []}
        
        for feature_name, rule_data in permissions.items():
            try:
                permission_level = PermissionLevel(rule_data["permission_level"])
                
                success = self.update_permission_rule(
                    role=role,
                    feature_name=feature_name,
                    permission_level=permission_level,
                    daily_limit=rule_data.get("daily_limit"),
                    monthly_limit=rule_data.get("monthly_limit"),
                    max_concurrent=rule_data.get("max_concurrent")
                )
                
                if success:
                    results["success"].append(feature_name)
                else:
                    results["failed"].append((feature_name, "Update failed"))
                    
            except Exception as e:
                results["failed"].append((feature_name, str(e)))
        
        return results
    
    def copy_role_permissions(self, from_role: UserRole, to_role: UserRole) -> int:
        """Copy permissions from one role to another."""
        source_rules = self.permission_repo.get_rules_by_role(from_role)
        count = 0
        
        for rule in source_rules:
            try:
                self.permission_repo.create_or_update_rule(
                    role=to_role,
                    feature_name=rule.feature_name,
                    permission_level=rule.permission_level,
                    daily_limit=rule.daily_usage_limit,
                    monthly_limit=rule.monthly_usage_limit,
                    max_concurrent=rule.max_concurrent_operations
                )
                count += 1
            except Exception as e:
                logger.error(f"Failed to copy rule {rule.feature_name}: {e}")
        
        logger.info(f"Copied {count} permissions from {from_role.value} to {to_role.value}")
        return count
    
    def export_permissions(self) -> Dict[str, Any]:
        """Export permission rules."""
        return {
            "export_time": datetime.now().isoformat(),
            "rules": self.permission_repo.export_rules_to_dict()
        }
    
    def import_permissions(self, rules_data: Dict[str, Dict[str, Any]]) -> int:
        """Import permission rules."""
        return self.permission_repo.import_rules_from_dict(rules_data)