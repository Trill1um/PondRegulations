"""
GameEngine: Authoritative game loop that processes intents and mutates GameState.
Runs at 20 Hz.
"""

import asyncio
import logging
import time
from dataclasses import dataclass
from typing import Literal, Optional

from app.game.species import STARTING_ENERGY
from app.game.state import GameState

logger = logging.getLogger("pond.engine")


@dataclass
class Intent:
    """
    Represents a player or bot action request.
    All gameplay actions flow through intents.
    """

    type: Literal["move", "consume", "reproduce", "photosynthesize"]
    organism_id: int
    organism_group: str
    target_id: Optional[int] = None
    target_group: Optional[str] = None
    dx: float = 0.0
    dy: float = 0.0

    def __repr__(self) -> str:
        return (
            f"<Intent type={self.type} "
            f"org_id={self.organism_id} "
            f"target_id={self.target_id}>"
        )


class GameEngine:
    """
    Central game loop running at 20 Hz.
    Accepts intents via a queue.
    Processes intents FIFO and mutates GameState.
    """

    TICK_RATE = 20  # Hz
    TICK_DURATION = 1.0 / TICK_RATE  # 0.05 seconds
    MAX_INTENTS_PER_TICK = 200
    GAME_DURATION = 300  # seconds

    def __init__(self, game_state: GameState):
        self.game_state = game_state
        self.intent_queue: asyncio.Queue[Intent] = asyncio.Queue()
        self.running = True

    async def add_intent(self, intent: Intent):
        """
        Non-blocking enqueue of an intent.
        """
        await self.intent_queue.put(intent)

    async def process_intents(self):
        """
        Main game loop (20 Hz).
        Processes intents from queue and mutates game state.
        """
        logger.info("GameEngine started at 20 Hz")

        while self.running:
            t0 = time.perf_counter()

            # Check if game is over
            elapsed = time.time() - self.game_state.start_time
            if elapsed >= self.GAME_DURATION:
                self.game_state.is_active = False
                self.running = False
                logger.info(f"Game over after {elapsed:.1f}s")
                break

            # Process up to MAX_INTENTS_PER_TICK intents this tick
            for _ in range(self.MAX_INTENTS_PER_TICK):
                try:
                    intent = self.intent_queue.get_nowait()
                except asyncio.QueueEmpty:
                    break

                # Route intent to appropriate handler
                logger.debug(f"[tick={self.game_state.tick}] intent={intent.type} org={intent.organism_id} target={intent.target_id}")
                await self._route_intent(intent)

            # Increment tick
            self.game_state.tick += 1

            # Maintain tick rate
            elapsed_this_tick = time.perf_counter() - t0
            sleep_time = max(0, self.TICK_DURATION - elapsed_this_tick)
            await asyncio.sleep(sleep_time)

    async def _route_intent(self, intent: Intent):
        """
        Route an intent to the appropriate handler.
        """
        match intent.type:
            case "move":
                await self._handle_move(intent)
            case "consume":
                await self._handle_consume(intent)
            case "reproduce":
                await self._handle_reproduce(intent)
            case "photosynthesize":
                await self._handle_photosynthesize(intent)
            case _:
                logger.warning(f"Unknown intent type: {intent.type}")

    async def _handle_move(self, intent: Intent):
        """
        Handle move intent: update organism velocity and position.
        """
        org = self.game_state.organisms.get(intent.organism_id)
        if not org or not org.alive:
            return

        # Normalize input to unit circle
        dx = max(-1.0, min(1.0, intent.dx))
        dy = max(-1.0, min(1.0, intent.dy))

        mag_sq = dx * dx + dy * dy
        if mag_sq > 1e-9:
            mag = mag_sq**0.5
            dx /= mag
            dy /= mag
        else:
            dx, dy = 0.0, 0.0

        # Store velocity
        org.dx = dx
        org.dy = dy

        # Update position
        org.x += dx * org.speed
        org.y += dy * org.speed

        # Clamp to world bounds
        org.x = max(0.0, min(self.game_state.world_width, org.x))
        org.y = max(0.0, min(self.game_state.world_height, org.y))

    async def _handle_consume(self, intent: Intent):
        """
        Handle consume intent: transfer energy from target to consumer.
        """
        organism = self.game_state.organisms.get(intent.organism_id)
        if not organism or not organism.alive:
            return

        # Check if target exists (alive or dead)
        target = self.game_state.organisms.get(intent.target_id)
        target_is_dead = False

        if not target:
            target = self.game_state.dead_organisms.get(intent.target_id)
            if not target:
                return  # Target doesn't exist
            target_is_dead = True

        # Cannot consume self
        if organism.id == target.id:
            return

        # Size rule for living targets
        if not target_is_dead and organism.size <= target.size:
            return

        # Benthos can consume dead organisms without size restriction
        if target_is_dead and organism.group_belonging != "benthos":
            return

        # Calculate energy transfer
        size_ratio = organism.size / target.size
        base_damage_factor = 0.50
        energy_taken = size_ratio * base_damage_factor * target.energy

        # Clamp to available energy
        energy_taken = min(energy_taken, target.energy)

        # Apply transfer
        target.energy -= energy_taken
        organism.energy += energy_taken

        # Update group shared energy (scoring)
        self.game_state.shared_total_energy[organism.group_belonging] += energy_taken

        # Track energy gained for leaderboard (post-game stats)
        if organism.controller:
            organism.controller.total_energy_gained += energy_taken
        
        # Log consume event
        logger.info(f"[tick={self.game_state.tick}] consume org={intent.organism_id} target={intent.target_id} energy={energy_taken:.1f}")

        # Handle target death
        if target.energy <= 0:
            if target_is_dead:
                # Remove dead organism
                self.game_state.dead_organisms.pop(target.id, None)
            else:
                # Mark living organism as dead
                target.alive = False

                # Handle player reassignment if the dead organism had a controller
                if target.controller:
                    logger.info(f"[tick={self.game_state.tick}] death org={target.id} group={target.group_belonging} player={target.controller.username} killer={intent.organism_id}")
                    await self._handle_player_organism_death(target)
                else:
                    logger.info(f"[tick={self.game_state.tick}] death org={target.id} group={target.group_belonging} killer={intent.organism_id}")

                # Move organism to dead_organisms
                target.controller = None
                self.game_state.organisms.pop(target.id, None)
                self.game_state.organisms_by_group[target.group_belonging].discard(
                    target.id
                )
                self.game_state.dead_organisms[target.id] = target

    async def _handle_reproduce(self, intent: Intent):
        """
        Handle reproduce intent: asexual or sexual reproduction.
        """
        organism = self.game_state.organisms.get(intent.organism_id)
        if not organism or not organism.alive:
            return

        # Check energy requirement
        if organism.energy < organism.cost_to_reproduce:
            return

        if not organism.sexual:
            # Asexual reproduction
            await self._asexual_reproduce(organism)
        else:
            # Sexual reproduction (queue-based)
            await self._sexual_reproduce(organism)

    async def _asexual_reproduce(self, parent):
        """
        Asexual reproduction: immediate creation of offspring.
        """
        parent.energy -= parent.cost_to_reproduce

        # Create child
        from app.game.organisms import Plankton, Nekton, Benthos

        child_id = self.game_state.next_organism_id
        self.game_state.next_organism_id += 1

        group_class_map = {
            "plankton": Plankton,
            "nekton": Nekton,
            "benthos": Benthos,
        }
        OrgClass = group_class_map.get(parent.group_belonging, Plankton)

        child = OrgClass(
            organism_id=child_id,
            controller=None,  # Bot
            size=parent.size,
            species=parent.species,
            sexual=parent.sexual,
            energy=STARTING_ENERGY,
            cost_to_reproduce=parent.cost_to_reproduce,
            speed=parent.speed,
            x=parent.x + 10,
            y=parent.y + 10,
        )

        self.game_state.organisms[child_id] = child
        self.game_state.organisms_by_group[parent.group_belonging].add(child_id)

        # Check if there's a waiting player for this group who can control the newborn
        waiting_player = self.game_state.pop_waiting_player(parent.group_belonging)
        if waiting_player:
            child.controller = waiting_player
            waiting_player.controlled_organism_id = child_id
            # Player is now back in control
        
        # Log asexual reproduction
        logger.info(f"[tick={self.game_state.tick}] reproduction parent={parent.id} child={child_id} mode=asexual group={parent.group_belonging}")

    async def _sexual_reproduce(self, organism):
        """
        Sexual reproduction: queue-based matching.
        """
        species = organism.species

        # Initialize queue if needed
        if species not in self.game_state.aqua_tinder_queue:
            self.game_state.aqua_tinder_queue[species] = []

        queue = self.game_state.aqua_tinder_queue[species]

        # Try to find a mate
        mate = None
        for mate_id in queue[:]:
            mate_candidate = self.game_state.organisms.get(mate_id)
            if (
                mate_candidate
                and mate_candidate.alive
                and mate_candidate.group_belonging == organism.group_belonging
                and mate_candidate.energy >= mate_candidate.cost_to_reproduce
            ):
                mate = mate_candidate
                break

        if mate:
            # Match found
            organism.energy -= organism.cost_to_reproduce
            mate.energy -= mate.cost_to_reproduce

            # Create child
            from app.game.organisms import Plankton, Nekton, Benthos

            child_id = self.game_state.next_organism_id
            self.game_state.next_organism_id += 1

            group_class_map = {
                "plankton": Plankton,
                "nekton": Nekton,
                "benthos": Benthos,
            }
            OrgClass = group_class_map.get(organism.group_belonging, Plankton)

            child_size = (organism.size + mate.size) / 2
            child_speed = (organism.speed + mate.speed) / 2
            child_cost = (organism.cost_to_reproduce + mate.cost_to_reproduce) / 2

            child = OrgClass(
                organism_id=child_id,
                controller=None,  # Bot
                size=child_size,
                species=organism.species,
                sexual=True,
                energy=STARTING_ENERGY,
                cost_to_reproduce=child_cost,
                speed=child_speed,
                x=organism.x + 10,
                y=organism.y + 10,
            )

            self.game_state.organisms[child_id] = child
            self.game_state.organisms_by_group[organism.group_belonging].add(child_id)

            # Check if there's a waiting player for this group who can control the newborn
            waiting_player = self.game_state.pop_waiting_player(organism.group_belonging)
            if waiting_player:
                child.controller = waiting_player
                waiting_player.controlled_organism_id = child_id
                # Player is now back in control via newborn offspring

            # Remove both from queue
            queue.remove(organism.id)
            queue.remove(mate.id)
            
            # Log sexual reproduction
            logger.info(f"[tick={self.game_state.tick}] reproduction parent1={organism.id} parent2={mate.id} child={child_id} mode=sexual group={organism.group_belonging}")
        else:
            # No match: add to queue
            if organism.id not in queue:
                queue.append(organism.id)

    async def _handle_player_organism_death(self, dead_organism):
        """
        Handle reassignment when a controlled organism dies.

        Logic:
        1. Try to assign player to available bot in same group
        2. If no bot available, add player to waiting queue
        3. Log if group becomes extinct
        """
        player = dead_organism.controller
        group = dead_organism.group_belonging

        # Try to find an available unclaimed bot in the group
        available_bot = self.game_state.get_available_bot(group)

        if available_bot:
            # Bot available: immediately reassign player
            available_bot.controller = player
            player.controlled_organism_id = available_bot.id
            # Player continues playing with new organism
        else:
            # No bot available: player enters waiting/spectator state
            self.game_state.add_waiting_player(player, group)
            player.controlled_organism_id = None

            # Check if group is now entirely extinct (no organisms, no waiting players)
            living_count = len(self.game_state.organisms_by_group[group])
            if living_count == 0:
                logger.warning(f"[tick={self.game_state.tick}] group_extinct group={group}")

    async def _handle_photosynthesize(self, intent: Intent):
        """
        Handle photosynthesize intent: plankton generate energy.
        """
        organism = self.game_state.organisms.get(intent.organism_id)
        if not organism or not organism.alive:
            return

        # Only plankton can photosynthesize
        if organism.group_belonging != "plankton":
            return

        # Generate energy (15% of cost_to_reproduce per tick)
        energy_gain = organism.cost_to_reproduce * 0.15
        organism.energy += energy_gain

        # Update group shared energy (scoring)
        self.game_state.shared_total_energy[organism.group_belonging] += energy_gain

        # Track energy gained for leaderboard (post-game stats)
        if organism.controller:
            organism.controller.total_energy_gained += energy_gain
