"""Profile: preferences, facts (confirm/edit/remove), CV upload -> text -> redaction -> LLM facts."""

from __future__ import annotations

import hashlib
import unicodedata
from pathlib import Path

from fastapi import UploadFile
from sqlalchemy import delete, select
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from ai.embedding_cache import embed_cached
from ai.embeddings import embed_key, get_embedder
from backend.app.auth import user_out
from backend.app.config import get_settings
from backend.app.errors import AppError
from backend.app.models import CVDocument, Fact, FactEmbedding, Match, Posting, User
from backend.app.observability import log_event, timed
from backend.app.schemas import (
    MAX_EVIDENCE_QUOTE_CHARS,
    CVDocumentOut,
    CVUploadOut,
    FactCreate,
    FactOut,
    FactPatch,
    PreferencesOut,
    ProfileOut,
    ProfilePut,
    RedactPreviewOut,
    RedactSegment,
)
from backend.app.services import ranking
from backend.app.services.documents import read_docx_lines, read_pdf
from backend.app.services.fact_dates import fill_missing
from backend.app.services.fact_order import count_match_uses, sort_facts
from backend.app.services.jobs import get_preferences, rescore_user

PDF_MIME = "application/pdf"
DOCX_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
ALLOWED = {".pdf": PDF_MIME, ".docx": DOCX_MIME}


def user_job_requirements(session: Session, user: User) -> list[dict | None]:
    """Requirements of the active jobs this user has been scored against (only this user's matches)."""
    return list(session.scalars(
        select(Posting.requirements).join(Match, Match.posting_id == Posting.id)
        .where(Match.user_id == user.id, Posting.status == "active")))


def get_profile(session: Session, user: User) -> ProfileOut:
    prefs = get_preferences(session, user)
    facts = session.scalars(select(Fact).where(Fact.user_id == user.id)).all()
    # Most important first (services/fact_order.py); the page groups them by kind in the same order.
    uses = count_match_uses(facts, user_job_requirements(session, user))
    facts = sort_facts(facts, uses)
    docs = session.scalars(select(CVDocument).where(CVDocument.user_id == user.id)
                           .order_by(CVDocument.uploaded_at.desc())).all()
    session.commit()
    return ProfileOut(user=user_out(user),
 preferences=PreferencesOut.model_validate(prefs),
                      facts=[FactOut.model_validate(f).model_copy(update={"match_uses": uses.get(f.id, 0)})
                             for f in facts],
                      cv_documents=[CVDocumentOut.model_validate(d) for d in docs])


def update_profile(session: Session, user: User, body: ProfilePut) -> ProfileOut:
    changed: list[str] = []
    if body.preferences is not None:
        prefs = get_preferences(session, user)
        values = body.preferences.model_dump()
        if values["fit_focus"] is None:  # left out by an older client: keep the saved choice
            values.pop("fit_focus")
        # degree_strictness changes only when sent, so a form that doesn't show it can't reset "aim_high".
        if "degree_strictness" not in body.preferences.model_fields_set:
            values.pop("degree_strictness")
        if "rank_mode" not in body.preferences.model_fields_set:  # same rule: the wizard never resets it
            values.pop("rank_mode")
        for key in ("open_to_relocate", "relocate_to"):  # an older client that doesn't send them keeps them
            if key not in body.preferences.model_fields_set:
                values.pop(key)
        changed = sorted(k for k, v in values.items() if getattr(prefs, k) != v)
        for key, value in values.items():
            setattr(prefs, key, value)
    for f in body.new_facts:  # same date rule as an edit (patch_fact), checked before anything is saved
        _check_fact_dates(f.start_date, f.end_date, f.valid_until)
    add_or_update_facts(session, user, body.new_facts)
    session.commit()
    # Never rescore here: ranking runs in the background (services/ranking.py) and the Radar fills in as it goes.
    # With BACKGROUND_RANKING off (tests, scripts) the work is done now, as before, so the next read finds it cached.
    if get_settings().BACKGROUND_RANKING:
        ranking.save_done(user.id)
    else:
        rescore_user(session, user)
        session.commit()
    # Which preferences changed (names only, never the values) and how many facts were added.
    log_event("profile.update", changed_fields=changed, new_facts_count=len(body.new_facts))
    return get_profile(session, user)


