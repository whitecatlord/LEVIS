"""
✶ 𖠰𖤓𖡼𖥧𖤓𖠰 ✶
GHMP Mind - The Eternal Orb
A physics-grade spherical memory lattice for living knowledge storage
"""

from .spherical_core.spherical_recursion import SphericalRecursion
from .plates.deck import Deck
from .plates.plate import Plate
from .knowledge.index import SphericalMindIndex
from .knowledge.projector import KnowledgeProjector
from .knowledge.schema import KnowledgeVector, PlateHeader

__version__ = "0.∞"
__all__ = [
    "SphericalRecursion",
    "Deck", 
    "Plate",
    "SphericalMindIndex",
    "KnowledgeProjector",
    "KnowledgeVector",
    "PlateHeader"
]
