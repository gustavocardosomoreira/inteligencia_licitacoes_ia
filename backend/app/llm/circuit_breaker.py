import logging
import threading
from datetime import datetime, timezone
from typing import Tuple, Optional, Dict, Any
from enum import Enum

from app.db.base import as_utc

logger = logging.getLogger(__name__)

class CircuitState(str, Enum):
    CLOSED = "closed"
    OPEN = "open"
    HALF_OPEN = "half_open"

class CircuitBreaker:
    FAILURE_THRESHOLD = 3
    FAILURE_WINDOW_SECONDS = 300
    COOLDOWN_SECONDS = 60

    def __init__(self):
        self._lock = threading.Lock()
        self._memory_state: Dict[str, Dict[str, Any]] = {}

    def _get_db_session(self):
        from app.db.session import SessionLocal
        return SessionLocal()

    def _sync_to_db(self, model_name: str, state: str, failure_count: int, last_failure_at: Optional[datetime], opened_at: Optional[datetime]):
        try:
            db = self._get_db_session()
            try:
                from app.db.models import LLMProvider
                provider = db.query(LLMProvider).filter(LLMProvider.model == model_name).first()
                if provider:
                    provider.circuit_state = state
                    provider.circuit_failure_count = failure_count
                    provider.circuit_last_failure_at = last_failure_at
                    provider.circuit_opened_at = opened_at
                    db.commit()
            finally:
                db.close()
        except Exception as e:
            logger.warning(f"Erro ao sincronizar CircuitBreaker no DB para {model_name}: {e}")

    def get_state(self, model_name: str) -> Dict[str, Any]:
        with self._lock:
            return self._get_or_init_state_locked(model_name)

    def should_allow_request(self, model_name: str) -> Tuple[bool, str, Optional[float]]:
        with self._lock:
            state_info = self._get_or_init_state_locked(model_name)
            current_state = state_info["state"]
            opened_at = state_info["opened_at"]
            now = datetime.now(timezone.utc)

            if current_state == CircuitState.CLOSED.value:
                return True, CircuitState.CLOSED.value, None

            if current_state == CircuitState.OPEN.value:
                if opened_at:
                    elapsed = (now - as_utc(opened_at)).total_seconds()
                    remaining = max(0.0, self.COOLDOWN_SECONDS - elapsed)
                    if remaining <= 0:
                        # Transition to HALF_OPEN probe state
                        state_info["state"] = CircuitState.HALF_OPEN.value
                        logger.info(f"CircuitBreaker [{model_name}]: OPEN -> HALF_OPEN (cooldown expirou)")
                        self._sync_to_db(model_name, CircuitState.HALF_OPEN.value, state_info["failure_count"], state_info["last_failure_at"], state_info["opened_at"])
                        return True, CircuitState.HALF_OPEN.value, None
                    else:
                        return False, CircuitState.OPEN.value, remaining
                else:
                    state_info["opened_at"] = now
                    return False, CircuitState.OPEN.value, float(self.COOLDOWN_SECONDS)

            if current_state == CircuitState.HALF_OPEN.value:
                return True, CircuitState.HALF_OPEN.value, None

            return True, CircuitState.CLOSED.value, None

    def record_success(self, model_name: str):
        with self._lock:
            state_info = self._get_or_init_state_locked(model_name)
            prev_state = state_info["state"]
            state_info["state"] = CircuitState.CLOSED.value
            state_info["failure_count"] = 0
            state_info["last_failure_at"] = None
            state_info["opened_at"] = None
            if prev_state != CircuitState.CLOSED.value:
                logger.info(f"CircuitBreaker [{model_name}]: {prev_state} -> CLOSED (chamada bem sucedida)")
            self._sync_to_db(model_name, CircuitState.CLOSED.value, 0, None, None)

    def record_failure(self, model_name: str):
        with self._lock:
            state_info = self._get_or_init_state_locked(model_name)
            current_state = state_info["state"]
            now = datetime.now(timezone.utc)
            last_fail = state_info["last_failure_at"]

            if current_state == CircuitState.HALF_OPEN.value:
                # Probe failed! Immediately return to OPEN
                state_info["state"] = CircuitState.OPEN.value
                state_info["failure_count"] += 1
                state_info["last_failure_at"] = now
                state_info["opened_at"] = now
                logger.warning(f"CircuitBreaker [{model_name}]: HALF_OPEN -> OPEN (sonda falhou)")
                self._sync_to_db(model_name, CircuitState.OPEN.value, state_info["failure_count"], now, now)
                return

            # CLOSED state failure accumulation
            if last_fail and (now - as_utc(last_fail)).total_seconds() > self.FAILURE_WINDOW_SECONDS:
                state_info["failure_count"] = 1
            else:
                state_info["failure_count"] += 1

            state_info["last_failure_at"] = now

            if state_info["failure_count"] >= self.FAILURE_THRESHOLD:
                state_info["state"] = CircuitState.OPEN.value
                state_info["opened_at"] = now
                logger.warning(f"CircuitBreaker [{model_name}]: CLOSED -> OPEN ({state_info['failure_count']} falhas no período)")
                self._sync_to_db(model_name, CircuitState.OPEN.value, state_info["failure_count"], now, now)
            else:
                self._sync_to_db(model_name, state_info["state"], state_info["failure_count"], now, state_info["opened_at"])

    def _get_or_init_state_locked(self, model_name: str) -> Dict[str, Any]:
        if model_name not in self._memory_state:
            state_data = {
                "state": CircuitState.CLOSED.value,
                "failure_count": 0,
                "last_failure_at": None,
                "opened_at": None
            }
            try:
                db = self._get_db_session()
                try:
                    from app.db.models import LLMProvider
                    provider = db.query(LLMProvider).filter(LLMProvider.model == model_name).first()
                    if provider and provider.circuit_state:
                        state_data = {
                            "state": provider.circuit_state,
                            "failure_count": provider.circuit_failure_count or 0,
                            "last_failure_at": provider.circuit_last_failure_at,
                            "opened_at": provider.circuit_opened_at
                        }
                finally:
                    db.close()
            except Exception as e:
                logger.warning(f"Erro ao inicializar estado do CircuitBreaker para {model_name}: {e}")
            self._memory_state[model_name] = state_data
        return self._memory_state[model_name]

# Global singleton instance
circuit_breaker = CircuitBreaker()
