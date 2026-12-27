"""The proper spelling of birds: "black capped chickadee" is the Black-capped Chickadee, and there is only one of it."""
from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path

from animals import ANIMALS

MODELS = Path(__file__).resolve().parent / "models"


def fold(name) -> str:
    """What is left when capitals, hyphens and apostrophes do not count."""
    return re.sub(r"[^a-z0-9]+", " ", re.sub(r"['’]", "", str(name or "").lower())).strip()


@lru_cache(maxsize=1)
def known() -> tuple[tuple[str, ...], dict[str, str]]:
    """Every name Roost has: North American feeder birds, everything the classifier knows, and the other animals."""
    def lines(name):
        try:
            return (MODELS / name).read_text(encoding="utf-8").splitlines()
        except OSError:
            return []
    here = [x.strip() for x in lines("north-america.txt") if x.strip() and not x.startswith("#")]
    world = [m[1] for x in lines("birds.txt") if (m := re.search(r"\((.+)\)", x))]
    names = list(dict.fromkeys([*here, *ANIMALS, *sorted(world)]))
    usual = {fold(n): n for n in reversed(names)}
    for n in names:  # Harris Sparrow is Harris's Sparrow
        usual.setdefault(fold(re.sub(r"['’]s\b", "", n)), n)
    return tuple(names), usual


def proper(name: str) -> str:
    """The usual spelling of a name, or the name as it is when nobody knows it."""
    name = " ".join(str(name or "").split())[:80]
    return known()[1].get(fold(name), name)
