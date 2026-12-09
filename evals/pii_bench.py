"""PII detection bench: which detector finds personal data in a CV best, before any big model sees the text?

    python -m evals.pii_bench --arm rules                       # ai.redact, no extra packages
    python -m evals.pii_bench --arm rules_llm                   # ai.redact with REDACT_SECOND_PASS=llm (Ollama)
    python -m evals.pii_bench --arm presidio_sm                 # needs presidio-analyzer + en_core_web_sm
    python -m evals.pii_bench --arm gliner_small                # needs gliner (+ torch, CPU)
    python -m evals.pii_bench --arm llm:qwen2.5:0.5b            # needs a local Ollama with that model
    python -m evals.pii_bench --report --union rules+gliner_small
    # X24: the second pass with another model / scope / device: rules_llm@<ollama model>/<cv|lines>/<gpu|cpu>
    python -m evals.pii_bench --arm rules_llm@qwen2.5:0.5b-instruct-q8_0/lines/cpu
    # production second pass on Bedrock (AWS_PROFILE set; spends tokens): rules_bedrock@<model id>@<region>
    python -m evals.pii_bench --arm rules_bedrock@ca.amazon.nova-lite-v1:0@ca-central-1
    python -m evals.pii_bench --arm spacy_person                # en_core_web_sm PERSON, filtered
    python -m evals.pii_bench --arm gazetteer                   # census name lists, path in X24_GAZETTEER_DIR
    (the spaCy and BERT arms need requirements-bench.txt, in a separate venv)
    python -m evals.pii_bench --export-bert DIR                 # dslim/bert-base-NER -> ONNX int8, once
    python -m evals.pii_bench --arm bert_onnx_int8              # that model, path in X24_BERT_DIR

Every arm reads the same synthetic set (evals/datasets/pii/cvs.jsonl, see its generator) and the 5 CVs of the
extraction set, and writes its predicted character spans to var/pii_bench/<arm>.json. `--report` scores every
saved arm (and the unions asked for) the same way and prints the tables. Arms whose packages are missing are
skipped with a message, so the rules arm and the scorer run anywhere.

Scoring, on character spans of the original text:
  a planted PII span is caught only if every letter and digit in it is covered by some prediction (a
  half-removed phone or a surname left behind is a leak); recall = caught / planted = 1 - leak rate;
  a must-keep span (skill, city, company, title, credential, date, school) is damaged if any of its letters or
  digits is covered; precision = predicted spans touching a planted PII span / all predicted spans.
"""

from __future__ import annotations

import argparse
import json
import math
import re
import resource
import statistics
import sys
import time
from difflib import SequenceMatcher
from pathlib import Path

from ai.redact import SECOND_PASS_SYSTEM, maybe_name_word, parse_pii_json, whole_word_pattern
from backend.app.shared import read_jsonl
from evals.tracking import log_markdown_report

ROOT = Path(__file__).resolve().parents[1]
DATASET = ROOT / "evals" / "datasets" / "pii" / "cvs.jsonl"
EXTRACTION = ROOT / "evals" / "datasets" / "extraction.yaml"
OUT_DIR = ROOT / "var" / "pii_bench"
LABELS = ["name", "email", "phone", "url", "handle", "address", "postal_code", "dob", "id_number"]
CI_LABELS = ["name", "email", "phone", "address"]

Span = tuple[int, int, str]  # start, end, label (the arm's own label, mapped to ours where it can be)


# ---------------------------------------------------------------- scoring (pure, unit-tested)
def alnum_positions(text: str, start: int, end: int) -> set[int]:
    """Indexes of the letters and digits in text[start:end]: punctuation and spaces never decide a leak."""
    return {i for i in range(start, end) if text[i].isalnum()}


def coverage(text: str, spans: list[Span]) -> set[int]:
    covered: set[int] = set()
    for start, end, _ in spans:
        covered.update(range(max(0, start), min(len(text), end)))
    return covered


def caught(text: str, gold: dict, covered: set[int]) -> bool:
    need = alnum_positions(text, gold["start"], gold["end"])
    return bool(need) and need <= covered


def damaged(text: str, keep: dict, covered: set[int]) -> bool:
    return bool(alnum_positions(text, keep["start"], keep["end"]) & covered)


def merge(spans: list[Span]) -> list[Span]:
    """Overlapping or touching predictions become one span, so precision counts redactions, not raw hits."""
    out: list[list] = []
    for start, end, label in sorted(spans):
        if out and start <= out[-1][1]:
            out[-1][1] = max(out[-1][1], end)
        else:
            out.append([start, end, label])
    return [tuple(s) for s in out]


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    """Wilson 95% interval for k successes in n: honest at small n and near 0 or 1."""
    if n == 0:
        return (0.0, 1.0)
    p = k / n
    centre = (p + z * z / (2 * n)) / (1 + z * z / n)
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return (max(0.0, centre - half), min(1.0, centre + half))


