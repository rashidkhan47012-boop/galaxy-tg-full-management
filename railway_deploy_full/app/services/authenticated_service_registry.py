"""Central registry for all authenticated services."""

from __future__ import annotations

import logging
from typing import Optional, Dict, Any

from app.services.usage_tracking_service import UsageTrackingService

from app.services.authenticated_marketing_service import (
    AuthenticatedMarketingService, 
    get_authenticated_marketing_service
)
from app.services.authenticated_monitoring_service import (
    AuthenticatedMonitoringService,
    get_authenticated_monitoring_service
)
from app.services.authenticated_group_inviter_service import (
    AuthenticatedGroupInviteService,
    get_authenticated_invite_service
)
from app.services.authenticated_message_fetcher import (
    AuthenticatedMessageFetchService,
    get_authenticated_message_service
)
from app.services.authenticated_account_status_service import (
    AuthenticatedAccountStatusService,
    get_authenticated_account_status_service
)

logger = logging.getLogger(__name__)


class AuthenticatedServiceRegistry:
    """
    Central registry providing unified access to all authenticated services.
    
    This class provides a single entry point for accessing all TG application
    services with proper authentication and permission controls.
    """
    
    def __init__(self, session_token: str):
        """Initialize service registry with user session."""
        self.session_token = session_token
        self._services: Dict[str, Any] = {}
        self._usage_tracking = UsageTrackingService()
        logger.info(f"Initialized authenticated service registry for session")
    
    @property
    def marketing_service(self) -> AuthenticatedMarketingService:
        """Get authenticated marketing service instance."""
        if 'marketing' not in self._services:
            self._services['marketing'] = get_authenticated_marketing_service(self.session_token)
        return self._services['marketing']
    
    @property
    def monitoring_service(self) -> AuthenticatedMonitoringService:
        """Get authenticated monitoring service instance."""
        if 'monitoring' not in self._services:
            self._services['monitoring'] = get_authenticated_monitoring_service(self.session_token)
        return self._services['monitoring']
    
    @property
    def invite_service(self) -> AuthenticatedGroupInviteService:
        """Get authenticated group invite service instance."""
        if 'invite' not in self._services:
            self._services['invite'] = get_authenticated_invite_service(self.session_token)
        return self._services['invite']
    
    @property
    def message_service(self) -> AuthenticatedMessageFetchService:
        """Get authenticated message fetch service instance."""
        if 'message' not in self._services:
            self._services['message'] = get_authenticated_message_service(self.session_token)
        return self._services['message']
    
    @property
    def account_status_service(self) -> AuthenticatedAccountStatusService:
        """Get authenticated account status service instance."""
        if 'account_status' not in self._services:
            self._services['account_status'] = get_authenticated_account_status_service(self.session_token)
        return self._services['account_status']
    
    @property
    def usage_tracking_service(self) -> UsageTrackingService:
        """Get usage tracking service instance."""
        return self._usage_tracking
    
    def get_service_status(self) -> Dict[str, Any]:
        """Get status of all available services."""
        services_info = {
            "marketing": {
                "available": True,
                "description": "Campaign creation and management",
                "features": ["create_campaign", "start_campaign", "stop_campaign", "get_campaigns"]
            },
            "monitoring": {
                "available": True,
                "description": "Group message monitoring",
                "features": ["start_monitoring", "stop_monitoring", "get_monitoring_status", "get_group_messages"]
            },
            "invite": {
                "available": True,
                "description": "Group member invitation",
                "features": ["create_invite_task", "get_invite_status", "configure_invite_settings"]
            },
            "message": {
                "available": True,
                "description": "Message fetching and search",
                "features": ["fetch_messages", "search_messages", "get_account_dialogs"]
            },
            "account_status": {
                "available": True,
                "description": "Account health and management",
                "features": ["check_accounts", "update_usernames", "refresh_account_info"]
            }
        }
        
        return {
            "session_token_valid": bool(self.session_token),
            "total_services": len(services_info),
            "services": services_info
        }
    
    def get_user_permissions(self) -> Dict[str, Any]:
        """Get comprehensive user permissions across all services."""
        permissions = {}
        
        try:
            permissions["marketing"] = self.marketing_service.get_user_marketing_permissions()
        except Exception as e:
            logger.error(f"Failed to get marketing permissions: {e}")
            permissions["marketing"] = {"error": str(e)}
        
        try:
            permissions["monitoring"] = self.monitoring_service.get_user_monitoring_permissions()
        except Exception as e:
            logger.error(f"Failed to get monitoring permissions: {e}")
            permissions["monitoring"] = {"error": str(e)}
        
        try:
            permissions["invite"] = self.invite_service.get_user_invite_permissions()
        except Exception as e:
            logger.error(f"Failed to get invite permissions: {e}")
            permissions["invite"] = {"error": str(e)}
        
        try:
            permissions["message"] = self.message_service.get_user_message_permissions()
        except Exception as e:
            logger.error(f"Failed to get message permissions: {e}")
            permissions["message"] = {"error": str(e)}
        
        try:
            permissions["account_status"] = self.account_status_service.get_user_account_permissions()
        except Exception as e:
            logger.error(f"Failed to get account permissions: {e}")
            permissions["account_status"] = {"error": str(e)}
        
        return permissions
    
    def health_check(self) -> Dict[str, Any]:
        """Perform health check on all services."""
        health_status = {
            "overall_status": "healthy",
            "timestamp": None,
            "services": {}
        }
        
        from datetime import datetime
        health_status["timestamp"] = datetime.now().isoformat()
        
        # Check each service
        services = ["marketing", "monitoring", "invite", "message", "account_status"]
        
        for service_name in services:
            try:
                # Try to get the service instance
                service = getattr(self, f"{service_name}_service")
                
                # Try to get permissions (this will validate session and access)
                if hasattr(service, f"get_user_{service_name}_permissions"):
                    permissions = getattr(service, f"get_user_{service_name}_permissions")()
                    
                    health_status["services"][service_name] = {
                        "status": "healthy",
                        "session_valid": True,
                        "has_permissions": bool(permissions.get("limits"))
                    }
                else:
                    health_status["services"][service_name] = {
                        "status": "healthy",
                        "session_valid": True,
                        "has_permissions": True
                    }
                    
            except Exception as e:
                health_status["services"][service_name] = {
                    "status": "unhealthy",
                    "error": str(e),
                    "session_valid": False
                }
                health_status["overall_status"] = "degraded"
        
        # Check if any critical services are down
        critical_services = ["marketing", "monitoring"]
        critical_down = any(
            health_status["services"].get(svc, {}).get("status") == "unhealthy" 
            for svc in critical_services
        )
        
        if critical_down:
            health_status["overall_status"] = "unhealthy"
        
        return health_status
    
    def refresh_session(self, new_session_token: str) -> bool:
        """Refresh session token for all services."""
        try:
            old_token = self.session_token
            self.session_token = new_session_token
            
            # Clear cached services to force recreation with new token
            self._services.clear()
            
            # Test the new session by getting permissions
            permissions = self.get_user_permissions()
            
            # Check if we got valid permissions (not all errors)
            valid_permissions = any(
                not isinstance(perm, dict) or "error" not in perm 
                for perm in permissions.values()
            )
            
            if not valid_permissions:
                # Restore old token if new one doesn't work
                self.session_token = old_token
                self._services.clear()
                return False
            
            logger.info("Session token refreshed successfully")
            return True
            
        except Exception as e:
            # Restore old token on any error
            self.session_token = old_token
            self._services.clear()
            logger.error(f"Failed to refresh session token: {e}")
            return False


# Global registry instance management
_service_registry_instance: Optional[AuthenticatedServiceRegistry] = None

def get_authenticated_service_registry(session_token: str) -> AuthenticatedServiceRegistry:
    """Get global authenticated service registry instance."""
    global _service_registry_instance
    
    if (_service_registry_instance is None or 
        _service_registry_instance.session_token != session_token):
        _service_registry_instance = AuthenticatedServiceRegistry(session_token)
    
    return _service_registry_instance

def clear_service_registry() -> None:
    """Clear global service registry (useful for logout/cleanup)."""
    global _service_registry_instance
    _service_registry_instance = None
    logger.info("Service registry cleared")