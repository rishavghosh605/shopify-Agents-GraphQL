import hashlib
import json
from datetime import datetime, timedelta
from typing import Any, Optional
from threading import Lock


class CacheService:
    """Simple in-memory cache with TTL support for Shopify responses."""

    def __init__(self, default_ttl_seconds: int = 300):
        self._cache: dict[str, dict] = {}
        self._lock = Lock()
        self.default_ttl = default_ttl_seconds
        self._hits = 0
        self._misses = 0

    def _generate_key(self, store_id: str, query: str) -> str:
        """Generate a cache key from store_id and query."""
        content = f"{store_id}:{query}"
        return hashlib.sha256(content.encode()).hexdigest()

    def get(self, store_id: str, query: str) -> Optional[Any]:
        """Get cached data if it exists and hasn't expired."""
        key = self._generate_key(store_id, query)

        with self._lock:
            if key not in self._cache:
                self._misses += 1
                return None

            entry = self._cache[key]
            if datetime.now() > entry["expires_at"]:
                del self._cache[key]
                self._misses += 1
                return None

            entry["hits"] += 1
            self._hits += 1
            return entry["data"]

    def set(self, store_id: str, query: str, data: Any, ttl_seconds: Optional[int] = None) -> None:
        """Store data in cache with TTL."""
        key = self._generate_key(store_id, query)
        ttl = ttl_seconds or self.default_ttl

        with self._lock:
            self._cache[key] = {
                "data": data,
                "expires_at": datetime.now() + timedelta(seconds=ttl),
                "created_at": datetime.now(),
                "hits": 0,
                "store_id": store_id
            }

    def invalidate(self, store_id: str, query: str) -> bool:
        """Invalidate a specific cache entry."""
        key = self._generate_key(store_id, query)

        with self._lock:
            if key in self._cache:
                del self._cache[key]
                return True
            return False

    def invalidate_store(self, store_id: str) -> int:
        """Invalidate all cache entries for a specific store."""
        count = 0
        with self._lock:
            keys_to_delete = [
                key for key, entry in self._cache.items()
                if entry.get("store_id") == store_id
            ]
            for key in keys_to_delete:
                del self._cache[key]
                count += 1
        return count

    def clear(self) -> int:
        """Clear all cache entries."""
        with self._lock:
            count = len(self._cache)
            self._cache.clear()
            return count

    def get_stats(self) -> dict:
        """Get cache statistics."""
        with self._lock:
            now = datetime.now()
            active_entries = sum(
                1 for entry in self._cache.values()
                if entry["expires_at"] > now
            )

            return {
                "total_entries": len(self._cache),
                "active_entries": active_entries,
                "hits": self._hits,
                "misses": self._misses,
                "stores_cached": len(set(
                    entry["store_id"] for entry in self._cache.values()
                ))
            }


# Global cache instance
_cache_instance: Optional[CacheService] = None


def get_cache() -> CacheService:
    """Get or create the global cache instance."""
    global _cache_instance
    if _cache_instance is None:
        _cache_instance = CacheService(default_ttl_seconds=300)
    return _cache_instance