def score(rows: list[dict], predictions: dict[str, list[Span]]) -> dict:
    """Recall per label and per name variant, must-keep damage per kind, span precision."""
    per_label = {lab: [0, 0] for lab in LABELS}
    per_variant: dict[str, list[int]] = {}
    per_keep: dict[str, list[int]] = {}
    tp = fp = 0
    fp_examples: list[str] = []
    leaks: list[str] = []
    for row in rows:
        text, preds = row["text"], predictions.get(row["id"], [])
        covered = coverage(text, preds)
        for g in row["pii"]:
            ok = caught(text, g, covered)
            per_label[g["label"]][0] += ok
            per_label[g["label"]][1] += 1
            if g["label"] == "name":
                for key in (g.get("variant") or "-", "form:" + g.get("form", "-")):
                    per_variant.setdefault(key, [0, 0])
                    per_variant[key][0] += ok
                    per_variant[key][1] += 1
            if not ok:
                leaks.append(f"{row['id']} {g['label']}/{g.get('variant', '')}")
        for k in row["keep"]:
            per_keep.setdefault(k["kind"], [0, 0])
            per_keep[k["kind"]][0] += damaged(text, k, covered)
            per_keep[k["kind"]][1] += 1
        gold_cover: set[int] = set()
        for g in row["pii"]:
            gold_cover |= alnum_positions(text, g["start"], g["end"])
        for start, end, _ in merge(preds):
            if alnum_positions(text, start, end) & gold_cover:
                tp += 1
            elif alnum_positions(text, start, end):
                fp += 1
                fp_examples.append(row["id"])
    total_k = sum(v[0] for v in per_label.values())
    total_n = sum(v[1] for v in per_label.values())
    keep_bad = sum(v[0] for v in per_keep.values())
    keep_n = sum(v[1] for v in per_keep.values())
    return {
        "recall": {lab: (k, n) for lab, (k, n) in per_label.items()},
        "recall_all": (total_k, total_n),
        "name_variants": {v: tuple(c) for v, c in sorted(per_variant.items())},
        "keep_damaged": {kind: tuple(c) for kind, c in sorted(per_keep.items())},
        "keep_damaged_all": (keep_bad, keep_n),
        "precision": (tp, tp + fp),
        "leaks": leaks,
    }


# ---------------------------------------------------------------- data
def load_rows(path: Path = DATASET) -> list[dict]:
    return read_jsonl(path)


def load_fixture_cvs() -> list[dict]:
    """The 5 CVs of the extraction set with their labelled facts (skills, languages, licences)."""
    import yaml

    data = yaml.safe_load(EXTRACTION.read_text(encoding="utf-8"))
    out = []
    for cv in data["cvs"]:
        text = (ROOT / cv["file"]).read_text(encoding="utf-8") if cv.get("file") else cv["text"]
        out.append({"id": cv["id"], "text": text, "facts": cv["facts"]})
    return out


def fixture_check(cvs: list[dict], predictions: dict[str, list[Span]]) -> tuple[int, int, list[str]]:
    """Matching facts that survive: every labelled skill/language/licence value that appears in the CV (whole
    word, any case) and the headline (2nd line: title | city) must still be readable after redaction."""
    kept = total = 0
    lost: list[str] = []
    for cv in cvs:
        text = cv["text"]
        covered = coverage(text, predictions.get(cv["id"], []))
        targets = [(f[1], m.start(), m.end()) for f in cv["facts"] if f[0] in {"skill", "language", "licence"}
                   for m in re.finditer(r"(?<!\w)" + re.escape(str(f[1])) + r"(?!\w)", text, re.IGNORECASE)]
        headline = text.splitlines()[1]
        targets.append(("headline", text.index(headline), text.index(headline) + len(headline)))
        for value, start, end in targets:
            total += 1
            if alnum_positions(text, start, end) & covered:
                lost.append(f"{cv['id']}:{value}")
            else:
                kept += 1
    return kept, total, lost


# ---------------------------------------------------------------- arms
TAG = re.compile(r"\[(?:NAME|EMAIL|URL|HANDLE|DOB|PHONE|ID_NUMBER|ADDRESS|POSTAL_CODE)\]")


def spans_from_redaction(original: str, redacted: str) -> list[Span]:
    """Where did ai.redact remove text? Each [TAG] becomes one character that can't match the original, so
    the diff's replaced/deleted ranges are exactly the removed text."""
    marked = TAG.sub("\x00", redacted)
    out: list[Span] = []
    for op, i1, i2, _j1, _j2 in SequenceMatcher(None, original, marked, autojunk=False).get_opcodes():
        if op in {"replace", "delete"} and i2 > i1:
            out.append((i1, i2, "rules"))
    return out


class RulesArm:
    """ai.redact as the app runs it. second_pass=True is the shipped REDACT_SECOND_PASS=llm path (the tiny
    model reads the rules' output); False forces the rules alone, whatever .env says."""

    size_mb = 0.0

    def __init__(self, second_pass: bool = False) -> None:
        self.second_pass = second_pass

    def load(self) -> None:
        import os

        from ai.redact import redact

        os.environ["REDACT_SECOND_PASS"] = "llm" if self.second_pass else "off"
        try:
            from backend.app.config import get_settings
        except ImportError:
            if self.second_pass:
                raise
        else:
            get_settings.cache_clear()
            self.size_mb = _ollama_mb(get_settings().REDACT_LLM_MODEL) if self.second_pass else 0.0
        self._redact = redact
        self.predict("Ana Demo\nData Analyst")  # load the model before the clock starts

    def predict(self, text: str) -> list[Span]:
        return spans_from_redaction(text, self._redact(text)[0])


