"""Example of protected service with authentication and usage tracking."""

from __future__ import annotations

import logging
from typing import Optional, Dict, Any, List

from app.auth.usage_monitor import (
    get_usage_monitor, 
    get_access_validator,
    require_feature_access,
    track_feature_usage
)
from app.auth.permission_manager import get_permission_manager

logger = logging.getLogger(__name__)


class AuthProtectedMarketingService:
    """
    Example of how to protect existing services with authentication.
    
    This demonstrates how to integrate permission checking and usage tracking
    into the existing marketing service.
    """
    
    def __init__(self):
        self.usage_monitor = get_usage_monitor()
        self.access_validator = get_access_validator()
        self.permission_manager = get_permission_manager()
        
        # Register features for permission management
        self._register_features()
    
    def _register_features(self):
        """Register marketing features with permission manager."""
        features = [
            ("marketing_campaign", "群营销活动", "创建和管理群营销活动", "marketing"),
            ("message_sending", "消息发送", "发送营销消息到群组", "marketing"),
            ("target_analysis", "目标分析", "分析营销目标群组", "marketing"),
            ("campaign_monitoring", "活动监控", "监控营销活动状态", "marketing"),
        ]
        
        for feature_id, name, desc, category in features:
            self.permission_manager.register_feature(feature_id, name, desc, category)
    
    @require_feature_access("marketing_campaign", "write")
    @track_feature_usage("marketing_campaign")
    def create_marketing_campaign(self, session_token: str, campaign_data: Dict[str, Any]) -> Dict[str, Any]:
        """
        Create a new marketing campaign with permission and usage tracking.
        
        Args:
            session_token: User session token
            campaign_data: Campaign configuration data
            
        Returns:
            Campaign creation result
        """
        logger.info(f"Creating marketing campaign for session: {session_token[:8]}...")
        
        # Validate specific requirements for this operation
        validation = self.access_validator.validate_access(session_token, "marketing_campaign", "write")
        if not validation["valid"]:
            raise PermissionError(f"Campaign creation denied: {validation['reason']}")
        
        # Check if user can create concurrent campaigns
        max_concurrent = validation.get("max_concurrent", 1)
        # In real implementation, check active campaigns count here
        
        try:
            # Simulate campaign creation
            campaign = {
                "id": f"campaign_{int(__import__('time').time())}",
                "name": campaign_data.get("name", "New Campaign"),
                "status": "created",
                "user_id": validation["user_id"],
                "created_at": __import__('datetime').datetime.now().isoformat()
            }
            
            logger.info(f"Marketing campaign created: {campaign['id']}")
            return {
                "success": True,
                "campaign": campaign,
                "message": "Campaign created successfully"
            }
            
        except Exception as e:
            logger.error(f"Failed to create campaign: {e}")
            return {
                "success": False,
                "error": str(e),
                "message": "Failed to create campaign"
            }
    
    @require_feature_access("message_sending", "write")
    def send_marketing_message(self, session_token: str, message_data: Dict[str, Any]) -> Dict[str, Any]:
        """
        Send marketing message with automatic usage tracking.
        
        This method uses manual usage tracking for more control.
        """
        # Start usage session
        usage_session_id = self.usage_monitor.start_feature_session(session_token, "message_sending")
        
        try:
            # Validate access with detailed requirements
            validation = self.access_validator.validate_access(session_token, "message_sending", "write")
            if not validation["valid"]:
                return {"success": False, "error": validation["reason"]}
            
            # Check remaining usage time
            remaining_minutes = validation.get("remaining_minutes", 0)
            if remaining_minutes < 10:  # Require at least 10 minutes for message sending
                return {
                    "success": False,
                    "error": "Insufficient remaining time for message sending",
                    "required_minutes": 10,
                    "remaining_minutes": remaining_minutes
                }
            
            # Simulate message sending process
            import time
            groups_to_send = message_data.get("target_groups", [])
            results = []
            
            for i, group in enumerate(groups_to_send):
                # Update activity to show we're still working
                self.usage_monitor.update_activity(usage_session_id)
                
                # Simulate sending delay
                time.sleep(0.1)  # In real implementation, this would be actual sending
                
                results.append({
                    "group": group,
                    "status": "sent",
                    "timestamp": __import__('datetime').datetime.now().isoformat()
                })
                
                # Check if we should stop due to usage limits (every 10 messages)
                if i % 10 == 0 and i > 0:
                    # Check current usage
                    current_validation = self.access_validator.validate_access(session_token, "message_sending", "write")
                    if not current_validation["valid"]:
                        logger.warning("Stopping message sending due to usage limit")
                        break
            
            logger.info(f"Sent messages to {len(results)} groups")
            return {
                "success": True,
                "results": results,
                "message": f"Messages sent to {len(results)} groups"
            }
            
        except Exception as e:
            logger.error(f"Message sending failed: {e}")
            return {
                "success": False,
                "error": str(e)
            }
        finally:
            # End usage session and record time
            usage_minutes = self.usage_monitor.end_feature_session(usage_session_id)
            logger.info(f"Message sending used {usage_minutes} minutes")
    
    def get_user_marketing_permissions(self, session_token: str) -> Dict[str, Any]:
        """Get marketing-specific permissions for user."""
        features_to_check = {
            "marketing_campaign": "write",
            "message_sending": "write",
            "target_analysis": "read",
            "campaign_monitoring": "read"
        }
        
        return self.access_validator.validate_batch_access(session_token, features_to_check)
    
    def get_marketing_usage_stats(self, session_token: str) -> Dict[str, Any]:
        """Get usage statistics for marketing features."""
        # Get user from session
        from app.auth.user_session_manager import UserSessionManager
        session_manager = UserSessionManager()
        user = session_manager.get_user_by_session(session_token)
        
        if not user:
            return {"error": "Invalid session"}
        
        # Get feature usage statistics
        marketing_features = ["marketing_campaign", "message_sending", "target_analysis", "campaign_monitoring"]
        stats = {}
        
        for feature in marketing_features:
            feature_stats = self.permission_manager.get_feature_usage_stats(feature, days=30)
            stats[feature] = feature_stats
        
        # Get user's overall usage
        user_stats = session_manager.get_usage_statistics(user.id, days=30)
        
        return {
            "user_stats": user_stats,
            "feature_stats": stats,
            "active_sessions": self.usage_monitor.get_active_sessions(session_token)
        }


