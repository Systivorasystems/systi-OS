import io
import json
from urllib.error import HTTPError

import pytest

from apps.ai import providers, services
from apps.ai.models import AIRequest
from apps.knowledge.models import Article
from apps.knowledge.tests.test_knowledge import make
from apps.leads.models import Business, Lead, LeadEvidence, LeadSource

pytestmark = pytest.mark.django_db
ASK = "/api/v1/ai/ask/"
BRIEF = "/api/v1/ai/lead-brief/"
CODES = ("ai.use", "knowledge.view", "leads.view")


@pytest.fixture(autouse=True)
def test_mode(settings):
    # Tests must never use a real key from .env or cost money.
    settings.AI_PROVIDER = "mock"
    settings.AI_MODEL = ""
    settings.AI_API_KEY = ""
    settings.AI_DAILY_LIMIT = 50


def approved(user_api, status="approved"):
    from apps.accounts.models import User

    return Article.objects.create(
        title="Refund policy",
        body="Refunds are reviewed within seven days.",
        status=status,
        created_by=User.objects.first(),
    )


def test_answers_only_from_approved_articles(monkeypatch):
    api = make(codes=CODES)
    approved(api, status="draft")
    monkeypatch.setattr(providers, "generate", lambda *a: pytest.fail("provider called"))
    response = api.post(ASK, {"question": "What is the refund policy?"}, format="json")
    assert response.data["status"] == "no_source"
    assert response.data["sources"] == []


def test_sends_sources_and_records_them(monkeypatch):
    api = make(codes=CODES)
    item = approved(api)
    sent = []

    def fake(system, prompt):
        sent.append(prompt)
        return providers.Reply("Seven days [1].", 10, 5)

    monkeypatch.setattr(providers, "generate", fake)
    response = api.post(ASK, {"question": "How are refunds handled?"}, format="json")
    assert response.status_code == 201
    assert response.data["answer"] == "Seven days [1]."
    assert response.data["sources"][0]["id"] == str(item.pk)
    assert "within seven days" in sent[0]


def test_permissions_and_private_history():
    owner, other = make(codes=CODES), make("o@example.com", CODES)
    approved(owner)
    owner.post(ASK, {"question": "refunds"}, format="json")
    assert other.get("/api/v1/ai/requests/").data["count"] == 0
    blocked = make("n@example.com", ("knowledge.view",))
    assert blocked.post(ASK, {"question": "refunds"}, format="json").status_code == 403
    no_knowledge = make("p@example.com", ("ai.use",))
    assert no_knowledge.post(ASK, {"question": "refunds"}, format="json").status_code == 403


def test_daily_limit(settings):
    settings.AI_DAILY_LIMIT = 1
    api = make(codes=CODES)
    approved(api)
    assert api.post(ASK, {"question": "refunds"}, format="json").status_code == 201
    assert api.post(ASK, {"question": "refunds"}, format="json").status_code == 429


def test_missing_key_is_reported(settings):
    settings.AI_PROVIDER = "claude"
    api = make(codes=CODES)
    approved(api)
    assert api.post(ASK, {"question": "refunds"}, format="json").status_code == 503
    assert not AIRequest.objects.exists()


def test_provider_failure_is_recorded_without_leaking(settings, monkeypatch):
    settings.AI_PROVIDER, settings.AI_MODEL, settings.AI_API_KEY = "claude", "m", "secret-key"

    def refuse(*args, **kwargs):
        raise HTTPError("u", 401, "secret-key rejected", {}, io.BytesIO(b"secret-key"))

    monkeypatch.setattr(providers, "urlopen", refuse)
    api = make(codes=CODES)
    approved(api)
    response = api.post(ASK, {"question": "refunds"}, format="json")
    assert response.status_code == 502
    assert "secret-key" not in str(response.data)
    assert AIRequest.objects.get().status == "failed"


def test_lead_brief_respects_ownership_and_sends_no_contact_details():
    api = make(codes=CODES)
    business = Business.objects.create(
        name="Alpha",
        public_email="boss@alpha.example",
        phone="03001234567",
        source=LeadSource.objects.get(name="Manual entry"),
    )
    lead = Lead.objects.create(business=business)
    LeadEvidence.objects.create(lead=lead, evidence_type="web", claim="No contact form")
    assert api.post(BRIEF, {"lead": str(lead.pk)}, format="json").status_code == 400
    from apps.accounts.models import User

    lead.owner = User.objects.get(email="k@example.com")
    lead.save()
    assert api.post(BRIEF, {"lead": str(lead.pk)}, format="json").status_code == 201
    facts = json.dumps(services.lead_facts(lead))
    assert "No contact form" in facts
    assert "boss@alpha" not in facts and "0300" not in facts


@pytest.mark.parametrize(
    "name,body",
    [
        (
            "claude",
            {
                "content": [{"type": "thinking", "thinking": ""}, {"type": "text", "text": "ok"}],
                "usage": {"input_tokens": 3, "output_tokens": 2},
                "stop_reason": "end_turn",
            },
        ),
        (
            "openai",
            {
                "output": [
                    {"type": "reasoning"},
                    {"type": "message", "content": [{"type": "output_text", "text": "ok"}]},
                ],
                "usage": {"input_tokens": 3, "output_tokens": 2},
                "status": "completed",
            },
        ),
        (
            "gemini",
            {
                "candidates": [{"content": {"parts": [{"text": "ok"}]}, "finishReason": "STOP"}],
                "usageMetadata": {"promptTokenCount": 3, "candidatesTokenCount": 2},
            },
        ),
    ],
)
def test_provider_replies_are_read(settings, monkeypatch, name, body):
    settings.AI_PROVIDER, settings.AI_MODEL, settings.AI_API_KEY = name, "model-x", "k"
    monkeypatch.setattr(providers, "urlopen", lambda *a, **k: io.BytesIO(json.dumps(body).encode()))
    assert providers.generate("s", "p") == providers.Reply("ok", 3, 2, False)