PRESIDIO_MAP = {"PERSON": "name", "EMAIL_ADDRESS": "email", "PHONE_NUMBER": "phone", "URL": "url",
                "US_SSN": "id_number", "US_PASSPORT": "id_number", "US_DRIVER_LICENSE": "id_number",
                "UK_NHS": "id_number", "CREDIT_CARD": "id_number", "IBAN_CODE": "id_number", "IP_ADDRESS": "url"}


class PresidioArm:
    """Presidio Analyzer with a spaCy model. Only entities that are PII here are kept: its LOCATION, DATE_TIME
    and NRP would remove cities, work dates and languages the matcher needs (counted separately as `_all`)."""

    def __init__(self, spacy_model: str, all_entities: bool = False) -> None:
        self.spacy_model, self.all_entities = spacy_model, all_entities

    def load(self) -> None:
        import spacy
        from presidio_analyzer import AnalyzerEngine
        from presidio_analyzer.nlp_engine import NlpEngineProvider

        conf = {"nlp_engine_name": "spacy", "models": [{"lang_code": "en", "model_name": self.spacy_model}]}
        self.engine = AnalyzerEngine(nlp_engine=NlpEngineProvider(nlp_configuration=conf).create_engine())
        self.size_mb = _dir_mb(Path(spacy.util.get_package_path(self.spacy_model)))

    def predict(self, text: str) -> list[Span]:
        out = []
        for r in self.engine.analyze(text=text, language="en"):
            label = PRESIDIO_MAP.get(r.entity_type)
            if label or self.all_entities:
                out.append((r.start, r.end, label or r.entity_type))
        return out


GLINER_MODELS = {"gliner_edge": "knowledgator/gliner-pii-edge-v1.0",
                 "gliner_small": "knowledgator/gliner-pii-small-v1.0",
                 "gliner_base": "knowledgator/gliner-pii-base-v1.0"}
GLINER_LABELS = {"name": "name", "email address": "email", "phone number": "phone", "street address": "address",
                 "postal code": "postal_code", "url": "url", "username": "handle", "date of birth": "dob",
                 "social insurance number": "id_number", "passport number": "id_number",
                 "driver's licence number": "id_number"}


class GlinerArm:
    """A GLiNER span model trained for PII, on CPU. It reads ~384 words at a time, so the CV goes in by lines,
    in chunks of at most 200 words."""

    def __init__(self, repo: str, threshold: float = 0.5) -> None:
        self.repo, self.threshold = repo, threshold

    def load(self) -> None:
        import torch
        from gliner import GLiNER

        torch.set_num_threads(4)
        self.model = GLiNER.from_pretrained(self.repo, map_location="cpu")
        self.size_mb = _hf_mb(self.repo)

    def predict(self, text: str) -> list[Span]:
        out: list[Span] = []
        for start, chunk in _chunks(text, 200):
            for e in self.model.predict_entities(chunk, list(GLINER_LABELS), threshold=self.threshold):
                out.append((start + e["start"], start + e["end"], GLINER_LABELS.get(e["label"], e["label"])))
        return out


class LlmArm:
    """A tiny local instruction model through Ollama, on CPU (num_gpu 0), temperature 0. It returns strings;
    every whole-word occurrence of each string is a predicted span. Invalid JSON and strings not found in the
    CV are counted."""

    def __init__(self, model: str, json_mode: bool = False, host: str = "http://localhost:11434") -> None:
        self.model, self.json_mode, self.host = model, json_mode, host
        self.invalid_json = self.not_found = self.returned = 0

    def _post(self, path: str, body: dict, timeout: float = 300) -> dict:
        import urllib.request

        req = urllib.request.Request(self.host + path, data=json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read())

    def load(self) -> None:
        tags = self._post("/api/show", {"model": self.model}, timeout=10)  # raises if the model isn't pulled
        self.size_mb = _ollama_mb(self.model, self.host)
        self.params = tags.get("details", {}).get("parameter_size", "?")
        self.predict("Ana Demo\nData Analyst")  # load the weights before the clock starts

    def predict(self, text: str) -> list[Span]:
        body = {"model": self.model, "stream": False, "think": False, "keep_alive": "10m",
                "options": {"temperature": 0, "num_gpu": 0, "num_ctx": 4096, "num_predict": 768},
                "messages": [{"role": "system", "content": SECOND_PASS_SYSTEM}, {"role": "user", "content": text}]}
        if self.json_mode:
            body["format"] = "json"
        try:
            reply = self._post("/api/chat", body)["message"]["content"]
        except Exception as exc:  # an Ollama error (e.g. "does not support thinking"): retry without think
            if "think" in str(exc).lower() or "400" in str(exc):
                body.pop("think")
                reply = self._post("/api/chat", body)["message"]["content"]
            else:
                raise
        items = parse_pii_json(reply)
        if items is None:
            self.invalid_json += 1
            return []
        out: list[Span] = []
        for item in items:
            value, label = str(item.get("text", "")).strip(), str(item.get("type", ""))
            if len(value) < 2:
                continue
            self.returned += 1
            found = find_all(text, value)
            self.not_found += not found
            out.extend((s, e, label) for s, e in found)
        return out


