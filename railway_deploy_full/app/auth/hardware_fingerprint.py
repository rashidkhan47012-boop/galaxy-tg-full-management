"""Hardware fingerprint generation for device identification."""

from __future__ import annotations

import hashlib
import platform
import uuid
import subprocess
import logging
from typing import Optional

logger = logging.getLogger(__name__)


class HardwareFingerprint:
    """Generate unique hardware fingerprint for device binding."""
    
    @staticmethod
    def get_machine_id() -> str:
        """Get unique machine identifier."""
        try:
            # Try to get Windows machine GUID
            if platform.system() == "Windows":
                result = subprocess.run(
                    ["wmic", "csproduct", "get", "UUID"],
                    capture_output=True,
                    text=True,
                    timeout=10
                )
                if result.returncode == 0:
                    lines = result.stdout.strip().split('\n')
                    for line in lines:
                        line = line.strip()
                        if line and line != "UUID":
                            return line
            
            # Fallback to MAC address based UUID
            mac = ':'.join(['{:02x}'.format((uuid.getnode() >> i) & 0xff) 
                           for i in range(0, 8*6, 8)][::-1])
            return str(uuid.uuid5(uuid.NAMESPACE_DNS, mac))
            
        except Exception as e:
            logger.warning(f"Failed to get machine ID: {e}")
            # Last resort: generate from hostname and user
            return str(uuid.uuid5(uuid.NAMESPACE_DNS, 
                                platform.node() + platform.system()))
    
    @staticmethod
    def get_cpu_info() -> str:
        """Get CPU information."""
        try:
            if platform.system() == "Windows":
                result = subprocess.run(
                    ["wmic", "cpu", "get", "ProcessorId"],
                    capture_output=True,
                    text=True,
                    timeout=10
                )
                if result.returncode == 0:
                    lines = result.stdout.strip().split('\n')
                    for line in lines:
                        line = line.strip()
                        if line and line != "ProcessorId":
                            return line[:16]  # First 16 chars
            
            return platform.processor()[:16] or "unknown"
            
        except Exception as e:
            logger.warning(f"Failed to get CPU info: {e}")
            return platform.processor()[:16] or "unknown"
    
    @staticmethod
    def get_system_info() -> str:
        """Get basic system information."""
        return f"{platform.system()}-{platform.release()}-{platform.machine()}"
    
    @classmethod
    def generate(cls, include_network: bool = False) -> str:
        """
        Generate hardware fingerprint.
        
        Args:
            include_network: Whether to include network adapter info
            
        Returns:
            Hardware fingerprint string
        """
        components = [
            cls.get_machine_id(),
            cls.get_cpu_info(),
            cls.get_system_info(),
            platform.node(),  # Computer name
        ]
        
        if include_network:
            # Add MAC address
            mac = uuid.getnode()
            components.append(str(mac))
        
        # Combine all components
        combined = "|".join(str(c) for c in components)
        
        # Generate SHA-256 hash
        fingerprint = hashlib.sha256(combined.encode()).hexdigest()
        
        logger.debug(f"Generated hardware fingerprint from: {combined}")
        return fingerprint
    
    @classmethod
    def generate_short(cls) -> str:
        """Generate shorter hardware fingerprint (first 16 chars)."""
        return cls.generate()[:16]
    
    @classmethod
    def verify_fingerprint(cls, stored_fingerprint: str, 
                          tolerance: float = 0.8) -> bool:
        """
        Verify hardware fingerprint with tolerance for hardware changes.
        
        Args:
            stored_fingerprint: Previously stored fingerprint
            tolerance: Similarity tolerance (0.0 to 1.0)
            
        Returns:
            True if fingerprint matches within tolerance
        """
        current = cls.generate()
        
        if current == stored_fingerprint:
            return True
        
        # Calculate similarity (simple character match ratio)
        if len(stored_fingerprint) == 0:
            return False
            
        matches = sum(1 for a, b in zip(current, stored_fingerprint) if a == b)
        similarity = matches / max(len(current), len(stored_fingerprint))
        
        logger.debug(f"Fingerprint similarity: {similarity:.2f}")
        return similarity >= tolerance