def add_or_update_facts(session: Session, user: User, facts: list[FactCreate]) -> None:
    """Hand-typed facts (Profile > Add a fact, or an answer from a job's "Needs your answer"). A fact the user
    already has (same kind and value, any case) is updated and confirmed instead of added twice, so answering
    the same question on two jobs, or giving a language a level, never leaves duplicates."""
    # PostgreSQL: a second request for the same user waits here until the first commits, then sees its facts.
    session.execute(select(User.id).where(User.id == user.id).with_for_update())
    existing = {_fact_key(f.kind, f.value): f
                for f in session.scalars(select(Fact).where(Fact.user_id == user.id))}
    new, keys = [], set()
    for f in facts:
        key = _fact_key(f.kind, f.value)
        old = existing.get(key)
        if old is None:
            if key not in keys:  # the same fact twice in one request is added once
                new.append(f)
            keys.add(key)
            continue
        changes = {k: v for k, v in f.model_dump(exclude_unset=True).items() if v is not None and k != "value"}
        _check_fact_dates(changes.get("start_date", old.start_date), changes.get("end_date", old.end_date),
                          changes.get("valid_until", old.valid_until))
        for key, value in changes.items():
            setattr(old, key, value)
        old.confirmed = True
        session.flush()
        embed_fact(session, old)
    create_facts(session, user, new, source="user", confirmed=True)
    drop_duplicate_facts(session, user, keys)


def _fact_key(kind: str, value: str) -> tuple[str, str]:
    return kind, value.strip().lower()


def drop_duplicate_facts(session: Session, user: User, keys: set[tuple[str, str]]) -> int:
    """Keep the oldest fact for each (kind, value) in `keys` and delete the copies; returns how many were deleted.

    Two requests that add the same fact at once (a double click on "Yes, I hold it") both read "not there yet" and
    both insert. On SQLite the second insert waits for the first commit, so this check, run in the second
    request's transaction after its insert, sees both rows and deletes its own copy; on PostgreSQL the row lock
    in add_or_update_facts makes the second request update instead. Either way a repeat is a no-op."""
    if not keys:
        return 0
    seen: set[tuple[str, str]] = set()
    copies = []
    for fact in session.scalars(select(Fact).where(Fact.user_id == user.id).order_by(Fact.id)):
        key = _fact_key(fact.kind, fact.value)
        if key in keys and key in seen:
            copies.append(fact)
        seen.add(key)
    for fact in copies:
        session.execute(delete(FactEmbedding).where(FactEmbedding.fact_id == fact.id))
        session.delete(fact)
    session.flush()
    return len(copies)


def embed_fact(session: Session, fact: Fact) -> None:
    """Store/refresh the fact embedding (used by maxsim). Only confirmed, non-blank facts are embedded."""
    session.execute(delete(FactEmbedding).where(FactEmbedding.fact_id == fact.id))
    if fact.confirmed and (fact.value or "").strip():
        embedder = get_embedder()
        vec = embed_cached(session, [fact.value], embedder)[0]
        model, dim = embed_key(embedder)
        session.add(FactEmbedding(fact_id=fact.id, user_id=fact.user_id, embedding=vec, embed_model=model,
                                  embed_dim=dim))


def _own_fact(session: Session, user: User, fact_id: int) -> Fact:
    fact = session.get(Fact, fact_id)
    if fact is None or fact.user_id != user.id:  # 404, not 403: never confirm another user's ids exist
        raise AppError(404, "not_found", "Fact not found.")
    return fact


# Fact columns that can't be empty: a patch may leave them out, but not send them as null.
REQUIRED_FACT_FIELDS = ("kind", "value", "confirmed")


def _check_fact_dates(start, end, valid_until) -> None:
    """Dates must make sense: an end or an expiry cannot come before the start (checked on the saved + new values)."""
    if start and end and end < start:
        log_event("fact.invalid_dates", level="warning", fields=["start_date", "end_date"])  # names, never dates
        raise AppError(422, "invalid_dates", "The end date is before the start date.")
    if start and valid_until and valid_until < start:
        log_event("fact.invalid_dates", level="warning", fields=["start_date", "valid_until"])
        raise AppError(422, "invalid_dates", "The expiry date is before the start date.")