class SecondPassArm:
    """X24: the rules, then the names-only second pass of ai.redact with a chosen Ollama model (a quantization
    tag), scope ("cv" = the whole redacted CV, the shipped path; "lines" = only `candidate_lines`) and device
    ("gpu" = Ollama's default placement, "cpu" = num_gpu 0). Counts failed calls (fail-open = rules only) and
    the share of characters actually sent to the model."""

    def __init__(self, model: str, scope: str = "cv", device: str = "gpu") -> None:
        if scope not in {"cv", "lines"} or device not in {"gpu", "cpu"}:
            raise SystemExit(f"rules_llm@model/scope/device: scope cv|lines, device gpu|cpu, got {scope}/{device}")
        self.model, self.scope, self.device = model, scope, device
        self.failed = self.calls = self.chars_sent = self.chars_total = 0

    def load(self) -> None:
        import os

        from ai.redact import _ask_local_model, redact, second_pass_names

        os.environ["REDACT_SECOND_PASS"] = "off"  # the rules alone; the second pass is called below
        from backend.app.config import get_settings

        get_settings.cache_clear()
        options = {"num_gpu": 0} if self.device == "cpu" else {}

        def ask(text: str) -> str:
            self.calls += 1
            self.chars_sent += len(text)
            try:
                reply = _ask_local_model(text, model=self.model, options=options)
            except Exception:
                self.failed += 1
                raise
            if parse_pii_json(reply) is None:
                self.failed += 1
            return reply

        self._redact, self._second, self._ask = redact, second_pass_names, ask
        self.size_mb = _ollama_mb(self.model)
        _ask_local_model("Ana Demo\nData Analyst", model=self.model, options=options)  # load before the clock

    def predict(self, text: str) -> list[Span]:
        rules_out = self._redact(text)[0]
        self.chars_total += len(rules_out)
        out, _ = self._second(rules_out, ask=self._ask, scope=self.scope)
        return spans_from_redaction(text, out)


class BedrockSecondPassArm:
    """The shipped production second pass: rules, then a Bedrock model (ai.llm.BedrockProvider, Converse) lists
    the names the rules missed. Arm name: rules_bedrock@<model id>@<region>. Tokens and cost come from the
    provider; a failed call keeps the rules-only text for that CV and is counted."""

    size_mb = 0.0

    def __init__(self, model: str, region: str) -> None:
        self.model, self.region = model, region
        self.failed = self.calls = self.in_tok = self.out_tok = 0
        self.cost = 0.0

    def load(self) -> None:
        import os

        from ai.contracts import LLMRequest
        from ai.llm import BedrockProvider
        from ai.redact import SECOND_PASS_SYSTEM, redact, second_pass_names

        os.environ["REDACT_SECOND_PASS"] = "off"
        from backend.app.config import get_settings

        get_settings.cache_clear()
        provider = BedrockProvider(self.model, self.region, 30, max_tokens=768, max_retries=2)

        def ask(text: str) -> str:
            self.calls += 1
            req = LLMRequest(prompt_name="redact_second_pass", prompt_version="1", system=SECOND_PASS_SYSTEM,
                             user=text, temperature=0.0, json_schema={"type": "object"})
            try:
                r = provider.complete(req)
            except Exception:
                self.failed += 1
                raise
            self.in_tok += r.input_tokens or 0
            self.out_tok += r.output_tokens or 0
            self.cost += r.cost_usd or 0.0
            return r.text

        self._redact, self._second, self._ask = redact, second_pass_names, ask
        ask("Ana Demo\nData Analyst")  # connection and credentials check before the clock (a few tokens)

    def predict(self, text: str) -> list[Span]:
        out, _ = self._second(self._redact(text)[0], ask=self._ask)
        return spans_from_redaction(text, out)


def _filtered_name(text: str, start: int, end: int) -> bool:
    """A predicted name span is kept only if each of its words could be a name (`maybe_name_word`: not a
    skill, a city, a job word ...); initials and honorifics are ignored."""
    words = [w for w in re.split(r"\s+", text[start:end]) if w and not re.fullmatch(r"[^\W\d_]\.?", w)
             and w.rstrip(".").lower() not in {"dr", "mr", "mrs", "ms", "miss", "mx", "prof"}]
    return bool(words) and all(maybe_name_word(w) for w in words)


