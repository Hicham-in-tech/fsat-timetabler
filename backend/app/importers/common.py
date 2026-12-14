"""Normalisation shared by the importers."""

import re
import unicodedata
from dataclasses import dataclass
from difflib import get_close_matches


@dataclass(frozen=True)
class Issue:
    sheet: str
    row: int | None
    column: str | None
    severity: str  # ERROR | WARNING
    message_fr: str
    value: str | None = None
    suggestion: str | None = None


def strip_accents(text: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", text) if unicodedata.category(c) != "Mn")


def slug(text: str) -> str:
    return re.sub(r"[^A-Z0-9]+", "_", strip_accents(text).upper()).strip("_")


def norm_code(value: object) -> str:
    return re.sub(r"\s+", "_", str(value).strip().upper())


def suggest(value: str, known: object) -> str | None:
    matches = get_close_matches(value, list(known), n=1, cutoff=0.6)  # type: ignore[call-overload]
    return matches[0] if matches else None


def room_codes(raw: str) -> list[str]:
    """Free-text room names from timetables ("Salle TP info 2", "TD 12/13") -> room codes."""
    out = []
    for part in raw.split("/"):
        p = part.strip().lower()
        if not p:
            continue
        p = p.replace("salle tp info", "salle info").replace("salle informatique", "salle info")
        number = re.sub(r"\D", "", p)
        if m := re.match(r"(?:salle )?(?:td )?0?(\d+)$", p):
            out.append(f"SALLE_TD_{int(m.group(1))}")
        elif p.startswith("amphi"):
            out.append(f"AMPHI_{number}")
        elif "info" in p:
            out.append(f"SALLE_INFO_{number}")
        elif m := re.match(r"salle (\d+) tp", p):
            out.append(f"SALLE_{m.group(1)}" + ("_TP" if m.group(1) == "9" else "_TP_PHYSIQUE"))
        elif "tp chimie" in p:
            out.append("SALLE_TP_CHIMIE")
        else:
            out.append(slug(p))
    return out


TEACHER_SPELLINGS = {
    "ENS029": "ENS029", "ENS032": "ENS032", "ENS021": "ENS021", "ENS027": "ENS027",
    "JALOUL": "ENS048", "BOUMDYAN": "ENS012", "HDIRIM": "ENS045",
}


def teacher_codes(raw: str) -> list[str]:
    """"Prs. A. ENS044 / ENS038" -> ["ENS044", "ENS038"]."""
    raw = re.sub(r"\b(Prs?|Dr|Mr|M|Mme|Mlle)\b\.?\s*", "", raw)
    out = []
    for part in re.split(r"/|&", raw):
        m = re.match(r"^((?:[A-Z][A-Za-z]?\.\s*)*)(.*)$", part.strip(" ."))
        last = m.group(2).strip().upper() if m else ""
        last = TEACHER_SPELLINGS.get(last.replace(" ", ""), last)
        if len(last) > 2:
            out.append(slug(last))
    return out
