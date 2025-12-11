"""Usage monitoring and tracking middleware."""

from __future__ import annotations

import logging
import time
from datetime import datetime, timedelta
from typing import Dict, Any, Optional, Callable
from functools import wraps
from contextlib import contextmanager

from app.auth.user_session_manager import UserSessionManager
from app.auth.permission_manager import get_permission_manager

logger = logging.getLogger(__name__)


class UsageMonitor:
    """Monitors and tracks feature usage with automatic time recording."""
    
    def __init__(self, session_manager: UserSessionManager):
        self.session_manager = session_manager
        self.permission_manager = get_permission_manager()
        self._active_sessions: Dict[str, Dict[str, Any]] = {}
    
    def start_feature_session(self, session_token: str, feature_name: str) -> str:
        """
        Start a feature usage session.
        
        Returns:
            Usage session ID for tracking
        """
        usage_session_id = f"{session_token}_{feature_name}_{int(time.time())}"
        
        self._active_sessions[usage_session_id] = {
            "session_token": session_token,
            "feature_name": feature_name,
            "start_time": datetime.now(),
            "last_activity": datetime.now()
        }
        
        logger.debug(f"Started usage session: {usage_session_id} for {feature_name}")
        return usage_session_id
    
    def update_activity(self, usage_session_id: str) -> None:
        """Update last activity time for a usage session."""
        if usage_session_id in self._active_sessions:
            self._active_sessions[usage_session_id]["last_activity"] = datetime.now()
    
    def end_feature_session(self, usage_session_id: str) -> int:
        """
        End a feature usage session and record usage.
        
        Returns:
            Total minutes used in this session
        """
        if usage_session_id not in self._active_sessions:
            logger.warning(f"Usage session not found: {usage_session_id}")
            return 0
        
        session_data = self._active_sessions.pop(usage_session_id)
        
        # Calculate usage time
        start_time = session_data["start_time"]
        end_time = datetime.now()
        duration = end_time - start_time
        usage_minutes = max(1, int(duration.total_seconds() / 60))  # Minimum 1 minute
        
        # Record usage
        success = self.session_manager.record_usage(
            session_data["session_token"],
            session_data["feature_name"],
            usage_minutes
        )
        
        if success:
            logger.info(f"Recorded {usage_minutes} minutes usage for {session_data['feature_name']}")
        else:
            logger.error(f"Failed to record usage for session: {usage_session_id}")
        
        return usage_minutes
    
    @contextmanager
    def track_usage(self, session_token: str, feature_name: str):
        """
        Context manager to automatically track feature usage.
        
        Usage:
            with usage_monitor.track_usage(session_token, "marketing"):
                # Perform feature operations
                pass
        """
        usage_session_id = self.start_feature_session(session_token, feature_name)
        
        try:
            yield usage_session_id
        finally:
            self.end_feature_session(usage_session_id)
    
    def require_permission_and_track(self, feature_name: str, operation: str = "use"):
        """
        Decorator that combines permission checking with usage tracking.
        
        Usage:
            @usage_monitor.require_permission_and_track("marketing", "write")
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
                permission = self.permission_manager.check_permission(
                    session_token, feature_name, operation
                )
                if not permission["allowed"]:
                    raise PermissionError(permission["reason"])
                
                # Track usage during execution
                with self.track_usage(session_token, feature_name) as usage_session_id:
                    # Update activity periodically for long-running operations
                    kwargs["usage_session_id"] = usage_session_id
                    return func(*args, **kwargs)
            
            return wrapper
        return decorator
    
    def get_active_sessions(self, session_token: Optional[str] = None) -> Dict[str, Dict[str, Any]]:
        """Get currently active usage sessions."""
        if session_token:
            return {
                usage_id: data for usage_id, data in self._active_sessions.items()
                if data["session_token"] == session_token
            }
        return self._active_sessions.copy()
    
    def cleanup_inactive_sessions(self, timeout_minutes: int = 30) -> int:
        """Clean up inactive sessions that haven't had activity."""
        cutoff_time = datetime.now() - timedelta(minutes=timeout_minutes)
        inactive_sessions = []
        
        for usage_session_id, session_data in self._active_sessions.items():
            if session_data["last_activity"] < cutoff_time:
                inactive_sessions.append(usage_session_id)
        
        # End inactive sessions
        for usage_session_id in inactive_sessions:
            logger.info(f"Cleaning up inactive session: {usage_session_id}")
            self.end_feature_session(usage_session_id)
        
        return len(inactive_sessions)


