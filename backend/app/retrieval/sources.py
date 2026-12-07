"""The citable-source allowlist (arch 9.1): the single source of truth for what may be cited.

`is_allowed(url)` needs an EXACT match to a listed source URL (an optional `#page=N` suffix is ignored).
Domains are only a sanity check when entries are added. Portal or home pages are rejected at load time.
"""

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

import yaml
from pydantic import BaseModel, ConfigDict, field_validator

DEFAULT_PATH = Path(__file__).resolve().parents[2] / "config" / "sources.yaml"
_PAGE = re.compile(r"#page=\d+$")
_PORTAL_PATHS = {"", "/", "/help", "/downloads"}


class Scheme(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str
    amfi_scheme_codes: dict[str, int] = {}
    aliases: list[str] = []


class SourceEntry(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str
    url: str
    title: str
    publisher: Literal["AMC", "AMFI", "SEBI", "GROWW"]
    kind: Literal["corpus", "educational"]
    scheme: str | None = None
    topics: list[str] = []
    format: Literal["html", "html_snapshot", "pdf", "pdf_snapshot", "nav_txt"] = "html"
    refresh_mode: Literal["auto", "manual"] = "auto"
    volatility: Literal["stable", "volatile", "mixed"] = "stable"
    m1_status: Literal["confirmed", "to_confirm"] = "to_confirm"
    verified: dict[str, str] | None = None

    @field_validator("url")
    @classmethod
    def _not_a_portal(cls, v: str) -> str:
        if _PAGE.search(v):
            raise ValueError("source URLs are stored without #page=N")
        parts = urlsplit(v)
        if parts.scheme not in {"http", "https"} or not parts.netloc:
            raise ValueError("source URL must be absolute http(s)")
        if parts.path.rstrip("/") in _PORTAL_PATHS and not parts.query:
            raise ValueError("portal or home pages are not citable documents")
        return v


class SourcesConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    allowed_domains: list[str]
    schemes: list[Scheme] = []
    sources: list[SourceEntry] = []


def _host_ok(url: str, domains: list[str]) -> bool:
    host = (urlsplit(url).hostname or "").lower()
    return any(host == d or host.endswith("." + d) for d in domains)


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", s.lower()).strip()


@dataclass
class Allowlist:
    config: SourcesConfig
    _urls: dict[str, SourceEntry] = field(init=False, default_factory=dict)
    _schemes: dict[str, str] = field(init=False, default_factory=dict)

    def __post_init__(self) -> None:
        for s in self.config.sources:
            if not _host_ok(s.url, self.config.allowed_domains):
                raise ValueError(f"source {s.id}: domain not in allowed_domains")
            if s.url in self._urls:
                raise ValueError(f"duplicate source URL for {s.id}")
            self._urls[s.url] = s
        for sch in self.config.schemes:
            for name in [sch.name, *sch.aliases]:
                self._schemes[_norm(name)] = sch.name

    def lookup(self, url: str) -> SourceEntry | None:
        return self._urls.get(_PAGE.sub("", url))

    def is_allowed(self, url: str) -> bool:
        return self.lookup(url) is not None

    def educational_link(self, topic: str | None = None) -> str | None:
        """A Groww/AMFI/SEBI educational page for refusal templates; topic match first, then any."""
        edu = [s for s in self.config.sources if s.kind == "educational"]
        for s in edu:
            if topic and topic in s.topics:
                return s.url
        return edu[0].url if edu else None

    def canonical_scheme(self, name_or_alias: str) -> str | None:
        return self._schemes.get(_norm(name_or_alias))


def load_allowlist(path: Path | str | None = None) -> Allowlist:
    raw = yaml.safe_load(Path(path or DEFAULT_PATH).read_text(encoding="utf-8"))
    return Allowlist(SourcesConfig.model_validate(raw))


_PUBLISHER_BY_HOST = (
    ("sebi.gov.in", "SEBI"),
    ("amfiindia.com", "AMFI"),
    ("mutualfundssahihai.com", "AMFI"),
    ("groww.in", "GROWW"),
)


def allowlist_from_corpus(urls_titles: dict[str, str], *, strict: bool = False) -> Allowlist:
    """DEV-ONLY allowlist from the tier-1 (official) corpus URLs, until the owner supplies the M1 list (sources.yaml).

    Entries are marked `m1_status: to_confirm`, so `load_corpus` would skip them. Invalid or portal URLs are skipped
    (or raise with strict=True). Tier 2/3 URLs must never be passed in: they are not citable.
    """
    entries: list[SourceEntry] = []
    domains: set[str] = set()
    for i, (url, title) in enumerate(sorted(urls_titles.items())):
        host = (urlsplit(url).hostname or "").lower().removeprefix("www.")
        publisher = next((p for h, p in _PUBLISHER_BY_HOST if host == h or host.endswith("." + h)), "AMC")
        try:
            entries.append(
                SourceEntry(
                    id=f"dev-{i}", url=url, title=title[:200] or url, publisher=publisher,  # type: ignore[arg-type]
                    kind="educational" if not url.lower().endswith(".pdf") else "corpus",
                    format="pdf" if url.lower().endswith(".pdf") else "html",
                )
            )  # fmt: skip
        except ValueError:
            if strict:
                raise
            continue
        domains.add(host)
    return Allowlist(SourcesConfig(allowed_domains=sorted(domains), sources=entries))
