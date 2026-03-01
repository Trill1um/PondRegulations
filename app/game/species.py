"""
Species: Immutable data blueprints for aquatic organisms.
Pure data—no behavior. Species define size, speed, cost_to_reproduce, sexual, role.
"""

import random
from dataclasses import dataclass


# Global constant: ALL organisms spawn with identical starting energy.
# Species MUST NOT affect starting energy.
STARTING_ENERGY: float = 100.0


@dataclass(frozen=True)
class Species:
    """
    Immutable blueprint for organism traits.
    Species are defined at spawn and never change.
    """

    key: str
    display_name: str
    size: float
    speed: float
    cost_to_reproduce: float
    sexual: bool
    role: str


SPECIES_PRESETS: dict[str, dict[str, Species]] = {
    "plankton": {
        "green_algae": Species(
            key="green_algae",
            display_name="Green Algae",
            size=8,
            speed=1.5,
            cost_to_reproduce=30,
            sexual=False,
            role="basic_generator",
        ),
        "cyanobacteria": Species(
            key="cyanobacteria",
            display_name="Cyanobacteria",
            size=6,
            speed=1.0,
            cost_to_reproduce=20,
            sexual=False,
            role="swarm_generator",
        ),
        "diatom": Species(
            key="diatom",
            display_name="Diatom",
            size=10,
            speed=1.2,
            cost_to_reproduce=35,
            sexual=True,
            role="durable_generator",
        ),
        "jellyfish": Species(
            key="jellyfish",
            display_name="Jellyfish",
            size=18,
            speed=2.5,
            cost_to_reproduce=60,
            sexual=False,
            role="large_plankton",
        ),
        "phytoplankton_bloom": Species(
            key="phytoplankton_bloom",
            display_name="Phytoplankton Bloom",
            size=5,
            speed=0.8,
            cost_to_reproduce=15,
            sexual=False,
            role="rapid_growth",
        ),
    },
    "nekton": {
        "anchovy": Species(
            key="anchovy",
            display_name="Anchovy",
            size=20,
            speed=6.0,
            cost_to_reproduce=80,
            sexual=True,
            role="fast_hunter",
        ),
        "squid": Species(
            key="squid",
            display_name="Squid",
            size=28,
            speed=7.5,
            cost_to_reproduce=100,
            sexual=True,
            role="mobile_predator",
        ),
        "barracuda": Species(
            key="barracuda",
            display_name="Barracuda",
            size=40,
            speed=8.0,
            cost_to_reproduce=140,
            sexual=True,
            role="speed_apex",
        ),
        "tuna": Species(
            key="tuna",
            display_name="Tuna",
            size=50,
            speed=6.5,
            cost_to_reproduce=160,
            sexual=True,
            role="large_predator",
        ),
        "manta_ray": Species(
            key="manta_ray",
            display_name="Manta Ray",
            size=60,
            speed=4.0,
            cost_to_reproduce=180,
            sexual=True,
            role="tank_hunter",
        ),
    },
    "benthos": {
        "sea_cucumber": Species(
            key="sea_cucumber",
            display_name="Sea Cucumber",
            size=25,
            speed=1.0,
            cost_to_reproduce=70,
            sexual=False,
            role="basic_scavenger",
        ),
        "crab": Species(
            key="crab",
            display_name="Crab",
            size=30,
            speed=2.0,
            cost_to_reproduce=90,
            sexual=True,
            role="balanced_scavenger",
        ),
        "lobster": Species(
            key="lobster",
            display_name="Lobster",
            size=45,
            speed=2.5,
            cost_to_reproduce=130,
            sexual=True,
            role="durable_predator",
        ),
        "starfish": Species(
            key="starfish",
            display_name="Starfish",
            size=35,
            speed=1.5,
            cost_to_reproduce=100,
            sexual=False,
            role="mid_scavenger",
        ),
        "giant_isopod": Species(
            key="giant_isopod",
            display_name="Giant Isopod",
            size=55,
            speed=1.2,
            cost_to_reproduce=150,
            sexual=True,
            role="apex_scavenger",
        ),
    },
}


def get_random_species(group: str) -> Species:
    """
    Select a random species from the given group.
    Group must be one of: "plankton", "nekton", "benthos".
    """
    species_pool = SPECIES_PRESETS.get(group, SPECIES_PRESETS["plankton"])
    return random.choice(list(species_pool.values()))
