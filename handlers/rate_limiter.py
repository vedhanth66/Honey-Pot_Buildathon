from datetime import datetime
from collections import defaultdict
from datetime import timedelta

import logging
logger = logging.getLogger()

# SECURITY CONTROL:
# Prevents:
# - Spam attacks
# - Resource exhaustion
# - LLM abuse
#
# Also ensures fair usage across sessions

class RateLimiter:
    def __init__(self, max_requests: int = 50, window_seconds: int = 60):
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self.requests = defaultdict(list)
    
    def check_rate_limit(self, session_id: str) -> tuple[bool, str|None]:
        now = datetime.now()
        cutoff = now - timedelta(seconds=self.window_seconds)
        
        self.requests[session_id] = [
            ts for ts in self.requests[session_id] if ts > cutoff
        ]
        
        if len(self.requests[session_id]) >= self.max_requests:
            logger.warning(f"Rate limit exceeded for session: {session_id}")
            return False, f"Too many requests. Please wait {self.window_seconds} seconds."
        
        self.requests[session_id].append(now)
        return True, None
    
    def cleanup_old_sessions(self):
        cutoff = datetime.now() - timedelta(seconds=self.window_seconds * 2)
        to_remove = []
        
        for session_id, timestamps in self.requests.items():
            if not timestamps or max(timestamps) < cutoff:
                to_remove.append(session_id)
        
        for session_id in to_remove:
            del self.requests[session_id]
