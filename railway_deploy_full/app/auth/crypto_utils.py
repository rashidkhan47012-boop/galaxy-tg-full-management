"""Cryptographic utilities for secure authentication."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
from datetime import datetime, timedelta
from typing import Any, Dict, Optional

from cryptography.fernet import Fernet
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC


class CryptoUtils:
    """Cryptographic utilities for authentication system."""
    
    @staticmethod
    def generate_salt(length: int = 32) -> str:
        """Generate random salt."""
        return secrets.token_hex(length)
    
    @staticmethod
    def generate_key() -> str:
        """Generate encryption key."""
        return base64.urlsafe_b64encode(secrets.token_bytes(32)).decode()
    
    @staticmethod
    def derive_key_from_password(password: str, salt: str) -> bytes:
        """Derive encryption key from password."""
        kdf = PBKDF2HMAC(
            algorithm=hashes.SHA256(),
            length=32,
            salt=salt.encode(),
            iterations=100000,
        )
        return base64.urlsafe_b64encode(kdf.derive(password.encode()))
    
    @staticmethod
    def hash_password(password: str, salt: Optional[str] = None) -> tuple[str, str]:
        """
        Hash password with salt.
        
        Returns:
            Tuple of (password_hash, salt)
        """
        if salt is None:
            salt = CryptoUtils.generate_salt()
        
        # Use PBKDF2 with SHA-256
        password_hash = hashlib.pbkdf2_hmac(
            'sha256',
            password.encode(),
            salt.encode(),
            100000  # iterations
        )
        
        return base64.b64encode(password_hash).decode(), salt
    
    @staticmethod
    def verify_password(password: str, stored_hash: str, salt: str) -> bool:
        """Verify password against stored hash."""
        computed_hash, _ = CryptoUtils.hash_password(password, salt)
        return hmac.compare_digest(computed_hash, stored_hash)
    
    @staticmethod
    def encrypt_data(data: str, key: str) -> str:
        """Encrypt data with Fernet."""
        f = Fernet(key.encode() if isinstance(key, str) else key)
        encrypted = f.encrypt(data.encode())
        return base64.b64encode(encrypted).decode()
    
    @staticmethod
    def decrypt_data(encrypted_data: str, key: str) -> str:
        """Decrypt data with Fernet."""
        try:
            f = Fernet(key.encode() if isinstance(key, str) else key)
            decrypted = f.decrypt(base64.b64decode(encrypted_data.encode()))
            return decrypted.decode()
        except Exception:
            raise ValueError("Failed to decrypt data")
    
    @staticmethod
    def generate_session_token() -> str:
        """Generate secure session token."""
        return secrets.token_urlsafe(32)
    
    @staticmethod
    def generate_license_token(user_id: int, expires_at: datetime, 
                              secret_key: str) -> str:
        """
        Generate license token with embedded expiration.
        
        Args:
            user_id: User identifier
            expires_at: Token expiration datetime
            secret_key: Secret key for signing
            
        Returns:
            Base64 encoded license token
        """
        payload = {
            'user_id': user_id,
            'expires_at': expires_at.isoformat(),
            'issued_at': datetime.now().isoformat(),
            'nonce': secrets.token_hex(16)
        }
        
        # Convert to JSON and encode
        payload_json = json.dumps(payload, sort_keys=True)
        payload_b64 = base64.b64encode(payload_json.encode()).decode()
        
        # Generate HMAC signature
        signature = hmac.new(
            secret_key.encode(),
            payload_b64.encode(),
            hashlib.sha256
        ).hexdigest()
        
        # Combine payload and signature
        token = f"{payload_b64}.{signature}"
        return base64.b64encode(token.encode()).decode()
    
    @staticmethod
    def verify_license_token(token: str, secret_key: str) -> Optional[Dict[str, Any]]:
        """
        Verify and decode license token.
        
        Args:
            token: License token to verify
            secret_key: Secret key for verification
            
        Returns:
            Decoded payload if valid, None otherwise
        """
        try:
            # Decode base64 token
            decoded_token = base64.b64decode(token.encode()).decode()
            
            # Split payload and signature
            parts = decoded_token.split('.')
            if len(parts) != 2:
                return None
            
            payload_b64, signature = parts
            
            # Verify signature
            expected_signature = hmac.new(
                secret_key.encode(),
                payload_b64.encode(),
                hashlib.sha256
            ).hexdigest()
            
            if not hmac.compare_digest(signature, expected_signature):
                return None
            
            # Decode payload
            payload_json = base64.b64decode(payload_b64.encode()).decode()
            payload = json.loads(payload_json)
            
            # Check expiration
            expires_at = datetime.fromisoformat(payload['expires_at'])
            if datetime.now() > expires_at:
                return None
            
            return payload
            
        except Exception:
            return None
    
    @staticmethod
    def generate_api_signature(data: Dict[str, Any], secret_key: str) -> str:
        """Generate HMAC signature for API requests."""
        # Sort keys for consistent signature
        sorted_data = json.dumps(data, sort_keys=True)
        
        signature = hmac.new(
            secret_key.encode(),
            sorted_data.encode(),
            hashlib.sha256
        ).hexdigest()
        
        return signature
    
    @staticmethod
    def verify_api_signature(data: Dict[str, Any], signature: str, 
                           secret_key: str) -> bool:
        """Verify HMAC signature for API requests."""
        expected_signature = CryptoUtils.generate_api_signature(data, secret_key)
        return hmac.compare_digest(signature, expected_signature)