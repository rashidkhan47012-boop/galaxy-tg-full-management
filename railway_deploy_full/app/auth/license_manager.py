"""License management with online/offline validation."""

from __future__ import annotations

import json
import logging
import requests
from datetime import datetime, timedelta
from typing import Optional, Dict, Any
from pathlib import Path

from sqlmodel import Session, select

from app.data.database import get_db_session
from app.data.auth_models import User, LicenseToken, LoginRequest, ValidationResponse
from app.auth.crypto_utils import CryptoUtils
from app.auth.hardware_fingerprint import HardwareFingerprint

logger = logging.getLogger(__name__)


class LicenseManager:
    """Manages license validation and authentication."""
    
    def __init__(self, server_url: Optional[str] = None, 
                 secret_key: str = "default-secret-key"):
        self.server_url = server_url or "https://your-license-server.com/api"
        self.secret_key = secret_key
        self.local_cache_file = Path("license_cache.dat")
        self.max_offline_days = 7  # Maximum offline validation days
    
    def authenticate_online(self, username: str, password: str) -> Dict[str, Any]:
        """Authenticate user with online server."""
        try:
            hardware_fp = HardwareFingerprint.generate()
            
            # Prepare login request
            login_data = {
                "username": username,
                "password": password,
                "hardware_fingerprint": hardware_fp,
                "timestamp": datetime.now().isoformat(),
                "client_version": "1.0.0"
            }
            
            # Add API signature
            signature = CryptoUtils.generate_api_signature(login_data, self.secret_key)
            
            headers = {
                "Content-Type": "application/json",
                "X-API-Signature": signature
            }
            
            # Send login request
            response = requests.post(
                f"{self.server_url}/auth/login",
                json=login_data,
                headers=headers,
                timeout=30
            )
            
            if response.status_code == 200:
                result = response.json()
                
                if result.get("success"):
                    # Store license token locally for offline validation
                    self._store_license_cache(result)
                    logger.info(f"Online authentication successful for {username}")
                    return result
                else:
                    return {"success": False, "message": result.get("message", "Authentication failed")}
            else:
                return {"success": False, "message": f"Server error: {response.status_code}"}
                
        except requests.RequestException as e:
            logger.warning(f"Online authentication failed: {e}")
            return {"success": False, "message": f"无法连接到认证服务器: {str(e)}"}
        except Exception as e:
            logger.error(f"Authentication error: {e}")
            return {"success": False, "message": str(e)}
    
    def _authenticate_offline(self, username: str, password: str) -> Dict[str, Any]:
        """Authenticate user with cached license data."""
        try:
            # Load cached license data
            cache_data = self._load_license_cache()
            if not cache_data:
                return {"success": False, "message": "No offline license data available"}
            
            # Check username match
            if cache_data.get("username") != username:
                return {"success": False, "message": "Username mismatch"}
            
            # Verify password hash
            stored_hash = cache_data.get("password_hash")
            salt = cache_data.get("salt")
            if not stored_hash or not salt:
                return {"success": False, "message": "Invalid offline license data"}
            
            if not CryptoUtils.verify_password(password, stored_hash, salt):
                return {"success": False, "message": "Invalid credentials"}
            
            # Check license expiration
            expires_at = datetime.fromisoformat(cache_data.get("expires_at"))
            if datetime.now() > expires_at:
                return {"success": False, "message": "License expired"}
            
            # Check hardware fingerprint
            stored_fp = cache_data.get("hardware_fingerprint")
            current_fp = HardwareFingerprint.generate()
            if not HardwareFingerprint.verify_fingerprint(stored_fp, current_fp):
                return {"success": False, "message": "Hardware mismatch"}
            
            # Check offline validation limit
            last_online = datetime.fromisoformat(cache_data.get("last_online_validation"))
            if datetime.now() - last_online > timedelta(days=self.max_offline_days):
                return {
                    "success": False,
                    "message": f"Offline validation expired. Please connect to internet."
                }
            
            logger.info(f"Offline authentication successful for {username}")
            return {
                "success": True,
                "message": "Authenticated offline",
                "user_id": cache_data.get("user_id"),
                "license_token": cache_data.get("license_token"),
                "expires_at": expires_at,
                "permissions": cache_data.get("permissions"),
                "offline_mode": True
            }
            
        except Exception as e:
            logger.error(f"Offline authentication error: {e}")
            return {"success": False, "message": "Offline authentication failed"}
    
    def validate_license_token(self, license_token: str) -> ValidationResponse:
        """Validate license token (online or offline)."""
        try:
            # Try online validation first
            return self._validate_online(license_token)
        except Exception as e:
            logger.warning(f"Online validation failed: {e}")
            # Fall back to offline validation
            return self._validate_offline(license_token)
    
    def _validate_online(self, license_token: str) -> ValidationResponse:
        """Validate license token with server."""
        hardware_fp = HardwareFingerprint.generate()
        
        validation_data = {
            "license_token": license_token,
            "hardware_fingerprint": hardware_fp,
            "timestamp": datetime.now().isoformat()
        }
        
        signature = CryptoUtils.generate_api_signature(validation_data, self.secret_key)
        headers = {
            "Content-Type": "application/json",
            "X-API-Signature": signature
        }
        
        response = requests.post(
            f"{self.server_url}/auth/validate",
            json=validation_data,
            headers=headers,
            timeout=15
        )
        
        if response.status_code == 200:
            result = response.json()
            # Update local cache with fresh data
            if result.get("is_valid"):
                self._update_license_cache(result)
            
            return ValidationResponse(**result)
        else:
            raise Exception(f"Server validation failed: {response.status_code}")
    
    def _validate_offline(self, license_token: str) -> ValidationResponse:
        """Validate license token using local cache."""
        # Verify token structure and signature
        payload = CryptoUtils.verify_license_token(license_token, self.secret_key)
        if not payload:
            return ValidationResponse(
                is_valid=False,
                message="Invalid license token"
            )
        
        # Check expiration
        expires_at = datetime.fromisoformat(payload["expires_at"])
        if datetime.now() > expires_at:
            return ValidationResponse(
                is_valid=False,
                message="License token expired"
            )
        
        # Load cache to get additional info
        cache_data = self._load_license_cache()
        if cache_data:
            remaining_minutes = cache_data.get("remaining_minutes", 0)
            permissions = cache_data.get("permissions", {})
        else:
            remaining_minutes = None
            permissions = {}
        
        return ValidationResponse(
            is_valid=True,
            expires_at=expires_at,
            remaining_minutes=remaining_minutes,
            permissions=permissions,
            message="Validated offline"
        )
    
    def _store_license_cache(self, auth_result: Dict[str, Any]) -> None:
        """Store license data for offline validation."""
        cache_data = {
            "username": auth_result.get("username"),
            "user_id": auth_result.get("user_id"),
            "license_token": auth_result.get("license_token"),
            "password_hash": auth_result.get("password_hash"),
            "salt": auth_result.get("salt"),
            "hardware_fingerprint": HardwareFingerprint.generate(),
            "expires_at": auth_result.get("expires_at"),
            "permissions": auth_result.get("permissions", {}),
            "remaining_minutes": auth_result.get("remaining_minutes"),
            "last_online_validation": datetime.now().isoformat(),
            "cached_at": datetime.now().isoformat()
        }
        
        # Encrypt cache data
        cache_json = json.dumps(cache_data)
        encryption_key = CryptoUtils.derive_key_from_password(
            auth_result.get("username", ""), 
            "cache-salt-" + HardwareFingerprint.generate_short()
        )
        
        encrypted_cache = CryptoUtils.encrypt_data(cache_json, encryption_key)
        
        # Save to file
        self.local_cache_file.write_text(encrypted_cache, encoding="utf-8")
        logger.debug("License cache stored successfully")
    
    def _load_license_cache(self) -> Optional[Dict[str, Any]]:
        """Load license data from cache."""
        try:
            if not self.local_cache_file.exists():
                return None
            
            encrypted_cache = self.local_cache_file.read_text(encoding="utf-8")
            
            # Try to decrypt with current hardware fingerprint
            username = "unknown"  # We don't have username yet
            encryption_key = CryptoUtils.derive_key_from_password(
                username,
                "cache-salt-" + HardwareFingerprint.generate_short()
            )
            
            try:
                cache_json = CryptoUtils.decrypt_data(encrypted_cache, encryption_key)
                return json.loads(cache_json)
            except:
                # Cache might be corrupted or from different machine
                logger.warning("Failed to decrypt license cache")
                return None
                
        except Exception as e:
            logger.error(f"Failed to load license cache: {e}")
            return None
    
    def _update_license_cache(self, validation_result: Dict[str, Any]) -> None:
        """Update cache with fresh validation data."""
        cache_data = self._load_license_cache()
        if cache_data:
            cache_data.update({
                "last_online_validation": datetime.now().isoformat(),
                "remaining_minutes": validation_result.get("remaining_minutes"),
                "permissions": validation_result.get("permissions", {}),
                "expires_at": validation_result.get("expires_at")
            })
            
            # Re-encrypt and save
            username = cache_data.get("username", "unknown")
            cache_json = json.dumps(cache_data)
            encryption_key = CryptoUtils.derive_key_from_password(
                username,
                "cache-salt-" + HardwareFingerprint.generate_short()
            )
            
            encrypted_cache = CryptoUtils.encrypt_data(cache_json, encryption_key)
            self.local_cache_file.write_text(encrypted_cache, encoding="utf-8")
    
    def clear_license_cache(self) -> None:
        """Clear local license cache."""
        try:
            if self.local_cache_file.exists():
                self.local_cache_file.unlink()
                logger.info("License cache cleared")
        except Exception as e:
            logger.error(f"Failed to clear license cache: {e}")
    
    def sync_usage_data(self, session_token: str, usage_data: Dict[str, Any]) -> bool:
        """Sync usage data with server."""
        try:
            sync_data = {
                "session_token": session_token,
                "usage_data": usage_data,
                "timestamp": datetime.now().isoformat()
            }
            
            signature = CryptoUtils.generate_api_signature(sync_data, self.secret_key)
            headers = {
                "Content-Type": "application/json",
                "X-API-Signature": signature
            }
            
            response = requests.post(
                f"{self.server_url}/usage/sync",
                json=sync_data,
                headers=headers,
                timeout=15
            )
            
            return response.status_code == 200
            
        except Exception as e:
            logger.warning(f"Failed to sync usage data: {e}")
            return False