class FeatureAccessValidator:
    """Validates feature access with detailed permission checking."""
    
    def __init__(self, session_manager: UserSessionManager):
        self.session_manager = session_manager
        self.permission_manager = get_permission_manager()
    
    def validate_access(self, session_token: str, feature_name: str, 
                       operation: str = "use") -> Dict[str, Any]:
        """
        Comprehensive feature access validation.
        
        Returns:
            Dictionary with validation result and detailed information
        """
        # Basic session validation
        user = self.session_manager.get_user_by_session(session_token)
        if not user:
            return {
                "valid": False,
                "reason": "Invalid or expired session",
                "error_code": "SESSION_INVALID"
            }
        
        # License expiration check
        if user.license_expires_at and datetime.now() > user.license_expires_at:
            return {
                "valid": False,
                "reason": "License expired",
                "error_code": "LICENSE_EXPIRED",
                "expires_at": user.license_expires_at.isoformat()
            }
        
        # Permission check
        permission = self.permission_manager.check_permission(
            session_token, feature_name, operation
        )
        
        if not permission["allowed"]:
            return {
                "valid": False,
                "reason": permission["reason"],
                "error_code": "PERMISSION_DENIED",
                "permission_level": permission.get("permission_level"),
                "daily_limit": permission.get("daily_limit"),
                "used_minutes": permission.get("used_minutes")
            }
        
        # Usage limit check
        usage_check = self.session_manager.check_usage_limit(user.id)
        if not usage_check["allowed"]:
            return {
                "valid": False,
                "reason": usage_check["reason"],
                "error_code": "USAGE_LIMIT_EXCEEDED",
                "used_minutes": usage_check.get("used_minutes"),
                "limit_minutes": usage_check.get("limit_minutes")
            }
        
        # All checks passed
        return {
            "valid": True,
            "user_id": user.id,
            "username": user.username,
            "role": user.role.value,
            "permission_level": permission["permission_level"],
            "remaining_minutes": usage_check.get("remaining_daily_minutes"),
            "daily_limit": permission.get("daily_limit"),
            "max_concurrent": permission.get("max_concurrent")
        }
    
    def validate_batch_access(self, session_token: str, 
                            features: Dict[str, str]) -> Dict[str, Dict[str, Any]]:
        """
        Validate access to multiple features at once.
        
        Args:
            session_token: User session token
            features: Dict of {feature_name: operation}
            
        Returns:
            Dict of {feature_name: validation_result}
        """
        results = {}
        
        for feature_name, operation in features.items():
            results[feature_name] = self.validate_access(
                session_token, feature_name, operation
            )
        
        return results


# Global instances
_usage_monitor: Optional[UsageMonitor] = None
_access_validator: Optional[FeatureAccessValidator] = None


def get_usage_monitor() -> UsageMonitor:
    """Get global usage monitor instance."""
    global _usage_monitor
    if _usage_monitor is None:
        session_manager = UserSessionManager()
        _usage_monitor = UsageMonitor(session_manager)
    return _usage_monitor


def get_access_validator() -> FeatureAccessValidator:
    """Get global access validator instance."""
    global _access_validator
    if _access_validator is None:
        session_manager = UserSessionManager()
        _access_validator = FeatureAccessValidator(session_manager)
    return _access_validator


# Convenience decorators
def require_feature_access(feature_name: str, operation: str = "use"):
    """Decorator to require feature access validation."""
    validator = get_access_validator()
    
    def decorator(func):
        @wraps(func)
        def wrapper(*args, **kwargs):
            # Extract session_token
            session_token = None
            if args and len(args) > 1:
                session_token = args[1]
            elif "session_token" in kwargs:
                session_token = kwargs["session_token"]
            
            if not session_token:
                raise PermissionError("Session token required")
            
            # Validate access
            validation = validator.validate_access(session_token, feature_name, operation)
            if not validation["valid"]:
                raise PermissionError(f"{validation['reason']} (Code: {validation.get('error_code', 'UNKNOWN')})")
            
            return func(*args, **kwargs)
        return wrapper
    return decorator


def track_feature_usage(feature_name: str):
    """Decorator to automatically track feature usage."""
    monitor = get_usage_monitor()
    
    def decorator(func):
        @wraps(func)
        def wrapper(*args, **kwargs):
            # Extract session_token
            session_token = None
            if args and len(args) > 1:
                session_token = args[1]
            elif "session_token" in kwargs:
                session_token = kwargs["session_token"]
            
            if not session_token:
                return func(*args, **kwargs)  # No tracking without session
            
            # Track usage during execution
            with monitor.track_usage(session_token, feature_name):
                return func(*args, **kwargs)
        return wrapper
    return decorator