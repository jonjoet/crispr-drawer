"""Linear recognition-site screening using Biopython's enzyme and IUPAC catalogues."""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass
from functools import lru_cache
from typing import Any

import Bio
from Bio.Data.IUPACData import ambiguous_dna_values
from Bio.Restriction import AllEnzymes  # type: ignore[attr-defined]
from Bio.Seq import reverse_complement

from crispr_drawer.errors import InputValidationError
from crispr_drawer.serialization import JsonValue

MAX_RESTRICTION_HITS = 100_000
_ENZYMES: dict[str, Any] = {str(enzyme): enzyme for enzyme in AllEnzymes}
_BASES = {symbol: frozenset(bases) for symbol, bases in ambiguous_dna_values.items()}


def enzyme_names() -> tuple[str, ...]:
    return tuple(sorted(_ENZYMES))


def validate_enzymes(names: Iterable[str]) -> tuple[str, ...]:
    chosen = tuple(sorted(set(names)))
    unknown = [name for name in chosen if name not in _ENZYMES]
    if unknown:
        raise InputValidationError("unknown restriction enzyme: " + ", ".join(unknown))
    return chosen


@dataclass(frozen=True, slots=True)
class RestrictionHit:
    enzyme: str
    start: int
    end: int
    strand: str
    recognition_motif: str
    matched_sequence: str
    certainty: str


@lru_cache(maxsize=2048)
def _patterns(name: str) -> tuple[tuple[str, str, re.Pattern[str]], ...]:
    orientations = []
    # The catalogue also contains enzymes with alternative recognition motifs.
    for motif in _ENZYMES[name].site.split("|"):
        reverse = reverse_complement(motif)  # type: ignore[no-untyped-call]
        orientations.append(("+", motif))
        if motif != reverse:
            orientations.append(("-", reverse))
    return tuple(
        (
            strand,
            pattern,
            re.compile(
                "(?=("
                + "".join(
                    "["
                    + "".join(symbol for symbol, bases in _BASES.items() if bases & _BASES[base])
                    + "]"
                    for base in pattern
                )
                + "))"
            ),
        )
        for strand, pattern in orientations
    )


def restriction_hits(
    sequence: str, enzymes: Iterable[str], *, max_hits: int = MAX_RESTRICTION_HITS
) -> tuple[RestrictionHit, ...]:
    """Count complete overlapping motifs, including sites whose cuts lie outside the DNA."""
    if type(max_hits) is not int or not 0 <= max_hits <= MAX_RESTRICTION_HITS:
        raise InputValidationError(
            f"restriction hit budget must be between 0 and {MAX_RESTRICTION_HITS:,}"
        )
    names = validate_enzymes(enzymes)
    if not names:
        return ()
    sequence = sequence.upper()
    if not sequence or set(sequence) - _BASES.keys():
        raise InputValidationError("restriction screening requires non-empty IUPAC DNA")
    hits: dict[tuple[str, int, int, str], RestrictionHit] = {}
    for name in names:
        for strand, oriented_motif, pattern in _patterns(name):
            for match in pattern.finditer(sequence):
                key = (name, match.start(), match.start() + len(oriented_motif), strand)
                if key not in hits and len(hits) >= max_hits:
                    raise InputValidationError(
                        "restriction screening exceeds its hit budget "
                        f"({MAX_RESTRICTION_HITS:,} maximum per sequence or assembly report); "
                        "choose fewer enzymes or a smaller input"
                    )
                observed = match.group(1)
                definite = all(
                    _BASES[base] <= _BASES[motif_base]
                    for base, motif_base in zip(observed, oriented_motif, strict=True)
                )
                hit = RestrictionHit(
                    name,
                    match.start(),
                    match.start() + len(observed),
                    strand,
                    _ENZYMES[name].site,
                    observed,
                    "definite" if definite else "possible",
                )
                if key not in hits or definite:
                    hits[key] = hit
    return tuple(sorted(hits.values(), key=lambda h: (h.start, h.end, h.enzyme, h.strand)))


def screening_provenance(enzymes: Iterable[str]) -> dict[str, JsonValue]:
    names = validate_enzymes(enzymes)
    return {
        "schema": "crispr-drawer/restriction-sites/v1",
        "biopython_version": Bio.__version__,
        "max_hits": MAX_RESTRICTION_HITS,
        "enzymes": [{"name": name, "recognition_motif": _ENZYMES[name].site} for name in names],
        "coordinates": "zero-based half-open on the forward sequence, including reverse hits",
        "semantics": (
            "full linear recognition motifs; both orientations; overlaps included; "
            "palindromes once on +; no circular wrap; cut positions ignored; "
            "no methylation or digestion prediction"
        ),
        "ambiguity": (
            "definite: all represented sequence bases satisfy one motif alternative; "
            "possible: at least one represented sequence satisfies the motif"
        ),
        "scope": "spacers without PAM, and complete assembled constructs including junctions",
    }
