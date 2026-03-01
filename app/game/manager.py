"""
OrganismManager: Handles organism spawning, initialization, and management.
"""

from app.game.organisms import AquaticOrganism, Plankton, Nekton, Benthos
from app.game.species import Species, get_random_species, STARTING_ENERGY
from app.game.state import GameState


class OrganismManager:
    """
    Handles creation and spawning of organisms.
    """

    @staticmethod
    def spawn_organism(
        game_state: GameState,
        group: str,
        controller=None,
        species: Species | None = None,
    ) -> AquaticOrganism:
        """
        Spawn a new organism of the given group.
        If species is None, selects a random species from the group.
        All organisms spawn with identical STARTING_ENERGY.
        """
        org_id = game_state.next_organism_id
        game_state.next_organism_id += 1

        # Class mapping
        group_map = {
            "plankton": Plankton,
            "nekton": Nekton,
            "benthos": Benthos,
        }

        if group not in group_map:
            group = "plankton"

        OrgClass = group_map[group]

        # Resolve species: use provided or random from group
        if species is None:
            species = get_random_species(group)

        # Spawn with species-derived stats; identical energy for all
        organism = OrgClass(
            organism_id=org_id,
            controller=controller,
            group_belonging=group,
            species=species.key,
            size=species.size,
            speed=species.speed,
            cost_to_reproduce=species.cost_to_reproduce,
            sexual=species.sexual,
            energy=STARTING_ENERGY,
            dx=0.0,
            dy=0.0,
        )

        # Add to game state
        game_state.organisms[org_id] = organism
        game_state.organisms_by_group[group].add(org_id)

        return organism



    @staticmethod
    def get_organism(game_state: GameState, org_id: int) -> AquaticOrganism | None:
        """
        Get an organism by ID (alive or dead).
        """
        if org_id in game_state.organisms:
            return game_state.organisms[org_id]
        if org_id in game_state.dead_organisms:
            return game_state.dead_organisms[org_id]
        return None

    @staticmethod
    def get_group_organisms(
        game_state: GameState,
        group: str,
    ) -> list[AquaticOrganism]:
        """
        Get all alive organisms of a group.
        """
        org_ids = game_state.organisms_by_group.get(group, set())
        return [game_state.organisms[org_id] for org_id in org_ids]