class SpacyPersonArm:
    """spaCy en_core_web_sm PERSON entities, each kept only if `_filtered_name` accepts it (the X23 failure
    of Presidio: "Julia", "Tableau", "Hamilton" taken for names)."""

    def load(self) -> None:
        import spacy

        self.nlp = spacy.load("en_core_web_sm", disable=["lemmatizer"])
        self.size_mb = _dir_mb(Path(spacy.util.get_package_path("en_core_web_sm")))

    def predict(self, text: str) -> list[Span]:
        return [(e.start_char, e.end_char, "name") for e in self.nlp(text).ents
                if e.label_ == "PERSON" and _filtered_name(text, e.start_char, e.end_char)]


GAZETTEER_DIR = Path.home() / "autocv-local" / "experiments" / "x24" / "gazetteer"
WORD = re.compile(r"[^\W\d_]+(?:[-'’][^\W\d_]+)*\.?")


class GazetteerArm:
    """Public census name lists, never committed (X24_GAZETTEER_DIR, default ~/autocv-local/...): US Census 1990
    first names (dist.male.first, dist.female.first) and the 2010 surnames (surnames2010/Names_2010Census.csv,
    the `min_count` most common kept). A run of 2-4 capitalised words on one line that pass `maybe_name_word`,
    the first a first name and the last a first name or a surname, is a name; so is a line that is only a first
    name ("Grace" under a sign-off)."""

    def __init__(self, min_count: int = 1000) -> None:
        self.min_count = min_count

    def load(self) -> None:
        import csv
        import os

        folder = Path(os.environ.get("X24_GAZETTEER_DIR", GAZETTEER_DIR)).expanduser()
        self.first: set[str] = set()
        for name in ("dist.male.first", "dist.female.first"):
            self.first |= {line.split()[0].lower() for line in (folder / name).read_text().splitlines() if line}
        with open(folder / "surnames2010" / "Names_2010Census.csv", encoding="utf-8") as f:
            self.last = {r["name"].lower() for r in csv.DictReader(f)
                         if r["count"].isdigit() and int(r["count"]) >= self.min_count}
        self.size_mb = round(sum((folder / n).stat().st_size for n in ("dist.male.first", "dist.female.first",
                                 "surnames2010/Names_2010Census.csv")) / 1e6, 1)

    def predict(self, text: str) -> list[Span]:
        out: list[Span] = []
        pos = 0
        for line in text.splitlines(keepends=True):
            words = [(m.start() + pos, m.end() + pos, m.group().rstrip(".")) for m in WORD.finditer(line)]
            ok = [maybe_name_word(w) for _, _, w in words]
            if len(words) == 1 and ok[0] and words[0][2].lower() in self.first:
                out.append((words[0][0], words[0][1], "name"))
            i = 0
            while i < len(words):
                j = i
                while j < len(words) and ok[j] and j - i < 4:
                    j += 1
                if (j - i >= 2 and words[i][2].lower() in self.first
                        and words[j - 1][2].lower() in self.first | self.last):
                    out.append((words[i][0], words[j - 1][1], "name"))
                i = max(j, i + 1)
            pos += len(line)
        return out


BERT_REPO = "dslim/bert-base-NER"
BERT_DIR = Path.home() / "autocv-local" / "experiments" / "x24" / "bert"


def export_bert_onnx(out_dir: Path, repo: str = BERT_REPO) -> Path:
    """Download dslim/bert-base-NER, export it to ONNX (opset 17) and quantize the weights to 8-bit with
    onnxruntime's dynamic quantization. Writes model.onnx, model.int8.onnx, tokenizer.json and labels.json."""
    import torch
    from onnxruntime.quantization import QuantType, quantize_dynamic
    from transformers import AutoModelForTokenClassification, AutoTokenizer

    out_dir.mkdir(parents=True, exist_ok=True)
    tok = AutoTokenizer.from_pretrained(repo)
    model = AutoModelForTokenClassification.from_pretrained(repo).eval()
    tok.save_pretrained(out_dir)
    (out_dir / "labels.json").write_text(json.dumps(model.config.id2label), encoding="utf-8")
    sample = tok("Grace Okafor lives in Winnipeg", return_tensors="pt")
    torch.onnx.export(model, (sample["input_ids"], sample["attention_mask"], sample["token_type_ids"]),
                      str(out_dir / "model.onnx"), input_names=["input_ids", "attention_mask", "token_type_ids"],
                      output_names=["logits"], opset_version=17, dynamo=False,
                      dynamic_axes={n: {0: "batch", 1: "seq"} for n in
                                    ["input_ids", "attention_mask", "token_type_ids", "logits"]})
    quantize_dynamic(str(out_dir / "model.onnx"), str(out_dir / "model.int8.onnx"), weight_type=QuantType.QInt8)
    return out_dir / "model.int8.onnx"


