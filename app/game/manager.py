"""
OrganismManager: Handles organism spawning, initialization, and management.
"""

from app.game.organisms import AquaticOrganism, Plankton, Nekton, Benthos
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
        species: str = None,
    ) -> AquaticOrganism:
        """
        Spawn a new organism of the given group.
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

        # Default species is group name
        if species is None:
            species = group

        # Spawn with default stats
        organism = OrgClass(
            organism_id=org_id,
            controller=controller,
            species=species,
            sexual=False,  # Start as asexual (can be overridden)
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
