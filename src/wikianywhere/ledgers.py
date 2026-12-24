"""Merge source and claim records into the vault's provenance ledgers."""

import hashlib
import json
import re
from collections.abc import Callable, Mapping, Sequence
from datetime import datetime, timedelta
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

SOURCE_LEDGER = "wiki/meta/ledgers/source-ledger.json"
CLAIM_LEDGER = "wiki/meta/ledgers/claim-ledger.json"
DEFAULT_REFRESH_DAYS = 365


SourceIdentity = tuple[str, str, str | None]


class LedgerError(ValueError):
    """A record refers to something that doesn't exist."""


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class SourceInput(_Model):
    """Where knowledge came from. The server adds its ID, hash and dates."""

    title: str = Field(min_length=1)
    kind: Literal["file", "url", "manual"]
    locator: str = Field(
        min_length=1, description="A vault path for a file, or an https:// address for a url"
    )
    content_kind: Literal[
        "document",
        "webpage",
        "dataset",
        "image",
        "audio",
        "video",
        "code",
        "conversation",
        "synthetic",
        "other",
    ]
    authority: Literal["official", "primary", "secondary", "community", "synthetic", "unknown"]
    pages: list[str] = Field(default_factory=list, description="Wiki pages that use this source")
    review_status: Literal["unreviewed", "active", "superseded", "rejected"] = "active"
    refresh_after_days: int = Field(
        default=DEFAULT_REFRESH_DAYS, ge=1, description="Days until the source counts as stale"
    )
    independence_key: str | None = Field(
        default=None, description="Sources with the same key don't corroborate each other"
    )


class Evidence(_Model):
    """How one source relates to a claim."""

    source: str = Field(description="The source's locator, or its src- ID")
    relation: Literal["supports", "contradicts", "context"]
    locator: str | None = Field(default=None, description="Where in the source, such as a heading")


class ClaimInput(_Model):
    """One statement that could be proved wrong, and the evidence for it."""

    text: str = Field(min_length=1)
    path: str = Field(description="The wiki page that states the claim")
    anchor: str | None = Field(default=None, description="A heading or ^block on that page")
    assessment: Literal["accepted", "provisional", "contested", "unsupported", "deprecated"]
    confidence: Literal["high", "medium", "low", "unknown"]
    risk: Literal["normal", "high"] = "normal"
    evidence: list[Evidence] = Field(default_factory=list)
    notes: str | None = None


def merge_sources(
    ledger_text: str,
    inputs: Sequence[SourceInput],
    now: datetime,
    hash_of: Callable[[str], str | None],
    identify: Callable[[Sequence[SourceIdentity]], list[str]],
) -> tuple[str, dict[str, str]]:
    """Add `inputs` to the ledger. Return it with a map from locator to source ID.

    `hash_of` gives a file's SHA-256 after the change, or None if it won't exist.
    """
    ledger = json.loads(ledger_text)
    records: dict[str, Any] = ledger["sources"]
    today = now.date()
    identities = [_identity(source, hash_of) for source in inputs]
    source_ids = identify(identities)
    for source, (_, _, digest), source_id in zip(inputs, identities, source_ids, strict=True):
        previous = records.get(source_id, {})
        records[source_id] = {
            **previous,
            "title": source.title,
            "origin": {"kind": source.kind, "locator": source.locator},
            "content_kind": source.content_kind,
            "content_sha256": digest,
            "authority": source.authority,
            "review_status": source.review_status,
            "ingested_at": previous.get("ingested_at") or today.isoformat(),
            "retrieved_at": today.isoformat(),
            "refresh_due": (today + timedelta(days=source.refresh_after_days)).isoformat(),
            "independence_key": source.independence_key,
            "pages": sorted({*previous.get("pages", []), *source.pages}),
        }
    # Later records win, so a locator resolves to its most recent version.
    by_date = sorted(records.items(), key=lambda item: str(item[1].get("retrieved_at") or ""))
    ids = {record["origin"]["locator"]: source_id for source_id, record in by_date}
    return _render(ledger, changed=bool(inputs), now=now), ids


def merge_claims(
    ledger_text: str, inputs: Sequence[ClaimInput], now: datetime, source_ids: Mapping[str, str]
) -> str:
    """Add `inputs` to the ledger, resolving each source to its ID."""
    ledger = json.loads(ledger_text)
    known = set(source_ids.values())
    for claim in inputs:
        evidence = []
        for item in claim.evidence:
            source_id = item.source if item.source in known else source_ids.get(item.source)
            if source_id is None:
                raise LedgerError(f"no recorded source {item.source}: add it to sources")
            evidence.append(
                {"source_id": source_id, "relation": item.relation, "locator": item.locator}
            )
        ledger["claims"][_claim_id(claim)] = {
            "text": claim.text,
            "location": {"path": claim.path, "anchor": claim.anchor},
            "assessment": claim.assessment,
            "confidence": claim.confidence,
            "risk": claim.risk,
            "evidence": evidence,
            "reviewed_at": now.date().isoformat(),
            "notes": claim.notes,
        }
    return _render(ledger, changed=bool(inputs), now=now)


def _identity(source: SourceInput, hash_of: Callable[[str], str | None]) -> SourceIdentity:
    digest = hash_of(source.locator) if source.kind == "file" else None
    if source.kind == "file" and digest is None:
        raise LedgerError(f"source file {source.locator} does not exist")
    return source.kind, source.locator, digest


def _render(ledger: dict[str, Any], *, changed: bool, now: datetime) -> str:
    if changed:
        ledger["generated_at"] = now.strftime("%Y-%m-%dT%H:%M:%SZ")
    return json.dumps(ledger, indent=2, sort_keys=True, ensure_ascii=False) + "\n"


def _claim_id(claim: ClaimInput) -> str:
    identity = f"{claim.path}\0{re.sub(r'\s+', ' ', claim.text).strip().casefold()}"
    return f"clm-{hashlib.sha256(identity.encode()).hexdigest()[:20]}"