class BertOnnxArm:
    """dslim/bert-base-NER as 8-bit ONNX on CPU (onnxruntime + tokenizers only, no torch at run time). The CV
    goes in by whole lines, chunks of at most 200 words (BERT reads 512 word pieces); a word takes the label of
    its first piece, B-PER/I-PER words are merged into spans, and a span is kept only if `_filtered_name` accepts
    it."""

    def load(self) -> None:
        import os

        import onnxruntime as ort
        from tokenizers import Tokenizer

        folder = Path(os.environ.get("X24_BERT_DIR", BERT_DIR)).expanduser()
        opts = ort.SessionOptions()
        opts.intra_op_num_threads = 4
        self.session = ort.InferenceSession(str(folder / "model.int8.onnx"), opts,
                                            providers=["CPUExecutionProvider"])
        self.tok = Tokenizer.from_file(str(folder / "tokenizer.json"))
        self.tok.enable_truncation(512)
        self.labels = {int(k): v for k, v in json.loads((folder / "labels.json").read_text()).items()}
        self.size_mb = round((folder / "model.int8.onnx").stat().st_size / 1e6, 1)

    def predict(self, text: str) -> list[Span]:
        import numpy as np

        out: list[Span] = []
        for offset, chunk in _chunks(text, 200):
            enc = self.tok.encode(chunk)
            feed = {"input_ids": np.array([enc.ids], dtype=np.int64),
                    "attention_mask": np.array([enc.attention_mask], dtype=np.int64),
                    "token_type_ids": np.array([enc.type_ids], dtype=np.int64)}
            tags = self.session.run(None, feed)[0][0].argmax(-1)
            words: dict[int, list] = {}  # word index -> [start, end, label of its first piece]
            for wid, (start, end), tag in zip(enc.word_ids, enc.offsets, tags, strict=True):
                if wid is None:  # [CLS] / [SEP]
                    continue
                if wid in words:
                    words[wid][1] = end
                else:
                    words[wid] = [start, end, self.labels[int(tag)]]
            current: list[int] | None = None
            for start, end, label in (words[w] for w in sorted(words)):
                if label.endswith("PER") and current and label.startswith("I-"):
                    current[1] = end
                else:
                    if current:
                        out.append((offset + current[0], offset + current[1], "name"))
                    current = [start, end] if label.endswith("PER") else None
            if current:
                out.append((offset + current[0], offset + current[1], "name"))
        return [s for s in out if _filtered_name(text, s[0], s[1])]


def find_all(text: str, value: str) -> list[tuple[int, int]]:
    """Every whole-word occurrence of value (exact case first, then any case)."""
    pattern = whole_word_pattern(value)
    for flags in (0, re.IGNORECASE):
        found = [(m.start(), m.end()) for m in re.compile(pattern.pattern, flags).finditer(text)]
        if found:
            return found
    return []


def _chunks(text: str, max_words: int) -> list[tuple[int, str]]:
    """(offset, chunk) pieces made of whole lines, each at most max_words words."""
    out: list[tuple[int, str]] = []
    start = pos = words = 0
    for line in text.splitlines(keepends=True):
        n = len(line.split())
        if words and words + n > max_words:
            out.append((start, text[start:pos]))
            start, words = pos, 0
        pos += len(line)
        words += n
    if pos > start:
        out.append((start, text[start:pos]))
    return out


def _ollama_mb(model: str, host: str = "http://localhost:11434") -> float:
    import urllib.request

    with urllib.request.urlopen(host + "/api/tags", timeout=10) as resp:
        models = json.loads(resp.read())["models"]
    return round(sum(m["size"] for m in models if m["name"] == model) / 1e6, 1)


def _dir_mb(path: Path) -> float:
    return round(sum(f.stat().st_size for f in path.rglob("*") if f.is_file()) / 1e6, 1)


def _hf_mb(repo: str) -> float:
    """Size of the PyTorch weights GLiNER loads (the repo also ships ONNX copies it doesn't use)."""
    snaps = Path.home() / ".cache" / "huggingface" / "hub" / ("models--" + repo.replace("/", "--")) / "snapshots"
    files = list(snaps.glob("*/pytorch_model.bin"))
    return round(files[0].stat().st_size / 1e6, 1) if files else 0.0


def make_arm(name: str):
    if name == "rules":
        return RulesArm()
    if name == "rules_llm":
        return RulesArm(second_pass=True)
    if name.startswith("rules_bedrock@"):  # rules_bedrock@<model id>@<region>
        model, region = name.removeprefix("rules_bedrock@").rsplit("@", 1)
        return BedrockSecondPassArm(model, region)
    if name.startswith("rules_llm@"):  # rules_llm@<model>[/<cv|lines>[/<gpu|cpu>]]
        model, *rest = name.removeprefix("rules_llm@").split("/")
        return SecondPassArm(model, *rest)
    if name == "spacy_person":
        return SpacyPersonArm()
    if name == "gazetteer":
        return GazetteerArm()
    if name == "bert_onnx_int8":
        return BertOnnxArm()
    if name in {"presidio_sm", "presidio_lg", "presidio_sm_all"}:
        return PresidioArm("en_core_web_" + name.split("_")[1], all_entities=name.endswith("_all"))
    if name in GLINER_MODELS:
        return GlinerArm(GLINER_MODELS[name])
    if name.startswith("llm:"):
        model = name[4:]
        json_mode = model.endswith("+json")
        return LlmArm(model.removesuffix("+json"), json_mode=json_mode)
    raise SystemExit(f"unknown arm {name!r}")


