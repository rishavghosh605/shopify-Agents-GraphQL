from datetime import datetime, timedelta
from typing import Optional
from threading import Lock
from dataclasses import dataclass, field


@dataclass
class ConversationMessage:
    role: str  # "user" or "assistant"
    content: str
    timestamp: datetime = field(default_factory=datetime.now)
    intent: Optional[str] = None
    confidence: Optional[str] = None


@dataclass
class Conversation:
    store_id: str
    messages: list[ConversationMessage] = field(default_factory=list)
    created_at: datetime = field(default_factory=datetime.now)
    last_activity: datetime = field(default_factory=datetime.now)

    def add_message(self, role: str, content: str, intent: Optional[str] = None, confidence: Optional[str] = None):
        self.messages.append(ConversationMessage(
            role=role,
            content=content,
            intent=intent,
            confidence=confidence
        ))
        self.last_activity = datetime.now()

    def get_context(self, max_messages: int = 10) -> list[dict]:
        """Get recent conversation history for LLM context."""
        recent = self.messages[-max_messages:] if len(self.messages) > max_messages else self.messages
        return [
            {"role": msg.role, "content": msg.content}
            for msg in recent
        ]

    def get_summary(self) -> dict:
        """Get a summary of the conversation."""
        return {
            "store_id": self.store_id,
            "message_count": len(self.messages),
            "created_at": self.created_at.isoformat(),
            "last_activity": self.last_activity.isoformat(),
            "intents_discussed": list(set(
                msg.intent for msg in self.messages if msg.intent
            ))
        }


class ConversationService:
    """Manages conversation memory for follow-up questions."""

    def __init__(self, session_timeout_minutes: int = 30, max_messages: int = 50):
        self._conversations: dict[str, Conversation] = {}
        self._lock = Lock()
        self.session_timeout = timedelta(minutes=session_timeout_minutes)
        self.max_messages = max_messages

    def _generate_session_key(self, store_id: str, session_id: Optional[str] = None) -> str:
        """Generate a unique session key."""
        if session_id:
            return f"{store_id}:{session_id}"
        return store_id

    def _cleanup_expired(self):
        """Remove expired conversations."""
        now = datetime.now()
        expired_keys = [
            key for key, conv in self._conversations.items()
            if now - conv.last_activity > self.session_timeout
        ]
        for key in expired_keys:
            del self._conversations[key]

    def get_or_create(self, store_id: str, session_id: Optional[str] = None) -> Conversation:
        """Get existing conversation or create a new one."""
        key = self._generate_session_key(store_id, session_id)

        with self._lock:
            self._cleanup_expired()

            if key not in self._conversations:
                self._conversations[key] = Conversation(store_id=store_id)

            return self._conversations[key]

    def add_exchange(
        self,
        store_id: str,
        question: str,
        answer: str,
        intent: Optional[str] = None,
        confidence: Optional[str] = None,
        session_id: Optional[str] = None
    ):
        """Add a question-answer exchange to the conversation."""
        conversation = self.get_or_create(store_id, session_id)

        conversation.add_message("user", question)
        conversation.add_message("assistant", answer, intent=intent, confidence=confidence)

        # Trim if too many messages
        if len(conversation.messages) > self.max_messages:
            conversation.messages = conversation.messages[-self.max_messages:]

    def get_context_for_llm(self, store_id: str, session_id: Optional[str] = None, max_messages: int = 10) -> list[dict]:
        """Get conversation context formatted for LLM."""
        conversation = self.get_or_create(store_id, session_id)
        return conversation.get_context(max_messages)

    def has_history(self, store_id: str, session_id: Optional[str] = None) -> bool:
        """Check if there's existing conversation history."""
        key = self._generate_session_key(store_id, session_id)
        with self._lock:
            return key in self._conversations and len(self._conversations[key].messages) > 0

    def clear_conversation(self, store_id: str, session_id: Optional[str] = None) -> bool:
        """Clear a specific conversation."""
        key = self._generate_session_key(store_id, session_id)
        with self._lock:
            if key in self._conversations:
                del self._conversations[key]
                return True
            return False

    def get_stats(self) -> dict:
        """Get conversation service statistics."""
        with self._lock:
            self._cleanup_expired()
            total_messages = sum(len(c.messages) for c in self._conversations.values())
            return {
                "active_conversations": len(self._conversations),
                "total_messages": total_messages,
                "stores_with_conversations": len(set(
                    c.store_id for c in self._conversations.values()
                ))
            }


# Global instance
_conversation_instance: Optional[ConversationService] = None


def get_conversation_service() -> ConversationService:
    """Get or create the global conversation service instance."""
    global _conversation_instance
    if _conversation_instance is None:
        _conversation_instance = ConversationService()
    return _conversation_instance