def patch_fact(session: Session, user: User, fact_id: int, body: FactPatch) -> FactOut:
    fact = _own_fact(session, user, fact_id)
    changes = body.model_dump(exclude_unset=True)
    nulls = [k for k in REQUIRED_FACT_FIELDS if k in changes and changes[k] is None]
    if nulls:
        raise AppError(422, "validation_error", f"{nulls[0]} can't be empty; leave it out to keep it.")
    _check_fact_dates(changes.get("start_date", fact.start_date), changes.get("end_date", fact.end_date),
                      changes.get("valid_until", fact.valid_until))
    for key, value in changes.items():
        setattr(fact, key, value)
    session.flush()
    embed_fact(session, fact)
    session.commit()
    log_event("fact.update", fact_id=fact.id, fact_kind=fact.kind, changed_fields=sorted(changes),
              confirmed=fact.confirmed)
    return FactOut.model_validate(fact)


def delete_fact(session: Session, user: User, fact_id: int) -> None:
    fact = _own_fact(session, user, fact_id)
    kind = fact.kind
    session.delete(fact)
    session.commit()
    log_event("fact.delete", fact_id=fact_id, fact_kind=kind)


def create_facts(session: Session, user: User, facts: list[FactCreate], source: str = "user",
                 confirmed: bool = True) -> list[Fact]:
    rows = []
    for f in facts:
        # Dates the quote states ("Jun 2021 - Present") fill the empty date fields; given dates win.
        fields = fill_missing(f.model_dump(), f.kind)
        fact = Fact(user_id=user.id, source=source, confirmed=confirmed, **fields)
        session.add(fact)
        session.flush()
        embed_fact(session, fact)
        rows.append(fact)
    return rows


# ------------------------------------------------------------------ CV upload
def clean_text(text: str) -> str:
    """Make parser output safe to store, return as JSON and redact. Real PDFs give odd characters: a lone
    surrogate (half of an emoji) breaks JSON and UTF-8 encoding (a 500), NUL is refused by PostgreSQL,
    icon-font glyphs (private use area, e.g. a phone icon before the number) glue onto words, and ligatures
    such as "ﬁ" hide words from headings and skills. NFKC turns ligatures and full-width letters into plain
    ones; icons and control characters become a space (a NUL often stands for an unmapped space or dash, so
    dropping it would glue "2019 2020" into one long number); lone surrogates are dropped; newlines and tabs
    stay."""
    text = unicodedata.normalize("NFKC", text.replace("\r\n", "\n").replace("\r", "\n").replace("\f", "\n"))
    out = []
    for ch in text:
        kind = unicodedata.category(ch)
        if ch in "\n\t":
            out.append(ch)
        elif kind in {"Co", "Cc"}:
            out.append(" ")
        elif kind != "Cs":
            out.append(ch)
    return "".join(out)


