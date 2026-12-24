"""Deterministic checks on a website's HTML. JavaScript is not executed."""

from html.parser import HTMLParser
from urllib.parse import urldefrag, urljoin, urlsplit

from apps.leads import normalize

from .fetcher import BlockedAddress, FetchError, fetch

MAX_LINKS = 10
SKIPPED_FILES = (".jpg", ".jpeg", ".png", ".gif", ".webp", ".pdf", ".zip", ".mp4", ".svg")


class PageParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.title = self.description = self.generator = ""
        self.viewport = False
        self.links = []
        self.scripts = 0
        self.text_length = 0
        self.contact_form = False
        self._inside = None

    def handle_starttag(self, tag, attrs):
        a = {k: (v or "") for k, v in attrs}
        if tag in ("title", "script", "style"):
            self._inside = tag
            self.scripts += tag == "script"
        elif tag == "meta":
            name = a.get("name", "").lower()
            if name == "description":
                self.description = a.get("content", "").strip()
            elif name == "viewport":
                self.viewport = "width" in a.get("content", "").lower()
            elif name == "generator":
                self.generator = a.get("content", "")
        elif tag == "a" and a.get("href"):
            self.links.append(a["href"].strip())
        elif tag == "textarea" or (
            tag == "input" and a.get("type", "").lower() in ("email", "tel")
        ):
            self.contact_form = True

    def handle_endtag(self, tag):
        if tag == self._inside:
            self._inside = None

    def handle_data(self, data):
        if self._inside == "title":
            self.title += data.strip()
        elif self._inside is None:
            self.text_length += len(data.strip())


def parse(text):
    parser = PageParser()
    parser.feed(text)
    parser.close()
    return parser


def finding(check, outcome, detail, url):
    return {"check": check, "outcome": outcome, "detail": detail, "page_url": url[:500]}


def has_contact(page):
    direct = ("mailto:", "tel:", "https://wa.me/", "https://api.whatsapp.com/")
    return page.contact_form or any(link.lower().startswith(direct) for link in page.links)


def internal_links(page, base):
    host = normalize.domain(base)
    links = []
    for href in page.links:
        try:
            url = urldefrag(urljoin(base, href)).url
            parts = urlsplit(url)
        except ValueError:
            continue
        if parts.scheme not in ("http", "https") or normalize.domain(url) != host:
            continue
        if url.rstrip("/") == base.rstrip("/") or parts.path.lower().endswith(SKIPPED_FILES):
            continue
        if url not in links:
            links.append(url)
    # Contact pages first, so they are always among the pages checked.
    return sorted(links, key=lambda u: "contact" not in u.lower())


def _homepage(url):
    """Return (page, https_worked). Falls back to http when https cannot connect."""
    if "://" not in url:
        url = f"https://{url}"
    try:
        page = fetch(url)
    except FetchError:
        if not url.lower().startswith("https://"):
            raise
        page = fetch("http://" + url[8:])
    return page, page.url.startswith("https://")


def audit(url):
    """Return (findings, facts) for one website."""
    facts = {"final_url": "", "pages_checked": 0, "wordpress": False}
    try:
        home, secure = _homepage(url)
    except BlockedAddress as error:
        return [finding("loads", "unknown", str(error), url)], facts
    except FetchError as error:
        return [finding("loads", "fail", str(error), url)], facts
    facts.update(final_url=home.url[:500], pages_checked=1)
    if home.status in (401, 403, 429, 503):
        detail = f"The site refused the automated check (HTTP {home.status}). Check it manually."
        return [finding("loads", "unknown", detail, home.url)], facts
    if home.status >= 400:
        return [finding("loads", "fail", f"HTTP {home.status}.", home.url)], facts
    findings = [finding("loads", "pass", f"HTTP {home.status}.", home.url)]
    findings.append(
        finding("https", "pass", "Served over HTTPS.", home.url)
        if secure
        else finding("https", "fail", "The page was not served over HTTPS.", home.url)
    )
    if home.content_type != "text/html":
        findings.append(finding("content", "unknown", "The page is not HTML.", home.url))
        return findings, facts

    page = parse(home.text)
    facts["wordpress"] = "wordpress" in page.generator.lower() or "/wp-content/" in home.text
    # Very little text plus scripts means the content is probably built by JavaScript.
    script_built = page.text_length < 200 and page.scripts > 0

    for check, present, label in (
        ("title", page.title, "page title"),
        ("meta_description", page.description, "meta description"),
        ("mobile_viewport", page.viewport, "mobile viewport setting"),
    ):
        outcome = "pass" if present else "fail"
        detail = f"Found a {label}." if present else f"No {label} in the page's HTML."
        findings.append(finding(check, outcome, detail, home.url))

    links = internal_links(page, home.url)[:MAX_LINKS]
    broken, unchecked, contact = [], 0, has_contact(page)
    for link in links:
        wants_body = not contact and "contact" in link.lower()
        try:
            result = fetch(link, "GET" if wants_body else "HEAD")
            if result.status in (405, 501):
                result = fetch(link)
        except FetchError:
            unchecked += 1
            continue
        facts["pages_checked"] += 1
        if result.status in (404, 410) or result.status in (500, 502):
            broken.append(f"{link} (HTTP {result.status})")
        elif result.status >= 400:
            unchecked += 1
        elif wants_body:
            contact = has_contact(parse(result.text))

    if contact:
        findings.append(finding("contact", "pass", "Found a contact option.", home.url))
    elif script_built:
        detail = "Content appears to need JavaScript, so contact options could not be checked."
        findings.append(finding("contact", "unknown", detail, home.url))
    else:
        detail = "No contact form, email, phone or WhatsApp link found on the pages checked."
        findings.append(finding("contact", "fail", detail, home.url))

    if broken:
        findings.append(finding("broken_links", "fail", "; ".join(broken), home.url))
    elif links and unchecked < len(links):
        detail = f"No broken links among {len(links) - unchecked} checked."
        findings.append(finding("broken_links", "pass", detail, home.url))
    else:
        detail = "No internal links could be checked."
        findings.append(finding("broken_links", "unknown", detail, home.url))
    return findings, facts
