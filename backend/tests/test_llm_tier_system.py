import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.db.models import Base, LLMProvider
from app.services.maestro_agent import get_router_for_tier
from app.domain.models import LLMProviderSchema


@pytest.fixture
def test_db():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine)
    session = Session()
    yield session
    session.close()


def test_get_router_for_tier_filtering(test_db, monkeypatch):
    # Setup test providers
    p1 = LLMProvider(name="Gemini Pro", model="gemini/gemini-1.5-pro", tier="maestro", priority=1, enabled=True)
    p2 = LLMProvider(name="Gemini Flash", model="gemini/gemini-1.5-flash", tier="worker", priority=2, enabled=True)
    p3 = LLMProvider(name="GPT-4o", model="openai/gpt-4o", tier="any", priority=3, enabled=True)

    test_db.add_all([p1, p2, p3])
    test_db.commit()

    # Patch SessionLocal used inside get_router_for_tier to return our test_db session
    monkeypatch.setattr("app.db.session.SessionLocal", lambda: test_db)

    # Test maestro tier
    router_maestro = get_router_for_tier("maestro")
    assert len(router_maestro.models_config) == 1
    assert router_maestro.models_config[0]["model"] == "gemini/gemini-1.5-pro"

    # Test worker tier
    router_worker = get_router_for_tier("worker")
    assert len(router_worker.models_config) == 1
    assert router_worker.models_config[0]["model"] == "gemini/gemini-1.5-flash"

    # Test any tier
    router_any = get_router_for_tier("any")
    assert len(router_any.models_config) == 3


def test_get_router_for_tier_fallback(test_db, monkeypatch):
    # Setup only worker and any providers (no maestro provider)
    p1 = LLMProvider(name="Gemini Flash", model="gemini/gemini-1.5-flash", tier="worker", priority=1, enabled=True)
    test_db.add(p1)
    test_db.commit()

    monkeypatch.setattr("app.db.session.SessionLocal", lambda: test_db)

    # When requesting "maestro", it should fallback to all active providers ("any")
    router_maestro_fallback = get_router_for_tier("maestro")
    assert len(router_maestro_fallback.models_config) == 1
    assert router_maestro_fallback.models_config[0]["model"] == "gemini/gemini-1.5-flash"


def test_llm_provider_schema_tier():
    schema = LLMProviderSchema(name="Test", model="gemini/flash", tier="worker")
    assert schema.tier == "worker"

    schema_default = LLMProviderSchema(name="Test", model="gemini/flash")
    assert schema_default.tier == "any"
