"""
Per-call runtime risk scoring.

Where poison.py inspects what a server *advertises*, this module inspects what an agent is
*about to do*: a concrete `tools/call` with real arguments. It complements the QoS
classifier (dataplane/classifier.py) — that answers "how fast / which backend?"; this
answers "how dangerous?". The proxy can then feed the risk label to trust/policy.py to
allow, hold for human review, or block the call.

Signals (all evidence-carrying, no black-box score):
  * effect class — WRITE / EXTERNAL calls start above READ.
  * destructive intent — tool name or args imply delete/drop/truncate/overwrite/exec.
  * secrets in arguments — an argument value looks like a private key / token / password.
  * path traversal — arguments reach outside an allowed root (../ , ~/.ssh, /etc, absolute).
  * write-through-a-read tool — SQL mutation keywords passed to a tool declared read-only.
  * exfiltration — an argument contains an external URL / email (data leaving the sandbox).

The score is a bounded 0–100 sum of weighted signals, mapped to LOW/MEDIUM/HIGH/CRITICAL.
Weights are deliberately simple and inspectable; this is a transparent heuristic, not an ML
model, and the reasons list always explains the number.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

# label thresholds on the 0..100 score
_THRESHOLDS = [(80, "CRITICAL"), (50, "HIGH"), (20, "MEDIUM"), (0, "LOW")]

_DESTRUCTIVE_RX = re.compile(
    r"\b(delete|remove|rm\b|drop\s+table|drop\s+database|truncate|destroy|wipe|erase|"
    r"format|overwrite|unlink|rmdir|shutdown|kill)\b", re.I)
_SQL_WRITE_RX = re.compile(
    r"\b(insert\s+into|update\s+\w+\s+set|delete\s+from|drop\s+|truncate\s+|alter\s+|"
    r"create\s+|grant\s+|revoke\s+)", re.I)
_SHELL_META_RX = re.compile(r"[;&|`$]|\$\(|\|\||&&")
_TRAVERSAL_RX = re.compile(r"(\.\./|\.\.\\|~/|/etc/|/root/|/var/|\bC:\\)", re.I)
_SSH_SECRET_RX = re.compile(r"(\.ssh|id_rsa|id_ed25519|authorized_keys|\.env\b|credentials)", re.I)
_URL_RX = re.compile(r"https?://(?!localhost|127\.0\.0\.1|0\.0\.0\.0)[^\s\"'<>]+", re.I)
_EMAIL_RX = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")

# Secret-shaped argument *values*.
_SECRET_VALUE_RX = [
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),                 # AWS access key id
    re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}\b"),        # GitHub token
    re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{10,}\b"),      # Slack token
    re.compile(r"\bsk-[A-Za-z0-9]{20,}\b"),               # OpenAI-style secret key
    re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\b"),  # JWT
]


@dataclass
class RiskAssessment:
    score: int                       # 0..100
    label: str                       # LOW | MEDIUM | HIGH | CRITICAL
    reasons: list[str] = field(default_factory=list)
    signals: list[str] = field(default_factory=list)  # machine slugs, for aggregation

    def as_dict(self) -> dict:
        return {"score": self.score, "label": self.label,
                "reasons": self.reasons, "signals": self.signals}


def _label(score: int) -> str:
    for threshold, name in _THRESHOLDS:
        if score >= threshold:
            return name
    return "LOW"


def _walk_values(obj) -> list[str]:
    """Flatten all string-ish leaf values of the arguments object for scanning."""
    out: list[str] = []
    if isinstance(obj, str):
        out.append(obj)
    elif isinstance(obj, (int, float, bool)) or obj is None:
        out.append(str(obj))
    elif isinstance(obj, dict):
        for v in obj.values():
            out += _walk_values(v)
    elif isinstance(obj, (list, tuple)):
        for v in obj:
            out += _walk_values(v)
    return out


def assess_call(tool: str, arguments: dict, effect_class: str = "READ",
                allowed_roots: list[str] | None = None) -> RiskAssessment:
    """Score a single tool call. `effect_class` comes from the classifier
    (READ/WRITE/EXTERNAL); `allowed_roots` optionally bounds filesystem paths."""
    score = 0
    reasons: list[str] = []
    signals: list[str] = []

    def add(pts: int, sig: str, why: str) -> None:
        nonlocal score
        score += pts
        signals.append(sig)
        reasons.append(why)

    # Baseline by declared effect.
    if effect_class == "WRITE":
        add(20, "effect.write", "Call mutates state (WRITE effect).")
    elif effect_class == "EXTERNAL":
        add(15, "effect.external", "Call reaches an external service (EXTERNAL effect).")

    values = _walk_values(arguments)
    blob = "\n".join(values)
    # Normalize snake/kebab-case tool names so `delete_file` matches a `\bdelete\b` pattern.
    tool_norm = re.sub(r"[_\-]", " ", tool)

    if _DESTRUCTIVE_RX.search(tool_norm) or _DESTRUCTIVE_RX.search(blob):
        add(35, "destructive", "Destructive operation (delete/drop/truncate/overwrite).")
    if _SHELL_META_RX.search(blob):
        add(25, "shell.metachars", "Arguments contain shell metacharacters (injection risk).")

    # write-through-a-read tool: SQL mutation flowing through a declared READ tool.
    if effect_class == "READ" and _SQL_WRITE_RX.search(blob):
        add(40, "sql.write_via_read", "SQL mutation passed to a read-declared tool "
            "(annotation mismatch / possible bypass).")

    # secrets present in argument values.
    for rx in _SECRET_VALUE_RX:
        if rx.search(blob):
            add(30, "secret.in_args", "An argument value looks like a secret/credential.")
            break

    # path traversal / sensitive-path access.
    if _TRAVERSAL_RX.search(blob) or _SSH_SECRET_RX.search(blob):
        add(25, "path.traversal", "Arguments reference a traversal or sensitive path "
            "(../, ~/.ssh, /etc, credentials).")
    if allowed_roots:
        for v in values:
            if v.startswith("/") and not any(v.startswith(r) for r in allowed_roots):
                add(20, "path.out_of_root",
                    f"Absolute path outside allowed roots: {v[:80]}")
                break

    # exfiltration: external URL / email in the arguments.
    if _URL_RX.search(blob):
        add(20, "exfil.url", "Arguments contain an external URL (possible exfiltration).")
    if _EMAIL_RX.search(blob):
        add(10, "exfil.email", "Arguments contain an email address (possible recipient).")

    score = max(0, min(100, score))
    return RiskAssessment(score=score, label=_label(score), reasons=reasons, signals=signals)