def _ollama_blob(model: str, host: str = "http://localhost:11434") -> str | None:
    """The sha256 digest of the model's weights blob, which the runner's command line names."""
    import urllib.request

    try:
        req = urllib.request.Request(host + "/api/show", data=json.dumps({"model": model}).encode(),
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=10) as resp:
            found = re.search(r"sha256-[0-9a-f]{64}", json.loads(resp.read()).get("modelfile", ""))
    except OSError:
        return None
    return found.group(0) if found else None


def _ollama_peak_mb(model: str | None = None) -> float | None:
    """Peak resident memory of the Ollama runner process (VmHWM), if one is running; with model, only the
    runner that serves that model's weights (another experiment may hold a bigger model at the same time)."""
    blob = _ollama_blob(model) if model else None
    for status in Path("/proc").glob("[0-9]*/status"):
        try:
            cmd = (status.parent / "cmdline").read_bytes().replace(b"\x00", b" ").decode(errors="replace")
            if "ollama" in cmd and "runner" in cmd and (not blob or blob in cmd):
                for line in status.read_text().splitlines():
                    if line.startswith("VmHWM:"):
                        return round(int(line.split()[1]) / 1024, 1)
        except OSError:
            continue
    return None


def run_arm(name: str, dataset: Path = DATASET) -> dict | None:
    arm = make_arm(name)
    t0 = time.perf_counter()
    try:
        arm.load()
    except ImportError as exc:
        print(f"skip {name}: package missing ({exc.name})")
        return None
    except OSError as exc:  # no Ollama server, or a model that isn't downloaded
        print(f"skip {name}: {exc}")
        return None
    load_s = time.perf_counter() - t0
    rows, cvs = load_rows(dataset), load_fixture_cvs()
    preds: dict[str, list[Span]] = {}
    latencies = []
    for row in rows + cvs:
        t = time.perf_counter()
        preds[row["id"]] = arm.predict(row["text"])
        if row in rows:
            latencies.append((time.perf_counter() - t) * 1000)
    result = {
        "arm": name, "load_s": round(load_s, 2), "size_mb": getattr(arm, "size_mb", 0.0),
        "latency_ms_mean": round(statistics.mean(latencies), 1),
        "latency_ms_p95": round(sorted(latencies)[int(0.95 * (len(latencies) - 1))], 1),
        "peak_rss_mb": round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024, 1),
        "predictions": preds,
    }
    if isinstance(arm, LlmArm):
        result.update(invalid_json=arm.invalid_json, llm_items=arm.returned, llm_not_found=arm.not_found,
                      server_peak_rss_mb=_ollama_peak_mb(), params=arm.params)
    if isinstance(arm, BedrockSecondPassArm):
        ls = sorted(latencies)
        result.update(failed_calls=arm.failed, llm_calls=arm.calls, input_tokens=arm.in_tok,
                      output_tokens=arm.out_tok, cost_usd=round(arm.cost, 5),
                      latency_ms_p50=round(statistics.median(ls), 1))
    if isinstance(arm, SecondPassArm):
        result.update(failed_calls=arm.failed, llm_calls=arm.calls, server_peak_rss_mb=_ollama_peak_mb(arm.model),
                      share_sent=round(arm.chars_sent / max(1, arm.chars_total), 3), bench_peak_rss_mb=
                      result["peak_rss_mb"], scope=arm.scope, device=arm.device)
    out_dir = _out_dir(dataset)
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / (name.replace(":", "_").replace("/", "_") + ".json")
    path.write_text(json.dumps(result), encoding="utf-8")
    run_dir = Path(__file__).parent / "runs" / "redaction" / name.replace(":", "_").replace("/", "_").replace("@", "_")
    run_dir.mkdir(parents=True, exist_ok=True)
    sc = score(rows, {k: [tuple(x) for x in v] for k, v in preds.items()})
    summary = {k: v for k, v in result.items() if k != "predictions"}
    summary.update(recall_all=sc["recall_all"], recall=sc["recall"], keep_damaged_all=sc["keep_damaged_all"],
                   dataset=dataset.name)
    (run_dir / "summary.json").write_text(json.dumps(summary, indent=1), encoding="utf-8")
    print(f"{name}: {len(rows)} CVs, mean {result['latency_ms_mean']} ms/CV -> {path}")
    return result


# ---------------------------------------------------------------- report
def _pct(k: int, n: int) -> str:
    return f"{100 * k / n:.0f}%" if n else "-"


def _out_dir(dataset: Path) -> Path:
    """var/pii_bench for the committed set; var/pii_bench/<file stem>/ for another span file (--dataset)."""
    return OUT_DIR if dataset == DATASET else OUT_DIR / dataset.stem


