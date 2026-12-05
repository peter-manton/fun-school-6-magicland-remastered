"""Locations shared by the builders and tools."""

from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
ARTWORK = ROOT / "assets/artwork"
DISC_INPUTS = ROOT / "assets/disc"
BUILD = ROOT / "build"
GAME = BUILD / "Magicland-Win11"
RENDERER = ROOT / "renderer"
WORK = ROOT / "work"
CACHE = WORK / "cache"
