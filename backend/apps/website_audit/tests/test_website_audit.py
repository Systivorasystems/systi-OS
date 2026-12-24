import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest.mock import patch

import pytest

from apps.leads.models import LeadEvidence
from apps.leads.tests.test_leads import ALL, make, new_lead
from apps.website_audit import analysis, fetcher
from apps.website_audit.models import WebsiteAudit
from apps.website_audit.tasks import run_audit

AUDITS = "/api/v1/website-audits/"


@pytest.mark.parametrize(
    "url",
    [
        "http://127.0.0.1/",
        "http://localhost/",
        "http://10.0.0.5/",
        "http://192.168.1.1/",
        "http://169.254.169.254/latest/meta-data/",
        "http://[::1]/",
        "http://[::ffff:127.0.0.1]/",
        "http://[64:ff9b::7f00:1]/",
        "http://2130706433/",
        "http://8.8.8.8:6379/",
        "http://user:pass@8.8.8.8/",
        "file:///etc/passwd",
    ],
)
def test_unsafe_addresses_are_refused(url):
    with pytest.raises(fetcher.BlockedAddress):
        fetcher.resolve(url)


def test_redirect_to_an_internal_address_is_refused():
    real = fetcher._request

    def fake(url, method, deadline):
        if "8.8.8.8" in url:
            from email.message import Message

            headers = Message()
            headers["Location"] = "http://127.0.0.1/admin/"
            return 302, headers, ""
        return real(url, method, deadline)

    with patch.object(fetcher, "_request", fake), pytest.raises(fetcher.BlockedAddress):
        fetcher.fetch("http://8.8.8.8/")


HOME = (
    b"<html><head><title>Alpha</title></head><body><p>" + b"Welcome to Alpha. " * 30 + b"</p>"
    b'<a href="/missing">Old page</a><a href="/contact">Contact</a></body></html>'
)


class Site(BaseHTTPRequestHandler):
    def do_HEAD(self):
        self._reply(body=False)

    def do_GET(self):
        self._reply(body=True)

    def _reply(self, body):
        pages = {"/": HOME, "/contact": b'<a href="mailto:info@alpha.example">Email</a>'}
        content = pages.get(self.path)
        self.send_response(200 if content else 404)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        if body and content:
            self.wfile.write(content)

    def log_message(self, *args):
        pass


@pytest.fixture
def local_site():
    """A real HTTP server. The address check is bypassed only inside this test."""
    server = ThreadingHTTPServer(("127.0.0.1", 0), Site)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    with (
        patch.object(fetcher, "is_public", return_value=True),
        patch.dict(fetcher.PORTS, {"http": server.server_port}),
    ):
        yield f"http://127.0.0.1:{server.server_port}/"
    server.shutdown()


def outcomes(findings):
    return {f["check"]: f["outcome"] for f in findings}


def test_checks_against_a_real_server(local_site):
    findings, facts = analysis.audit(local_site)
    assert outcomes(findings) == {
        "loads": "pass",
        "https": "fail",
        "title": "pass",
        "meta_description": "fail",
        "mobile_viewport": "fail",
        "contact": "pass",
        "broken_links": "fail",
    }
    assert facts["pages_checked"] == 3


def test_blocked_bot_check_is_unknown_not_failed():
    page = fetcher.Page("https://alpha.pk/", 403, "text/html", "")
    with patch.object(analysis, "fetch", return_value=page):
        findings, _ = analysis.audit("https://alpha.pk")
    assert outcomes(findings) == {"loads": "unknown"}


def start(client, lead, callbacks):
    with patch("apps.website_audit.api.run_audit.delay", side_effect=run_audit):
        with callbacks(execute=True):
            return client.post(AUDITS, {"lead": lead}, format="json")


@pytest.mark.django_db
def test_audit_records_evidence_and_matches(django_capture_on_commit_callbacks):
    _, boss = make("boss@example.com", *ALL, "website_audit.run")
    lead = new_lead(boss).json()["id"]
    response = start(boss, lead, django_capture_on_commit_callbacks)
    assert response.status_code == 201, response.json()
    result = boss.get(f"{AUDITS}{response.json()['id']}/").json()
    assert result["status"] == "completed"
    assert result["matches"][0]["service_name"] == "Web Development"
    assert result["matches"][0]["reasons"]
    assert LeadEvidence.objects.filter(evidence_type="website_audit.no_website").count() == 1
    run_audit(result["id"])  # a repeated delivery changes nothing
    assert LeadEvidence.objects.count() == 1
    again = start(boss, lead, django_capture_on_commit_callbacks)
    assert again.status_code == 400
    assert boss.get(f"{AUDITS}?lead={lead}").json()["count"] == 1
    assert boss.get(f"{AUDITS}?lead=nonsense").status_code == 400


@pytest.mark.django_db
def test_audit_access_is_limited(django_capture_on_commit_callbacks):
    _, boss = make("boss@example.com", *ALL, "website_audit.run")
    _, viewer = make("viewer@example.com", "leads.view")
    _, rep = make("rep@example.com", "leads.view", "website_audit.run")
    lead = new_lead(boss).json()["id"]
    audit = start(boss, lead, django_capture_on_commit_callbacks).json()["id"]
    assert viewer.post(AUDITS, {"lead": lead}, format="json").status_code == 403
    assert rep.post(AUDITS, {"lead": lead}, format="json").status_code == 400
    assert rep.get(f"{AUDITS}{audit}/").status_code == 404
    assert WebsiteAudit.objects.count() == 1


def test_refused_address_is_not_reported_as_a_broken_site():
    findings, _ = analysis.audit("http://127.0.0.1")
    assert outcomes(findings) == {"loads": "unknown"}
