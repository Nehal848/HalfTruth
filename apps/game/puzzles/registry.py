"""Registry for puzzle modules and their actions."""

from apps.game.puzzles.base import Puzzle, UnknownAction

_PUZZLES: dict[str, Puzzle] = {}
_ACTION_TO_PUZZLE: dict[str, str] = {}


def register(puzzle_instance: Puzzle) -> Puzzle:
    """Register a puzzle instance and index its declared actions."""
    if not puzzle_instance.key:
        raise ValueError("Puzzle must define a non-empty 'key'.")

    # Clean up previous action mappings if re-registering same key
    for action_name, owner_key in list(_ACTION_TO_PUZZLE.items()):
        if owner_key == puzzle_instance.key:
            del _ACTION_TO_PUZZLE[action_name]

    for action_name in puzzle_instance.actions:
        existing_owner = _ACTION_TO_PUZZLE.get(action_name)
        if existing_owner is not None and existing_owner != puzzle_instance.key:
            raise ValueError(
                f"Action '{action_name}' already registered by puzzle '{existing_owner}'."
            )
        _ACTION_TO_PUZZLE[action_name] = puzzle_instance.key

    _PUZZLES[puzzle_instance.key] = puzzle_instance
    return puzzle_instance


def unregister(key: str) -> None:
    """Remove a puzzle from the registry (intended for test-only fixtures)."""
    _PUZZLES.pop(key, None)
    for action_name, owner_key in list(_ACTION_TO_PUZZLE.items()):
        if owner_key == key:
            del _ACTION_TO_PUZZLE[action_name]


def get(key: str) -> Puzzle | None:
    """Retrieve a registered puzzle by key, or None if missing."""
    return _PUZZLES.get(key)


def get_for_action(action: str) -> Puzzle:
    """Return the puzzle owning `action`, or raise UnknownAction."""
    owner_key = _ACTION_TO_PUZZLE.get(action)
    if owner_key is None or owner_key not in _PUZZLES:
        raise UnknownAction(f"Unknown action: '{action}'.")
    return _PUZZLES[owner_key]


def all_for_mode(mode: str) -> list[Puzzle]:
    """Return all registered puzzles active for the given game mode."""
    return [p for p in _PUZZLES.values() if p.is_enabled_for_mode(mode)]


def action_table() -> dict[str, tuple[str, ...]]:
    """Return a combined mapping of action name -> allowed roles across registered puzzles."""
    table: dict[str, tuple[str, ...]] = {}
    for puzzle in _PUZZLES.values():
        table.update(puzzle.actions)
    return table


def actions_for_role(role: str) -> list[str]:
    """Return all registered action names permitted for a given role."""
    return [action for action, allowed_roles in action_table().items() if role in allowed_roles]
