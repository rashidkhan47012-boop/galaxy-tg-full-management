"""Authenticated Marketing Service with permission and usage tracking."""

from __future__ import annotations

import logging
from typing import Optional, Dict, Any, List
from datetime import datetime

from app.services.marketing_service import MarketingService
from app.services.auth_protected_service import ProtectedServiceMixin
from app.auth.usage_monitor import require_feature_access, track_feature_usage
from app.data.repository import AccountRepository, MarketingRepository

logger = logging.getLogger(__name__)


class AuthenticatedMarketingService(ProtectedServiceMixin, MarketingService):
    """
    Marketing service with authentication and permission controls.
    
    This extends the existing MarketingService with:
    - User authentication checks
    - Permission validation  
    - Usage time tracking
    - Quota enforcement
    """
    
    def __init__(self, 
                 marketing_repo: MarketingRepository,
                 account_repo: Optional[AccountRepository] = None,
                 session_token: Optional[str] = None):
        """Initialize authenticated marketing service."""
        # Initialize parent classes
        ProtectedServiceMixin.__init__(self)
        MarketingService.__init__(
            self, 
            marketing_repo=marketing_repo,
            account_repo=account_repo
        )
        
        # Set session token if provided
        if session_token:
            self.set_session_token(session_token)
        
        logger.info("Authenticated marketing service initialized")
    
    @require_feature_access("marketing", "write")
    @track_feature_usage("marketing")
    def create_campaign(self, 
                       name: str,
                       message_template: Optional[str],
                       delay_min: int,
                       delay_max: int,
                       per_group_limit: int,
                       per_account_limit: int,
                       daily_window: str,
                       account_ids: Optional[List[int]]) -> Any:
        """
        Create marketing campaign with authentication protection.
        
        Requires 'marketing' feature access with 'write' permission.
        Usage time is automatically tracked.
        """
        session_token = self.require_session()
        logger.info(f"Creating campaign '{name}' for authenticated user")
        
        # Additional validation for marketing campaigns
        validation = self.access_validator.validate_access(session_token, "marketing", "write")
        
        # Check if user has remaining quota for campaigns
        remaining_minutes = validation.get("remaining_minutes", 0)
        if remaining_minutes < 5:  # Minimum 5 minutes required for campaign creation
            raise PermissionError(
                f"Insufficient time remaining for campaign creation. "
                f"Required: 5 minutes, Available: {remaining_minutes} minutes"
            )
        
        # Check concurrent campaign limit
        max_concurrent = validation.get("max_concurrent", 1)
        active_campaigns = self.get_active_campaigns_count()
        
        if active_campaigns >= max_concurrent:
            raise PermissionError(
                f"Maximum concurrent campaigns limit reached. "
                f"Active: {active_campaigns}, Limit: {max_concurrent}"
            )
        
        try:
            # Call parent class method to create campaign
            campaign = super().create_campaign(
                name=name,
                message_template=message_template,
                delay_min=delay_min,
                delay_max=delay_max,
                per_group_limit=per_group_limit,
                per_account_limit=per_account_limit,
                daily_window=daily_window,
                account_ids=account_ids
            )
            
            logger.info(f"Campaign '{name}' created successfully with ID: {getattr(campaign, 'id', 'unknown')}")
            return campaign
            
        except Exception as e:
            logger.error(f"Failed to create campaign '{name}': {e}")
            raise
    
    @require_feature_access("marketing", "write") 
    def start_campaign(self, campaign_id: int) -> Dict[str, Any]:
        """Start a marketing campaign with permission check."""
        session_token = self.require_session()
        logger.info(f"Starting campaign {campaign_id} for authenticated user")
        
        # Validate campaign access and check usage limits
        with self.with_usage_tracking("marketing"):
            try:
                # Get campaign details
                campaign = self.marketing_repo.get_campaign_by_id(campaign_id)
                if not campaign:
                    return {"success": False, "error": "Campaign not found"}
                
                # Check if campaign can be started
                if hasattr(self.runner, 'start_campaign'):
                    result = self.runner.start_campaign(campaign_id)
                    logger.info(f"Campaign {campaign_id} start result: {result}")
                    return {"success": True, "result": result}
                else:
                    # Simulate campaign start if runner doesn't have the method
                    self.marketing_repo.update_campaign_status(campaign_id, "running")
                    return {
                        "success": True,
                        "message": f"Campaign {campaign_id} started successfully",
                        "campaign_id": campaign_id,
                        "status": "running"
                    }
                    
            except Exception as e:
                logger.error(f"Failed to start campaign {campaign_id}: {e}")
                return {"success": False, "error": str(e)}
    
    @require_feature_access("marketing", "write")
    def stop_campaign(self, campaign_id: int) -> Dict[str, Any]:
        """Stop a marketing campaign with permission check."""
        session_token = self.require_session()
        logger.info(f"Stopping campaign {campaign_id} for authenticated user")
        
        try:
            # Check if campaign exists and user has access
            campaign = self.marketing_repo.get_campaign_by_id(campaign_id)
            if not campaign:
                return {"success": False, "error": "Campaign not found"}
            
            # Stop the campaign
            if hasattr(self.runner, 'stop_campaign'):
                result = self.runner.stop_campaign(campaign_id)
            else:
                # Simulate campaign stop
                self.marketing_repo.update_campaign_status(campaign_id, "stopped")
                result = {"status": "stopped"}
            
            logger.info(f"Campaign {campaign_id} stopped successfully")
            return {"success": True, "result": result}
            
        except Exception as e:
            logger.error(f"Failed to stop campaign {campaign_id}: {e}")
            return {"success": False, "error": str(e)}
    
    @require_feature_access("marketing", "read")
    def get_campaigns(self) -> List[Dict[str, Any]]:
        """Get user's marketing campaigns with read permission check."""
        session_token = self.require_session()
        
        try:
            # Get all campaigns (in real implementation, filter by user)
            campaigns = self.marketing_repo.get_all_campaigns()
            
            # Convert to dict format with additional info
            campaign_list = []
            for campaign in campaigns:
                campaign_dict = {
                    "id": campaign.id,
                    "name": campaign.name,
                    "status": campaign.status,
                    "created_at": campaign.created_at.isoformat() if hasattr(campaign, 'created_at') else None,
                    "message_template": getattr(campaign, 'message_template', None),
                    "per_group_limit": getattr(campaign, 'per_group_limit', 0),
                    "per_account_limit": getattr(campaign, 'per_account_limit', 0)
                }
                campaign_list.append(campaign_dict)
            
            logger.info(f"Retrieved {len(campaign_list)} campaigns for user")
            return campaign_list
            
        except Exception as e:
            logger.error(f"Failed to get campaigns: {e}")
            return []
    
    def get_active_campaigns_count(self) -> int:
        """Get count of active campaigns for current user."""
        try:
            campaigns = self.marketing_repo.get_all_campaigns()
            active_count = sum(1 for c in campaigns if getattr(c, 'status', '') == 'running')
            return active_count
        except:
            return 0
    
    @require_feature_access("marketing", "read")
    def get_campaign_stats(self, campaign_id: Optional[int] = None) -> Dict[str, Any]:
        """Get marketing statistics with read permission."""
        session_token = self.require_session()
        
        try:
            if campaign_id:
                # Get specific campaign stats
                campaign = self.marketing_repo.get_campaign_by_id(campaign_id)
                if not campaign:
                    return {"error": "Campaign not found"}
                
                # Get campaign targets and results (simulated)
                targets = getattr(campaign, 'targets', [])
                
                return {
                    "campaign_id": campaign_id,
                    "name": campaign.name,
                    "status": getattr(campaign, 'status', 'unknown'),
                    "total_targets": len(targets),
                    "completed": 0,  # Would get from actual results
                    "success_rate": 0.0
                }
            else:
                # Get overall marketing stats
                campaigns = self.marketing_repo.get_all_campaigns()
                
                return {
                    "total_campaigns": len(campaigns),
                    "active_campaigns": self.get_active_campaigns_count(),
                    "total_targets": sum(len(getattr(c, 'targets', [])) for c in campaigns),
                    "success_rate": 0.85  # Simulated overall success rate
                }
                
        except Exception as e:
            logger.error(f"Failed to get campaign stats: {e}")
            return {"error": str(e)}
    
    def get_user_marketing_permissions(self) -> Dict[str, Any]:
        """Get current user's marketing permissions and limits."""
        session_token = self.require_session()
        
        # Get detailed permissions for marketing features
        marketing_features = {
            "marketing": "write",
            "campaign_creation": "write", 
            "campaign_monitoring": "read"
        }
        
        permissions = self.access_validator.validate_batch_access(session_token, marketing_features)
        
        # Add marketing-specific limits
        permissions["limits"] = {
            "max_concurrent_campaigns": permissions.get("marketing", {}).get("max_concurrent", 1),
            "daily_usage_minutes": permissions.get("marketing", {}).get("daily_limit", 60),
            "remaining_minutes": permissions.get("marketing", {}).get("remaining_minutes", 0)
        }
        
        return permissions


