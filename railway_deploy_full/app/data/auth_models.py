"""Authentication and authorization data models."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Optional
from enum import Enum

from sqlmodel import SQLModel, Field, Column, DateTime
from pydantic import BaseModel


class UserRole(str, Enum):
    """User role enumeration."""
    ADMIN = "admin"
    VIP = "vip"
    BASIC = "basic"
    TRIAL = "trial"


class PermissionLevel(str, Enum):
    """Permission level enumeration."""
    FULL = "full"
    LIMITED = "limited"
    READ_ONLY = "read_only"
    DENIED = "denied"


class User(SQLModel, table=True):
    """User account model."""
    __tablename__ = "users"
    
    id: Optional[int] = Field(default=None, primary_key=True)
    username: str = Field(unique=True, index=True)
    email: Optional[str] = Field(default=None, unique=True, index=True)
    password_hash: str
    password_salt: Optional[str] = Field(default=None)
    role: UserRole = Field(default=UserRole.BASIC)
    is_active: bool = Field(default=True)
    created_at: datetime = Field(default_factory=datetime.now, sa_column=Column(DateTime))
    updated_at: datetime = Field(default_factory=datetime.now, sa_column=Column(DateTime))
    
    # License information
    license_key: Optional[str] = Field(default=None, unique=True)
    license_expires_at: Optional[datetime] = Field(default=None, sa_column=Column(DateTime))
    hardware_fingerprint: Optional[str] = Field(default=None)
    
    # Usage limits
    daily_usage_limit: int = Field(default=480)  # minutes (8 hours)
    total_usage_limit: Optional[int] = Field(default=None)  # total minutes
    max_concurrent_sessions: int = Field(default=1)


class UserSession(SQLModel, table=True):
    """User session tracking model."""
    __tablename__ = "user_sessions"
    
    id: Optional[int] = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key="users.id", index=True)
    session_token: str = Field(unique=True, index=True)
    hardware_fingerprint: str
    ip_address: Optional[str] = Field(default=None)
    user_agent: Optional[str] = Field(default=None)
    
    started_at: datetime = Field(default_factory=datetime.now, sa_column=Column(DateTime))
    last_activity: datetime = Field(default_factory=datetime.now, sa_column=Column(DateTime))
    ended_at: Optional[datetime] = Field(default=None, sa_column=Column(DateTime))
    
    # Session status
    is_active: bool = Field(default=True)
    auto_logout_at: Optional[datetime] = Field(default=None, sa_column=Column(DateTime))


class UsageRecord(SQLModel, table=True):
    """Daily usage tracking model."""
    __tablename__ = "usage_records"
    
    id: Optional[int] = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key="users.id", index=True)
    date: datetime = Field(sa_column=Column(DateTime, index=True))
    
    # Usage time tracking (in minutes)
    usage_minutes: int = Field(default=0)
    session_count: int = Field(default=0)
    
    # Feature usage tracking
    features_used: str = Field(default="[]")  # JSON array of feature names
    
    created_at: datetime = Field(default_factory=datetime.now, sa_column=Column(DateTime))
    updated_at: datetime = Field(default_factory=datetime.now, sa_column=Column(DateTime))


class PermissionRule(SQLModel, table=True):
    """Permission rules for different features."""
    __tablename__ = "permission_rules"
    
    id: Optional[int] = Field(default=None, primary_key=True)
    role: UserRole = Field()
    feature_name: str = Field(index=True)  # e.g., "group_monitoring", "marketing", etc.
    permission_level: PermissionLevel = Field(default=PermissionLevel.DENIED)
    
    # Usage limits for this feature
    daily_usage_limit: Optional[int] = Field(default=None)  # minutes per day
    monthly_usage_limit: Optional[int] = Field(default=None)  # minutes per month
    max_concurrent_operations: Optional[int] = Field(default=1)
    
    created_at: datetime = Field(default_factory=datetime.now, sa_column=Column(DateTime))


class LicenseToken(SQLModel, table=True):
    """License token for offline validation."""
    __tablename__ = "license_tokens"
    
    id: Optional[int] = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key="users.id", index=True)
    token: str = Field(unique=True)
    
    # Token validity
    issued_at: datetime = Field(default_factory=datetime.now, sa_column=Column(DateTime))
    expires_at: datetime = Field(sa_column=Column(DateTime))
    last_validated: Optional[datetime] = Field(default=None, sa_column=Column(DateTime))
    
    # Token status
    is_valid: bool = Field(default=True)
    validation_failures: int = Field(default=0)
    max_validation_failures: int = Field(default=3)


# Request/Response models for API
class LoginRequest(BaseModel):
    """Login request model."""
    username: str
    password: str
    hardware_fingerprint: str


class LoginResponse(BaseModel):
    """Login response model."""
    success: bool
    message: str
    user_id: Optional[int] = None
    session_token: Optional[str] = None
    license_token: Optional[str] = None
    expires_at: Optional[datetime] = None
    permissions: Optional[dict] = None


class UsageUpdateRequest(BaseModel):
    """Usage update request model."""
    session_token: str
    feature_name: str
    usage_minutes: int
    timestamp: datetime


class ValidationRequest(BaseModel):
    """License validation request model."""
    license_token: str
    hardware_fingerprint: str
    current_time: datetime


class ValidationResponse(BaseModel):
    """License validation response model."""
    is_valid: bool
    expires_at: Optional[datetime] = None
    remaining_minutes: Optional[int] = None
    permissions: Optional[dict] = None
    message: Optional[str] = None