def _load_saved(dataset: Path = DATASET) -> dict[str, dict]:
    out = {}
    for path in sorted(_out_dir(dataset).glob("*.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        data["predictions"] = {k: [tuple(s) for s in v] for k, v in data["predictions"].items()}
        out[data["arm"]] = data
    return out


def _part(saved: dict[str, dict], part: str) -> dict | None:
    """A saved arm, or a view of it: "presidio_sm[name]" keeps only its spans labelled name."""
    arm, _, keep = part.partition("[")
    if arm not in saved:
        return None
    if not keep:
        return saved[arm]
    label = keep.rstrip("]")
    preds = {cv: [s for s in spans if s[2] == label] for cv, spans in saved[arm]["predictions"].items()}
    return {**saved[arm], "arm": part, "predictions": preds}


def report(unions: list[str], dataset: Path = DATASET) -> str:
    """Score every saved arm and each requested union ("rules+presidio_sm[name]") on the same rows."""
    saved = _load_saved(dataset)
    for u in unions:
        parts = [_part(saved, p) for p in u.split("+")]
        if all(parts):
            preds: dict[str, list[Span]] = {}
            for p in parts:
                for cv, spans in p["predictions"].items():
                    preds.setdefault(cv, []).extend(spans)
            saved[u] = {"arm": u, "predictions": preds,
                        "latency_ms_mean": round(sum(p["latency_ms_mean"] for p in parts), 1)}
    rows, cvs = load_rows(dataset), load_fixture_cvs()
    lines = ["| arm | " + " | ".join(LABELS) + " | all PII | must-keep damaged | precision | fixture facts kept |"
             " ms/CV | load s | peak RSS MB | model MB |",
             "|---|" + "---:|" * (len(LABELS) + 8)]
    detail = ["", "| arm | " + " | ".join(f"{lab} recall (95% CI)" for lab in CI_LABELS) + " |",
              "|---|" + "---|" * len(CI_LABELS)]
    variants: dict[str, dict] = {}
    keeps: dict[str, dict] = {}
    for name, data in saved.items():
        s = score(rows, data["predictions"])
        fk, ft, lost = fixture_check(cvs, data["predictions"])
        rss = data.get("server_peak_rss_mb") or data.get("peak_rss_mb")
        llm = f" (invalid JSON {data['invalid_json']}/{len(rows) + len(cvs)})" if "invalid_json" in data else ""
        lines.append(
            f"| {name}{llm} | " + " | ".join(_pct(*s["recall"][lab]) for lab in LABELS)
            + f" | {_pct(*s['recall_all'])} | {s['keep_damaged_all'][0]}/{s['keep_damaged_all'][1]}"
            f" | {_pct(*s['precision'])} | {fk}/{ft} | {data.get('latency_ms_mean', '-')}"
            f" | {data.get('load_s', '-')} | {rss or '-'} | {data.get('size_mb', '-')} |")
        cis = []
        for lab in CI_LABELS:
            k, n = s["recall"][lab]
            lo, hi = wilson(k, n)
            cis.append(f"{k}/{n} = {k / n:.2f} ({lo:.2f}-{hi:.2f})")
        detail.append(f"| {name} | " + " | ".join(cis) + " |")
        variants[name] = s["name_variants"]
        keeps[name] = s["keep_damaged"]
        if lost:
            detail.append(f"|  ↳ fixture facts lost: {', '.join(lost[:6])}{' ...' if len(lost) > 6 else ''} |")
    keys = sorted({v for d in variants.values() for v in d})
    detail += ["", "Name recall by position / form:", "", "| arm | " + " | ".join(keys) + " |",
               "|---|" + "---:|" * len(keys)]
    for name, d in variants.items():
        detail.append(f"| {name} | " + " | ".join(f"{d[k][0]}/{d[k][1]}" if k in d else "-" for k in keys) + " |")
    kinds = sorted({k for d in keeps.values() for k in d})
    detail += ["", "Must-keep items damaged, by kind:", "", "| arm | " + " | ".join(kinds) + " |",
               "|---|" + "---:|" * len(kinds)]
    for name, d in keeps.items():
        detail.append(f"| {name} | " + " | ".join(f"{d[k][0]}/{d[k][1]}" for k in kinds) + " |")
    return "\n".join(lines + detail)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--arm", action="append", default=[], help="rules, presidio_sm, presidio_lg, presidio_sm_all, "
                    + ", ".join(GLINER_MODELS) + ", llm:<ollama model>[+json], rules_llm@<model>/<cv|lines>/<gpu|cpu>,"
                    " spacy_person, gazetteer, bert_onnx_int8")
    ap.add_argument("--report", action="store_true", help="score every saved arm and print the tables")
    ap.add_argument("--union", action="append", default=[], help="a combination to score, e.g. rules+gliner_small")
    ap.add_argument("--dataset", help="another span file in the same format (default: the committed synthetic set)")
    ap.add_argument("--export-bert", metavar="DIR", help="export dslim/bert-base-NER to 8-bit ONNX in DIR (X24)")
    args = ap.parse_args(argv)
    dataset = Path(args.dataset).expanduser().resolve() if args.dataset else DATASET
    if args.export_bert:
        print(f"wrote {export_bert_onnx(Path(args.export_bert).expanduser())}")
    for name in args.arm:
        run_arm(name, dataset)
    if args.report:
        text = report(args.union, dataset)
        print(text)
        log_markdown_report("calibrada-x23-pii-bench", "report", text,
                            {"dataset": dataset.name, "unions": ",".join(args.union or []) or "(none)"},
                            experiment_id="X23")
    return 0


if __name__ == "__main__":
    sys.exit(main())
