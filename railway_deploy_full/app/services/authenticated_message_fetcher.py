"""Authenticated Message Fetcher Service with permission and usage tracking."""

from __future__ import annotations

import logging
from typing import Optional, Dict, Any, List, Sequence
from datetime import datetime

from app.services.message_fetcher import MessageFetchService, MessageRecord
from app.services.auth_protected_service import ProtectedServiceMixin
from app.auth.usage_monitor import require_feature_access, track_feature_usage
from app.data.repository import AccountRepository

logger = logging.getLogger(__name__)


class AuthenticatedMessageFetchService(ProtectedServiceMixin, MessageFetchService):
    """
    Message fetcher service with authentication and permission controls.
    
    Extends MessageFetchService with:
    - User authentication checks
    - Permission validation for message fetching
    - Usage time tracking
    - Message access quotas
    """
    
    def __init__(self, 
                 account_repo: Optional[AccountRepository] = None,
                 session_token: Optional[str] = None):
        """Initialize authenticated message fetch service."""
        # Initialize parent classes
        ProtectedServiceMixin.__init__(self)
        MessageFetchService.__init__(self, account_repo=account_repo)
        
        # Set session token if provided
        if session_token:
            self.set_session_token(session_token)
        
        logger.info("Authenticated message fetch service initialized")
    
    @require_feature_access("message_access", "read")
    @track_feature_usage("message_access")
    def fetch_messages_authenticated(self,
                                   account_ids: Sequence[int],
                                   limit: int = 20,
                                   keyword: Optional[str] = None) -> Dict[str, Any]:
        """
        Fetch messages with authentication protection.
        
        Requires 'message_access' feature access with 'read' permission.
        """
        session_token = self.require_session()
        logger.info(f"Fetching messages for {len(account_ids)} accounts with limit {limit}")
        
        # Additional validation for message access
        validation = self.access_validator.validate_access(session_token, "message_access", "read")
        
        # Check remaining usage time
        remaining_minutes = validation.get("remaining_minutes", 0)
        if remaining_minutes < 5:  # Minimum 5 minutes required for message fetching
            raise PermissionError(
                f"Insufficient time remaining for message access. "
                f"Required: 5 minutes, Available: {remaining_minutes} minutes"
            )
        
        # Check daily message fetch limits
        daily_fetch_limit = validation.get("daily_fetch_limit", 1000)
        used_fetches_today = validation.get("used_fetches_today", 0)
        requested_messages = len(account_ids) * limit
        
        if used_fetches_today + requested_messages > daily_fetch_limit:
            raise PermissionError(
                f"Daily message fetch limit exceeded. "
                f"Available: {daily_fetch_limit - used_fetches_today}, "
                f"Requested: {requested_messages}"
            )
        
        # Check account access permissions
        max_accounts = validation.get("max_accounts_access", 10)
        if len(account_ids) > max_accounts:
            raise PermissionError(
                f"Account access limit exceeded. "
                f"Limit: {max_accounts}, Requested: {len(account_ids)}"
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
                return {"success": False, "error": "No valid accounts provided", "messages": []}
            
            # Fetch messages using parent class method
            messages = self.fetch_messages(
                account_ids=valid_account_ids,
                limit=limit,
                keyword=keyword
            )
            
            # Convert MessageRecord objects to dictionaries for JSON serialization
            message_dicts = []
            for msg in messages:
                message_dicts.append({
                    "account_id": msg.account_id,
                    "account_name": msg.account_name,
                    "dialog_name": msg.dialog_name,
                    "sender_name": msg.sender_name,
                    "message_id": msg.message_id,
                    "text": msg.text,
                    "date": msg.date.isoformat() if hasattr(msg.date, 'isoformat') else str(msg.date)
                })
            
            logger.info(f"Successfully fetched {len(message_dicts)} messages from {len(valid_account_ids)} accounts")
            return {
                "success": True,
                "messages": message_dicts,
                "total_count": len(message_dicts),
                "accounts_used": len(valid_account_ids),
                "keyword_filter": keyword,
                "timestamp": datetime.now().isoformat()
            }
            
        except Exception as e:
            logger.error(f"Failed to fetch messages: {e}")
            return {"success": False, "error": str(e), "messages": []}
    
    @require_feature_access("message_access", "read")
    def get_account_dialogs(self, account_id: int) -> Dict[str, Any]:
        """Get dialog list for a specific account with permission check."""
        session_token = self.require_session()
        
        try:
            # Validate account exists and is accessible
            account = self.account_repo.get(account_id)
            if not account:
                return {"success": False, "error": "Account not found", "dialogs": []}
            
            if not getattr(account, 'enabled', True):
                return {"success": False, "error": "Account disabled", "dialogs": []}
            
            # Fetch a small sample of messages to get dialog info
            messages = self.fetch_messages(account_ids=[account_id], limit=10)
            
            # Extract unique dialogs
            dialogs = {}
            for msg in messages:
                dialog_key = f"{msg.account_id}:{msg.dialog_name}"
                if dialog_key not in dialogs:
                    dialogs[dialog_key] = {
                        "dialog_name": msg.dialog_name,
                        "account_id": msg.account_id,
                        "account_name": msg.account_name,
                        "last_message_date": msg.date.isoformat() if hasattr(msg.date, 'isoformat') else str(msg.date),
                        "message_count": 0
                    }
                dialogs[dialog_key]["message_count"] += 1
            
            dialog_list = list(dialogs.values())
            logger.info(f"Found {len(dialog_list)} dialogs for account {account_id}")
            
            return {
                "success": True,
                "dialogs": dialog_list,
                "account_id": account_id,
                "timestamp": datetime.now().isoformat()
            }
            
        except Exception as e:
            logger.error(f"Failed to get dialogs for account {account_id}: {e}")
            return {"success": False, "error": str(e), "dialogs": []}
    
    @require_feature_access("message_access", "read")
    def search_messages(self,
                       account_ids: Sequence[int],
                       keyword: str,
                       limit: int = 50) -> Dict[str, Any]:
        """Search messages across accounts with keyword filter."""
        session_token = self.require_session()
        
        if not keyword or not keyword.strip():
            return {"success": False, "error": "Keyword is required", "messages": []}
        
        try:
            # Use the authenticated fetch method with keyword filter
            result = self.fetch_messages_authenticated(
                account_ids=account_ids,
                limit=limit,
                keyword=keyword.strip()
            )
            
            if result.get("success"):
                # Filter messages that actually contain the keyword (case insensitive)
                keyword_lower = keyword.lower()
                filtered_messages = [
                    msg for msg in result["messages"]
                    if keyword_lower in msg.get("text", "").lower()
                ]
                
                result["messages"] = filtered_messages
                result["total_count"] = len(filtered_messages)
                result["search_keyword"] = keyword
                
                logger.info(f"Found {len(filtered_messages)} messages containing '{keyword}'")
            
            return result
            
        except Exception as e:
            logger.error(f"Failed to search messages with keyword '{keyword}': {e}")
            return {"success": False, "error": str(e), "messages": []}
    
    def get_message_stats(self, account_ids: Optional[Sequence[int]] = None) -> Dict[str, Any]:
        """Get message statistics for accounts with permission check."""
        session_token = self.require_session()
        
        try:
            if account_ids is None:
                # Get all accessible accounts
                all_accounts = self.account_repo.list_all()
                account_ids = [acc.id for acc in all_accounts if getattr(acc, 'enabled', True)]
            
            # Validate access to requested accounts
            validation = self.access_validator.validate_access(session_token, "message_access", "read")
            max_accounts = validation.get("max_accounts_access", 10)
            
            if len(account_ids) > max_accounts:
                account_ids = list(account_ids)[:max_accounts]
                logger.warning(f"Limited account access to {max_accounts} accounts")
            
            # Get sample messages to calculate stats
            sample_messages = self.fetch_messages(account_ids=account_ids, limit=100)
            
            # Calculate statistics
            total_messages = len(sample_messages)
            unique_dialogs = len(set(msg.dialog_name for msg in sample_messages))
            unique_senders = len(set(msg.sender_name for msg in sample_messages))
            
            # Get date range
            if sample_messages:
                dates = [msg.date for msg in sample_messages if hasattr(msg.date, 'isoformat')]
                oldest_date = min(dates).isoformat() if dates else None
                newest_date = max(dates).isoformat() if dates else None
            else:
                oldest_date = newest_date = None
            
            return {
                "total_messages_sampled": total_messages,
                "unique_dialogs": unique_dialogs,
                "unique_senders": unique_senders,
                "accounts_accessed": len(account_ids),
                "date_range": {
                    "oldest": oldest_date,
                    "newest": newest_date
                },
                "timestamp": datetime.now().isoformat()
            }
            
        except Exception as e:
            logger.error(f"Failed to get message stats: {e}")
            return {"error": str(e)}
    
    def get_user_message_permissions(self) -> Dict[str, Any]:
        """Get current user's message access permissions and limits."""
        session_token = self.require_session()
        
        # Get detailed permissions for message features
        message_features = {
            "message_access": "read",
            "dialog_access": "read"
        }
        
        permissions = self.access_validator.validate_batch_access(session_token, message_features)
        
        # Add message-specific limits
        permissions["limits"] = {
            "max_accounts_access": permissions.get("message_access", {}).get("max_accounts_access", 10),
            "daily_fetch_limit": permissions.get("message_access", {}).get("daily_fetch_limit", 1000),
            "used_fetches_today": permissions.get("message_access", {}).get("used_fetches_today", 0),
            "remaining_minutes": permissions.get("message_access", {}).get("remaining_minutes", 0)
        }
        
        return permissions


class MessageFetchServiceFactory:
    """Factory for creating authenticated or regular message fetch service."""
    
    @staticmethod
    def create_service(session_token: Optional[str] = None,
                      account_repo: Optional[AccountRepository] = None) -> MessageFetchService:
        """
        Create appropriate message fetch service based on authentication requirement.
        """
        if session_token:
            # Create authenticated service
            return AuthenticatedMessageFetchService(
                account_repo=account_repo,
                session_token=session_token
            )
        else:
            # Create regular service for backward compatibility
            return MessageFetchService(account_repo=account_repo)


# Global instance management
_message_service_instance: Optional[AuthenticatedMessageFetchService] = None

def get_authenticated_message_service(session_token: str) -> AuthenticatedMessageFetchService:
    """Get global authenticated message fetch service instance."""
    global _message_service_instance
    
    if _message_service_instance is None or _message_service_instance._session_token != session_token:
        _message_service_instance = AuthenticatedMessageFetchService(
            account_repo=AccountRepository(),
            session_token=session_token
        )
    
    return _message_service_instance