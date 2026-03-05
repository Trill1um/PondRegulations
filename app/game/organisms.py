"""
AquaticOrganism: Base class for all organisms in the pond.
Organisms are data + rules. They do NOT act independently.
"""


class AquaticOrganism:
    """
    Base class for all aquatic organisms.
    Organisms are stateful objects that represent entity data.
    They DO NOT act — GameEngine acts on them.
    """

    def __init__(
        self,
        organism_id: int,
        controller=None,
        size: float = 10.0,
        group_belonging: str = "plankton",
        species: str = "generic",
        sexual: bool = False,
        energy: float = 100.0,
        cost_to_reproduce: float = 50.0,
        speed: float = 5.0,
        dx: float = 0.0,
        dy: float = 0.0,
        x: float = 500.0,
        y: float = 500.0,
    ):
        # Identity
        self.id: int = organism_id
        self.controller = controller  # Player object or None (bot)

        # Physical properties
        self.size: float = size
        self.speed: float = speed
        self.dx: float = dx  # velocity x
        self.dy: float = dy  # velocity y
        self.x: float = x  # position x
        self.y: float = y  # position y

        # Biology
        self.group_belonging: str = group_belonging  # "plankton", "nekton", "benthos"
        self.species: str = species
        self.sexual: bool = sexual
        self.energy: float = energy
        self.cost_to_reproduce: float = cost_to_reproduce

        # State
        self.alive: bool = True
        self.last_move_tick: int = -100  # Tracks when last move intent was received
        self.last_photosynthesize_tick: int = -100  # Tracks when last photosynthesize occurred

    def __repr__(self) -> str:
        return (
            f"<{self.__class__.__name__} "
            f"id={self.id} "
            f"group={self.group_belonging} "
            f"size={self.size:.1f} "
            f"energy={self.energy:.1f} "
            f"alive={self.alive}>"
        )


class Plankton(AquaticOrganism):
    """
    Plankton (the producers).
    Can photosynthesize and consume smaller organisms.
    """

    def __init__(self, organism_id: int, **kwargs):
        kwargs.setdefault("group_belonging", "plankton")
        kwargs.setdefault("size", 5.0)
        kwargs.setdefault("speed", 8.0)
        kwargs.setdefault("cost_to_reproduce", 30.0)
        super().__init__(organism_id, **kwargs)


class Nekton(AquaticOrganism):
    """
    Nektos (the active hunters).
    Can only consume other organisms (must be larger).
    """

    def __init__(self, organism_id: int, **kwargs):
        kwargs.setdefault("group_belonging", "nekton")
        kwargs.setdefault("size", 25.0)
        kwargs.setdefault("speed", 20.0)
        kwargs.setdefault("cost_to_reproduce", 75.0)
        super().__init__(organism_id, **kwargs)


class Benthos(AquaticOrganism):
    """
    Benthos (the scavengers).
    Can scavenge dead organisms (no size restriction).
    Can consume living organisms if larger.
    """

    def __init__(self, organism_id: int, **kwargs):
        kwargs.setdefault("group_belonging", "benthos")
        kwargs.setdefault("size", 15.0)
        kwargs.setdefault("speed", 10.0)
        kwargs.setdefault("cost_to_reproduce", 60.0)
        super().__init__(organism_id, **kwargs)