def extract_text(data: bytes, ext: str) -> tuple[str, int]:
    """(text, pages), with the text passed through clean_text. Raises AppError for unreadable or oversized
    documents."""
    if ext == ".pdf":
        text, pages = read_pdf(data, "The CV", "We couldn't read that PDF.")
        return clean_text(text), pages
    text = clean_text("\n".join(read_docx_lines(data, "We couldn't read that DOCX file.")))
    # A DOCX has no pages, only an estimate (3,000 characters a page). Its length is judged by characters alone:
    # read_cv_file refuses more than MAX_CV_CHARS with cv_too_long, the same answer as a long PDF gets
    # (QA review 2026-12-07: a 60,000-character DOCX got "longer than 20 pages" instead).
    return text, max(1, len(text) // 3000)


async def read_cv_file(file: UploadFile) -> tuple[bytes, str, str]:
    """(data, ext, text) of an uploaded CV after every check: type, size, empty, magic bytes, pages, no text,
    too long. Shared by the upload and the redact preview, so the preview shows exactly what the upload sends."""
    # Logged: type, size, pages, characters, or the refusal code. Never the file name (it often holds the
    # person's name) and never the text.
    ext = Path(file.filename or "").suffix.lower()
    with timed("cv.read", file_type=ext.lstrip(".") or "none") as log:
        data, text, pages = await _read_cv_file(file, ext, log)
        log.update(size_bytes=len(data), pages=pages, text_chars=len(text))
    return data, ext, text


async def _read_cv_file(file: UploadFile, ext: str, log: dict) -> tuple[bytes, str, int]:
    s = get_settings()
    if ext not in ALLOWED:
        raise AppError(415, "unsupported_type", "Upload a PDF or DOCX file.")
    data = await file.read(s.MAX_CV_UPLOAD_BYTES + 1)
    log["size_bytes"] = len(data)
    if not data:
        raise AppError(400, "empty_file", "The file is empty.")
    if len(data) > s.MAX_CV_UPLOAD_BYTES:
        raise AppError(413, "file_too_large", f"The limit is {s.MAX_CV_UPLOAD_BYTES // (1024 * 1024)} MiB.")
    magic_ok = data.startswith(b"%PDF") if ext == ".pdf" else data.startswith(b"PK")
    if not magic_ok:
        raise AppError(415, "unsupported_type", "The file content doesn't match its extension.")
    # PDF/DOCX parsing is CPU work: off the event loop.
    text, pages = await run_in_threadpool(extract_text, data, ext)
    log.update(pages=pages, text_chars=len(text))
    if not text.strip():
        raise AppError(422, "no_text", "We found no text. Is it a scanned image? Try a text-based PDF or DOCX.")
    # The model reads at most MAX_CV_CHARS. Refuse a longer CV instead of cutting it without telling the user.
    from ai.extract import MAX_CV_CHARS

    if len(text) > MAX_CV_CHARS:
        raise AppError(422, "cv_too_long",
                       f"This CV has {len(text)} characters; the most we can read is {MAX_CV_CHARS}. "
                       "Shorten it and upload it again.")
    return data, text, pages


def redact_preview(text: str) -> RedactPreviewOut:
    """The CV text exactly as the model would get it. Stores nothing, calls no model, logs only the counts."""
    from ai.redact import redact, redaction_segments

    redacted, counts = redact(text)
    segments = redaction_segments(text, redacted)
    # counts per category and whether the pieces lined up, never the text
    log_event("cv.redact_preview", redaction_counts=counts, segments_ok=segments is not None)
    return RedactPreviewOut(text=redacted, counts=counts,
                            segments=[RedactSegment(text=t, tag=g) for t, g in segments] if segments else None)


def _save_cv_facts(session: Session, user: User, new: list[FactCreate]) -> list[Fact]:
    rows = create_facts(session, user, new, source="cv", confirmed=False)  # embeds each fact
    session.commit()
    return rows


async def upload_cv(session: Session, user: User, file: UploadFile) -> CVUploadOut:
    """Validate (type, size, empty, pages), store, extract text, redact, extract facts (unconfirmed).

    Logged as cv.upload: size, type, characters, redaction counts per category, facts found and new, time."""
    from ai.extract import extract_facts

    s = get_settings()
    data, ext, text = await read_cv_file(file)
    with timed("cv.upload", file_type=ext.lstrip("."), size_bytes=len(data), text_chars=len(text)) as log:
        sha = hashlib.sha256(data).hexdigest()
        folder = s.path(s.FILE_STORE_DIR) / str(user.id)
        folder.mkdir(parents=True, exist_ok=True)
        stored = folder / f"{sha}{ext}"
        stored.write_bytes(data)
        doc = CVDocument(user_id=user.id, filename=Path(file.filename or "cv").name[:255], mime=ALLOWED[ext],
                         sha256=sha, size_bytes=len(data), stored_path=str(stored), text_chars=len(text))
        session.add(doc)
        session.flush()
        # The LLM call and embeddings block: run them in the threadpool. The request's own session is passed in and
        # used by one thread at a time (this coroutine awaits it), never shared concurrently.
        drafts, redactions = await run_in_threadpool(extract_facts, text, session=session)
        log.update(document_id=doc.id, redaction_counts=redactions, facts_found_count=len(drafts))
        existing = {(f.kind, f.value.lower()) for f in session.scalars(select(Fact).where(Fact.user_id == user.id))}
        # The model's drafts meet the API's own limits: a blank value is skipped, a long quote is cut to the limit.
        new = [FactCreate(kind=d.kind, value=d.value, level=d.level, years=d.years,
                          evidence_quote=d.evidence_quote[:MAX_EVIDENCE_QUOTE_CHARS] if d.evidence_quote else None)
               for d in drafts if d.value.strip() and (d.kind, d.value.lower()) not in existing]
        rows = await run_in_threadpool(_save_cv_facts, session, user, new)
        log["facts_new_count"] = len(rows)
    return CVUploadOut(document=CVDocumentOut.model_validate(doc), facts=[FactOut.model_validate(f) for f in rows],
                       redactions=redactions)
