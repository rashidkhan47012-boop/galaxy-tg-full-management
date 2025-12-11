"""Authenticated Account Status Service with permission and usage tracking."""

from __future__ import annotations

import asyncio
import logging
from typing import Optional, Dict, Any, List, Sequence
from datetime import datetime

from app.services.account_status_service import AccountStatusService, AccountStatusResult
from app.services.auth_protected_service import ProtectedServiceMixin
from app.auth.usage_monitor import require_feature_access, track_feature_usage
from app.data.repository import AccountRepository
from app.services.telethon_client import TelethonClientFactory

logger = logging.getLogger(__name__)


class AuthenticatedAccountStatusService(ProtectedServiceMixin, AccountStatusService):
    """
    Account status service with authentication and permission controls.
    
    Extends AccountStatusService with:
    - User authentication checks
    - Permission validation for account operations
    - Usage time tracking  
    - Account access quotas
    """
    
    def __init__(self, 
                 account_repo: Optional[AccountRepository] = None,
                 client_factory: Optional[TelethonClientFactory] = None,
                 session_token: Optional[str] = None):
        """Initialize authenticated account status service."""
        # Initialize parent classes
        ProtectedServiceMixin.__init__(self)
        AccountStatusService.__init__(
            self,
            account_repo=account_repo,
            client_factory=client_factory
        )
        
        # Set session token if provided
        if session_token:
            self.set_session_token(session_token)
        
        logger.info("Authenticated account status service initialized")
    
    @require_feature_access("account_management", "read")
    @track_feature_usage("account_management")
    def check_accounts_authenticated(self, account_ids: Sequence[int]) -> Dict[str, Any]:
        """
        Check account status with authentication protection.
        
        Requires 'account_management' feature access with 'read' permission.
        """
        session_token = self.require_session()
        account_ids_list = list(account_ids)
        logger.info(f"Checking status for {len(account_ids_list)} accounts")
        
        # Additional validation for account access
        validation = self.access_validator.validate_access(session_token, "account_management", "read")
        
        # Check remaining usage time
        remaining_minutes = validation.get("remaining_minutes", 0)
        if remaining_minutes < 10:  # Minimum 10 minutes required for account checks
            raise PermissionError(
                f"Insufficient time remaining for account operations. "
                f"Required: 10 minutes, Available: {remaining_minutes} minutes"
            )
        
        # Check account access limits
        max_account_checks = validation.get("max_account_checks", 20)
        if len(account_ids_list) > max_account_checks:
            raise PermissionError(
                f"Account check limit exceeded. "
                f"Limit: {max_account_checks}, Requested: {len(account_ids_list)}"
            )
        
        # Check daily operation limits
        daily_operations_limit = validation.get("daily_operations_limit", 100)
        used_operations_today = validation.get("used_operations_today", 0)
        
        if used_operations_today + len(account_ids_list) > daily_operations_limit:
            raise PermissionError(
                f"Daily account operations limit exceeded. "
                f"Available: {daily_operations_limit - used_operations_today}, "
                f"Requested: {len(account_ids_list)}"
            )
        
        try:
            # Validate accounts exist and are accessible
            valid_account_ids = []
            for account_id in account_ids_list:
                account = self.account_repo.get(account_id)
                if account:
                    valid_account_ids.append(account_id)
                else:
                    logger.warning(f"Account {account_id} not found, skipping")
            
            if not valid_account_ids:
                return {"success": False, "error": "No valid accounts provided", "results": []}
            
            # Check accounts using parent class method
            results = self.check_accounts_sync(valid_account_ids)
            
            # Convert results to dictionaries
            result_dicts = []
            for result in results:
                result_dicts.append({
                    "account_id": result.account_id,
                    "status": result.status,
                    "message": result.message,
                    "checked_at": datetime.now().isoformat()
                })
            
            # Summarize results
            status_summary = {}
            for result in result_dicts:
                status = result["status"]
                status_summary[status] = status_summary.get(status, 0) + 1
            
            logger.info(f"Completed status check for {len(result_dicts)} accounts")
            return {
                "success": True,
                "results": result_dicts,
                "summary": {
                    "total_checked": len(result_dicts),
                    "status_breakdown": status_summary,
                    "healthy_accounts": status_summary.get("正常", 0),
                    "problematic_accounts": len(result_dicts) - status_summary.get("正常", 0)
                },
                "timestamp": datetime.now().isoformat()
            }
            
        except Exception as e:
            logger.error(f"Failed to check account status: {e}")
            return {"success": False, "error": str(e), "results": []}
    
    @require_feature_access("account_management", "write")
    @track_feature_usage("account_management")
    def update_account_usernames(self, username_mapping: Dict[int, str]) -> Dict[str, Any]:
        """Update account usernames with authentication protection."""
        session_token = self.require_session()
        logger.info(f"Updating usernames for {len(username_mapping)} accounts")
        
        # Validate write permissions
        validation = self.access_validator.validate_access(session_token, "account_management", "write")
        
        # Check account modification limits
        max_modifications = validation.get("max_modifications_per_day", 10)
        used_modifications_today = validation.get("used_modifications_today", 0)
        
        if used_modifications_today + len(username_mapping) > max_modifications:
            raise PermissionError(
                f"Daily account modification limit exceeded. "
                f"Available: {max_modifications - used_modifications_today}, "
                f"Requested: {len(username_mapping)}"
            )
        
        try:
            # Validate accounts exist
            valid_mapping = {}
            for account_id, username in username_mapping.items():
                account = self.account_repo.get(account_id)
                if account:
                    valid_mapping[account_id] = username
                else:
                    logger.warning(f"Account {account_id} not found, skipping username update")
            
            if not valid_mapping:
                return {"success": False, "error": "No valid accounts provided", "results": {}}
            
            # Update usernames using async method
            results = asyncio.run(self.change_usernames(valid_mapping))
            
            logger.info(f"Username update completed: {results}")
            return {
                "success": True,
                "results": results,
                "accounts_processed": len(valid_mapping),
                "timestamp": datetime.now().isoformat()
            }
            
        except Exception as e:
            logger.error(f"Failed to update account usernames: {e}")
            return {"success": False, "error": str(e), "results": {}}
    
    @require_feature_access("account_management", "write")
    @track_feature_usage("account_management")
    def refresh_account_info(self, account_ids: Sequence[int]) -> Dict[str, Any]:
        """Refresh account information (usernames, phones, display names)."""
        session_token = self.require_session()
        account_ids_list = list(account_ids)
        logger.info(f"Refreshing info for {len(account_ids_list)} accounts")
        
        # Validate write permissions and limits
        validation = self.access_validator.validate_access(session_token, "account_management", "write")
        max_refreshes = validation.get("max_refreshes_per_day", 50)
        used_refreshes_today = validation.get("used_refreshes_today", 0)
        
        if used_refreshes_today + len(account_ids_list) > max_refreshes:
            raise PermissionError(
                f"Daily account refresh limit exceeded. "
                f"Available: {max_refreshes - used_refreshes_today}, "
                f"Requested: {len(account_ids_list)}"
            )
        
        try:
            # Validate accounts exist
            valid_account_ids = []
            for account_id in account_ids_list:
                account = self.account_repo.get(account_id)
                if account:
                    valid_account_ids.append(account_id)
                else:
                    logger.warning(f"Account {account_id} not found, skipping refresh")
            
            if not valid_account_ids:
                return {"success": False, "error": "No valid accounts provided", "results": {}}
            
            # Refresh account information using async methods
            username_results = asyncio.run(self.fill_usernames(valid_account_ids))
            phone_results = asyncio.run(self.fill_phones(valid_account_ids))
            display_results = asyncio.run(self.fill_display_names(valid_account_ids))
            
            # Combine results
            combined_results = {
                "usernames": username_results,
                "phones": phone_results,
                "display_names": display_results
            }
            
            # Calculate overall statistics
            total_updated = (username_results.get("updated", 0) + 
                           phone_results.get("updated", 0) + 
                           display_results.get("updated", 0))
            
            total_errors = (username_results.get("errors", 0) + 
                          phone_results.get("errors", 0) + 
                          display_results.get("errors", 0))
            
            logger.info(f"Account refresh completed: {total_updated} updates, {total_errors} errors")
            return {
                "success": True,
                "results": combined_results,
                "summary": {
                    "accounts_processed": len(valid_account_ids),
                    "total_updates": total_updated,
                    "total_errors": total_errors
                },
                "timestamp": datetime.now().isoformat()
            }
            
        except Exception as e:
            logger.error(f"Failed to refresh account info: {e}")
            return {"success": False, "error": str(e), "results": {}}
    
    @require_feature_access("account_management", "read")
    def get_account_health_summary(self) -> Dict[str, Any]:
        """Get overall account health summary."""
        session_token = self.require_session()
        
        try:
            # Get all accounts from repository
            all_accounts = self.account_repo.list_all()
            
            # Categorize accounts by status
            status_counts = {}
            enabled_count = 0
            disabled_count = 0
            
            for account in all_accounts:
                status = getattr(account, 'status_text', 'unknown')
                status_counts[status] = status_counts.get(status, 0) + 1
                
                if getattr(account, 'enabled', True):
                    enabled_count += 1
                else:
                    disabled_count += 1
            
            # Calculate health metrics
            total_accounts = len(all_accounts)
            healthy_accounts = status_counts.get('正常', 0)
            health_percentage = (healthy_accounts / total_accounts * 100) if total_accounts > 0 else 0
            
            return {
                "total_accounts": total_accounts,
                "enabled_accounts": enabled_count,
                "disabled_accounts": disabled_count,
                "status_breakdown": status_counts,
                "health_metrics": {
                    "healthy_accounts": healthy_accounts,
                    "health_percentage": round(health_percentage, 2),
                    "problematic_accounts": total_accounts - healthy_accounts
                },
                "timestamp": datetime.now().isoformat()
            }
            
        except Exception as e:
            logger.error(f"Failed to get account health summary: {e}")
            return {"error": str(e)}
    
    def get_user_account_permissions(self) -> Dict[str, Any]:
        """Get current user's account management permissions and limits."""
        session_token = self.require_session()
        
        # Get detailed permissions for account features
        account_features = {
            "account_management": "write",
            "account_monitoring": "read"
        }
        
        permissions = self.access_validator.validate_batch_access(session_token, account_features)
        
        # Add account-specific limits
        permissions["limits"] = {
            "max_account_checks": permissions.get("account_management", {}).get("max_account_checks", 20),
            "max_modifications_per_day": permissions.get("account_management", {}).get("max_modifications_per_day", 10),
            "max_refreshes_per_day": permissions.get("account_management", {}).get("max_refreshes_per_day", 50),
            "daily_operations_limit": permissions.get("account_management", {}).get("daily_operations_limit", 100),
            "used_operations_today": permissions.get("account_management", {}).get("used_operations_today", 0),
            "remaining_minutes": permissions.get("account_management", {}).get("remaining_minutes", 0)
        }
        
        return permissions


class AccountStatusServiceFactory:
    """Factory for creating authenticated or regular account status service."""
    
    @staticmethod
    def create_service(session_token: Optional[str] = None,
                      account_repo: Optional[AccountRepository] = None,
                      client_factory: Optional[TelethonClientFactory] = None) -> AccountStatusService:
        """
        Create appropriate account status service based on authentication requirement.
        """
        if session_token:
            # Create authenticated service
            return AuthenticatedAccountStatusService(
                account_repo=account_repo,
                client_factory=client_factory,
                session_token=session_token
            )
        else:
            # Create regular service for backward compatibility
            return AccountStatusService(
                account_repo=account_repo,
                client_factory=client_factory
            )


# Global instance management
_account_status_service_instance: Optional[AuthenticatedAccountStatusService] = None

def get_authenticated_account_status_service(session_token: str) -> AuthenticatedAccountStatusService:
    """Get global authenticated account status service instance."""
    global _account_status_service_instance
    
    if _account_status_service_instance is None or _account_status_service_instance._session_token != session_token:
        _account_status_service_instance = AuthenticatedAccountStatusService(
            account_repo=AccountRepository(),
            client_factory=TelethonClientFactory(),
            session_token=session_token
        )
    
    return _account_status_service_instance