class ProtectedServiceMixin:
    """
    Mixin class to add authentication protection to existing services.
    
    This can be inherited by existing service classes to add protection.
    """
    
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.usage_monitor = get_usage_monitor()
        self.access_validator = get_access_validator()
        self._session_token: Optional[str] = None
    
    def set_session_token(self, session_token: str) -> None:
        """Set session token for this service instance."""
        self._session_token = session_token
    
    def require_session(self) -> str:
        """Ensure session token is set and valid."""
        if not self._session_token:
            raise PermissionError("Session token not set. Call set_session_token() first.")
        
        # Validate session is still active
        from app.auth.user_session_manager import UserSessionManager
        session_manager = UserSessionManager()
        user = session_manager.get_user_by_session(self._session_token)
        
        if not user:
            raise PermissionError("Session expired or invalid")
        
        return self._session_token
    
    def check_feature_access(self, feature_name: str, operation: str = "use") -> None:
        """Check access to a feature and raise exception if denied."""
        session_token = self.require_session()
        validation = self.access_validator.validate_access(session_token, feature_name, operation)
        
        if not validation["valid"]:
            raise PermissionError(f"Access denied to {feature_name}: {validation['reason']}")
    
    def with_usage_tracking(self, feature_name: str):
        """Context manager for usage tracking."""
        session_token = self.require_session()
        return self.usage_monitor.track_usage(session_token, feature_name)


# Example of how to protect an existing service
class ProtectedMonitoringService(ProtectedServiceMixin):
    """
    Example showing how to add protection to the existing monitoring service.
    """
    
    def start_group_monitoring(self, group_links: List[str], account_ids: List[int]) -> Dict[str, Any]:
        """Start group monitoring with authentication protection."""
        # Check permission
        self.check_feature_access("group_monitoring", "write")
        
        # Track usage
        with self.with_usage_tracking("group_monitoring"):
            # Original monitoring logic would go here
            logger.info(f"Starting monitoring for {len(group_links)} groups with {len(account_ids)} accounts")
            
            return {
                "success": True,
                "groups": len(group_links),
                "accounts": len(account_ids),
                "message": "Monitoring started successfully"
            }
    
    def get_monitoring_stats(self) -> Dict[str, Any]:
        """Get monitoring statistics (read-only operation)."""
        # Check permission for read access
        self.check_feature_access("group_monitoring", "read")
        
        # This is a quick read operation, so we don't track usage time
        # unless it's a heavy computation
        
        return {
            "active_groups": 0,  # Would get from actual monitoring service
            "total_messages": 0,
            "active_accounts": 0
        }