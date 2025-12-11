"""Authenticated Group Inviter Service with permission and usage tracking."""

from __future__ import annotations

import logging
from typing import Optional, Dict, Any, List
from datetime import datetime

from app.services.group_inviter import GroupInviteService
from app.services.auth_protected_service import ProtectedServiceMixin
from app.auth.usage_monitor import require_feature_access, track_feature_usage
from app.data.repository import AccountRepository, GroupInviteRepository
from app.data.models import GroupInviteEntry

logger = logging.getLogger(__name__)


class AuthenticatedGroupInviteService(ProtectedServiceMixin, GroupInviteService):
    """
    Group invite service with authentication and permission controls.
    
    Extends GroupInviteService with:
    - User authentication checks
    - Permission validation for group invitations
    - Usage time tracking
    - Invite quota enforcement
    """
    
    def __init__(self, 
                 account_repo: Optional[AccountRepository] = None,
                 invite_repo: Optional[GroupInviteRepository] = None,
                 session_token: Optional[str] = None):
        """Initialize authenticated group invite service."""
        # Initialize parent classes
        ProtectedServiceMixin.__init__(self)
        GroupInviteService.__init__(
            self,
            account_repo=account_repo,
            invite_repo=invite_repo
        )
        
        # Set session token if provided
        if session_token:
            self.set_session_token(session_token)
        
        logger.info("Authenticated group invite service initialized")
    
    @require_feature_access("group_invites", "write")
    @track_feature_usage("group_invites")
    def create_invite_task(self,
                          task_id: int,
                          account_ids: List[int],
                          entries: List[GroupInviteEntry],
                          target_group: str,
                          delay_min: int = 2,
                          delay_max: int = 5,
                          per_account_interval: int = 8,
                          step_delay_min: int = 8,
                          step_delay_max: int = 10,
                          batch_size: int = 1,
                          max_parallel_accounts: int = 3) -> Dict[str, Any]:
        """
        Create group invite task with authentication protection.
        
        Requires 'group_invites' feature access with 'write' permission.
        """
        session_token = self.require_session()
        logger.info(f"Creating invite task {task_id} for {len(entries)} entries")
        
        # Additional validation for group invites
        validation = self.access_validator.validate_access(session_token, "group_invites", "write")
        
        # Check remaining usage time
        remaining_minutes = validation.get("remaining_minutes", 0)
        if remaining_minutes < 15:  # Minimum 15 minutes required for invite operations
            raise PermissionError(
                f"Insufficient time remaining for group invitations. "
                f"Required: 15 minutes, Available: {remaining_minutes} minutes"
            )
        
        # Check daily invite limits
        daily_invite_limit = validation.get("daily_invite_limit", 500)
        used_invites_today = validation.get("used_invites_today", 0)
        
        if used_invites_today + len(entries) > daily_invite_limit:
            raise PermissionError(
                f"Daily invite limit exceeded. "
                f"Available: {daily_invite_limit - used_invites_today}, "
                f"Requested: {len(entries)}"
            )
        
        # Check concurrent task limit
        max_concurrent = validation.get("max_concurrent_tasks", 2)
        # In real implementation, count active tasks
        active_tasks_count = 0  # Would get from task tracker
        
        if active_tasks_count >= max_concurrent:
            raise PermissionError(
                f"Maximum concurrent invite tasks limit reached. "
                f"Active: {active_tasks_count}, Limit: {max_concurrent}"
            )
        
        try:
            # Validate accounts exist and are accessible
            valid_account_ids = []
            for account_id in account_ids:
                account = self.account_repo.get(account_id)
                if account and getattr(account, 'enabled', True):
                    valid_account_ids.append(account_id)
                else:
                    logger.warning(f"Account {account_id} not found or disabled, skipping")
            
            if not valid_account_ids:
                return {"success": False, "error": "No valid accounts provided"}
            
            # Create the invite task using parent class method
            self.create_task(
                task_id=task_id,
                account_ids=valid_account_ids,
                entries=entries,
                delay_min=delay_min,
                delay_max=delay_max,
                per_account_interval=per_account_interval,
                step_delay_min=step_delay_min,
                step_delay_max=step_delay_max,
                target_group=target_group,
                batch_size=batch_size,
                max_parallel_accounts=max_parallel_accounts
            )
            
            logger.info(f"Invite task {task_id} created successfully with {len(valid_account_ids)} accounts")
            return {
                "success": True,
                "task_id": task_id,
                "accounts_count": len(valid_account_ids),
                "entries_count": len(entries),
                "target_group": target_group,
                "message": f"Invite task created for {len(entries)} entries using {len(valid_account_ids)} accounts"
            }
            
        except Exception as e:
            logger.error(f"Failed to create invite task {task_id}: {e}")
            return {"success": False, "error": str(e)}
    
    @require_feature_access("group_invites", "read")
    def get_invite_status(self) -> Dict[str, Any]:
        """Get current invite task status with read permission check."""
        session_token = self.require_session()
        
        try:
            # Get account status from parent class
            account_status = self.get_account_status()
            
            # Build status summary
            active_accounts = len([acc for acc, status in account_status.items() 
                                 if status.get("cooldown_remaining", 0) > 0])
            
            return {
                "active_accounts": active_accounts,
                "total_accounts_monitored": len(account_status),
                "account_details": account_status,
                "service_running": bool(self._thread and self._thread.is_alive()),
                "timestamp": datetime.now().isoformat()
            }
            
        except Exception as e:
            logger.error(f"Failed to get invite status: {e}")
            return {"error": str(e)}
    
    @require_feature_access("group_invites", "write")
    def stop_invite_service(self) -> Dict[str, Any]:
        """Stop the invite service with permission check."""
        session_token = self.require_session()
        
        try:
            self.stop()
            logger.info("Invite service stopped by authenticated user")
            return {"success": True, "message": "Invite service stopped successfully"}
            
        except Exception as e:
            logger.error(f"Failed to stop invite service: {e}")
            return {"success": False, "error": str(e)}
    
    @require_feature_access("group_invites", "write") 
    def configure_invite_settings(self,
                                 delay_min: int,
                                 delay_max: int,
                                 per_account_interval: int,
                                 step_delay_min: int = 8,
                                 step_delay_max: int = 10,
                                 batch_size: int = 1,
                                 max_parallel_accounts: int = 3) -> Dict[str, Any]:
        """Configure invite service settings with permission check."""
        session_token = self.require_session()
        
        try:
            self.configure(
                delay_min=delay_min,
                delay_max=delay_max,
                per_account_interval=per_account_interval,
                step_delay_min=step_delay_min,
                step_delay_max=step_delay_max,
                batch_size=batch_size,
                max_parallel_accounts=max_parallel_accounts
            )
            
            logger.info(f"Invite settings updated: delay={delay_min}-{delay_max}s, interval={per_account_interval}s")
            return {
                "success": True,
                "settings": {
                    "delay_min": delay_min,
                    "delay_max": delay_max,
                    "per_account_interval": per_account_interval,
                    "step_delay_min": step_delay_min,
                    "step_delay_max": step_delay_max,
                    "batch_size": batch_size,
                    "max_parallel_accounts": max_parallel_accounts
                },
                "message": "Invite settings updated successfully"
            }
            
        except Exception as e:
            logger.error(f"Failed to configure invite settings: {e}")
            return {"success": False, "error": str(e)}
    
    def get_user_invite_permissions(self) -> Dict[str, Any]:
        """Get current user's invite permissions and limits."""
        session_token = self.require_session()
        
        # Get detailed permissions for invite features
        invite_features = {
            "group_invites": "write",
            "invite_monitoring": "read"
        }
        
        permissions = self.access_validator.validate_batch_access(session_token, invite_features)
        
        # Add invite-specific limits
        permissions["limits"] = {
            "max_concurrent_tasks": permissions.get("group_invites", {}).get("max_concurrent_tasks", 2),
            "daily_invite_limit": permissions.get("group_invites", {}).get("daily_invite_limit", 500),
            "used_invites_today": permissions.get("group_invites", {}).get("used_invites_today", 0),
            "remaining_minutes": permissions.get("group_invites", {}).get("remaining_minutes", 0)
        }
        
        return permissions


class GroupInviteServiceFactory:
    """Factory for creating authenticated or regular group invite service."""
    
    @staticmethod
    def create_service(session_token: Optional[str] = None,
                      account_repo: Optional[AccountRepository] = None,
                      invite_repo: Optional[GroupInviteRepository] = None) -> GroupInviteService:
        """
        Create appropriate group invite service based on authentication requirement.
        """
        if session_token:
            # Create authenticated service
            return AuthenticatedGroupInviteService(
                account_repo=account_repo,
                invite_repo=invite_repo,
                session_token=session_token
            )
        else:
            # Create regular service for backward compatibility
            return GroupInviteService(
                account_repo=account_repo,
                invite_repo=invite_repo
            )


# Global instance management
_invite_service_instance: Optional[AuthenticatedGroupInviteService] = None

def get_authenticated_invite_service(session_token: str) -> AuthenticatedGroupInviteService:
    """Get global authenticated invite service instance."""
    global _invite_service_instance
    
    if _invite_service_instance is None or _invite_service_instance._session_token != session_token:
        _invite_service_instance = AuthenticatedGroupInviteService(
            account_repo=AccountRepository(),
            invite_repo=GroupInviteRepository(),
            session_token=session_token
        )
    
    return _invite_service_instance