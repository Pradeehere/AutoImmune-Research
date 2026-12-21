"""The service's libraries: the published versions stay available, and the advisories that config/osv-scanner.toml calls
not applicable stay so (each needs a Spring feature the service must then not use)."""
import hashlib
import re
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
PUBLISHED_POM = "a5d914e4d3f6dfc8e484fe68b953d7f27ecc4b233520df5455eae000fb4266a5"
# advisory -> what the service would have to use to be affected
NEEDS = {
    "GHSA-pc63-qcmh-9cmg": r"XsltView|web\.servlet\.view|ViewResolver|ModelAndView|@Controller\b",
    "GHSA-j9f9-w8pj-32f8": r"SseEmitter|ResponseBodyEmitter|FragmentsRendering|text/event-stream|TEXT_EVENT_STREAM|WebFlux",
    "GHSA-549f-4rpc-3rw9": r"\bErrors\b|BindingResult|EscapedErrors|@ModelAttribute|@InitBinder|RequestContext\b",
}


def test_the_published_libraries_are_kept_unchanged():
    pom = (ROOT / "experiments" / "pilot-v1" / "pom.xml").read_bytes().replace(b"\r\n", b"\n")
    assert hashlib.sha256(pom).hexdigest() == PUBLISHED_POM


def test_every_ignored_advisory_has_a_reason_and_a_check():
    ignored = tomllib.loads((ROOT / "config" / "osv-scanner.toml").read_text(encoding="utf-8"))["IgnoredVulns"]
    assert {v["id"] for v in ignored} == set(NEEDS) and all(len(v["reason"]) > 40 for v in ignored)


@pytest.mark.parametrize("advisory", sorted(NEEDS))
def test_the_service_does_not_use_the_affected_feature(advisory):
    sources = list((ROOT / "app" / "src" / "main").rglob("*.java"))
    sources += list((ROOT / "faults").rglob("*.diff"))                       # a planted fault or a scripted patch neither
    assert len(sources) > 40
    for path in sources:
        text = path.read_text(encoding="utf-8")
        if path.suffix == ".diff":
            text = "\n".join(line for line in text.splitlines() if line.startswith("+"))
        assert not re.search(NEEDS[advisory], text), f"{path.name} uses a feature affected by {advisory}"


def test_the_service_has_no_view_library():
    pom = (ROOT / "app" / "pom.xml").read_text(encoding="utf-8")
    assert not re.search(r"thymeleaf|freemarker|mustache|groovy-templates|jsp|webflux", pom)
