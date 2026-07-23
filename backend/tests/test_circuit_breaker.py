import pytest
from datetime import datetime, timedelta
from app.llm.circuit_breaker import CircuitBreaker, CircuitState

def test_circuit_breaker_transitions():
    cb = CircuitBreaker()
    model = "test/mock-model-cb"

    # 1. Initially CLOSED
    allowed, state, cooldown = cb.should_allow_request(model)
    assert allowed is True
    assert state == CircuitState.CLOSED.value

    # 2. Record 2 failures -> still CLOSED
    cb.record_failure(model)
    cb.record_failure(model)
    allowed, state, cooldown = cb.should_allow_request(model)
    assert allowed is True
    assert state == CircuitState.CLOSED.value

    # 3. 3rd failure -> transition to OPEN
    cb.record_failure(model)
    allowed, state, cooldown = cb.should_allow_request(model)
    assert allowed is False
    assert state == CircuitState.OPEN.value
    assert cooldown is not None and cooldown > 0

    # 4. Simulate cooldown expiry by modifying internal memory state
    state_info = cb.get_state(model)
    state_info["opened_at"] = datetime.utcnow() - timedelta(seconds=65)

    # 5. should_allow_request now transitions to HALF_OPEN probe
    allowed, state, cooldown = cb.should_allow_request(model)
    assert allowed is True
    assert state == CircuitState.HALF_OPEN.value

    # 6. Probe fails -> returns immediately to OPEN
    cb.record_failure(model)
    allowed, state, cooldown = cb.should_allow_request(model)
    assert allowed is False
    assert state == CircuitState.OPEN.value

    # 7. Simulate cooldown expiry again and test probe success -> CLOSED
    state_info = cb.get_state(model)
    state_info["opened_at"] = datetime.utcnow() - timedelta(seconds=65)

    allowed, state, cooldown = cb.should_allow_request(model)
    assert allowed is True
    assert state == CircuitState.HALF_OPEN.value

    cb.record_success(model)
    allowed, state, cooldown = cb.should_allow_request(model)
    assert allowed is True
    assert state == CircuitState.CLOSED.value