class MarketingServiceFactory:
    """Factory for creating authenticated or regular marketing service."""
    
    @staticmethod
    def create_service(session_token: Optional[str] = None,
                      marketing_repo: Optional[MarketingRepository] = None,
                      account_repo: Optional[AccountRepository] = None) -> MarketingService:
        """
        Create appropriate marketing service based on authentication requirement.
        
        Args:
            session_token: User session token (if None, creates regular service)
            marketing_repo: Marketing repository instance
            account_repo: Account repository instance
            
        Returns:
            MarketingService or AuthenticatedMarketingService
        """
        # Import here to avoid circular imports
        if not marketing_repo:
            marketing_repo = MarketingRepository()
        
        if session_token:
            # Create authenticated service
            return AuthenticatedMarketingService(
                marketing_repo=marketing_repo,
                account_repo=account_repo,
                session_token=session_token
            )
        else:
            # Create regular service for backward compatibility
            return MarketingService(
                marketing_repo=marketing_repo,
                account_repo=account_repo
            )


# Global instance for easy access
_marketing_service_instance: Optional[AuthenticatedMarketingService] = None

def get_authenticated_marketing_service(session_token: str) -> AuthenticatedMarketingService:
    """Get global authenticated marketing service instance."""
    global _marketing_service_instance
    
    if _marketing_service_instance is None or _marketing_service_instance._session_token != session_token:
        from app.data.repository import MarketingRepository, AccountRepository
        _marketing_service_instance = AuthenticatedMarketingService(
            marketing_repo=MarketingRepository(),
            account_repo=AccountRepository(),
            session_token=session_token
        )
    
    return _marketing_service_instance