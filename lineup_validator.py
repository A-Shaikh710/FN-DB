# ========================================
# Ship Fleet Validator Module
# ========================================

from dataclasses import dataclass
from typing import List, Dict, Tuple, Optional
from enum import Enum
import unicodedata
import re

def normalize_ship_name(name: str) -> str:
    """Normalize: lowercase + remove accents"""
    name = name.lower().strip()
    name = unicodedata.normalize('NFKD', name)
    name = ''.join([c for c in name if not unicodedata.combining(c)])
    return ' '.join(name.split())

def extract_ship_aliases(ship_name: str) -> list:
    """Extract aliases from parentheses.
    'Z-52 (Sharki)' → ['z-52 (sharki)', 'z-52', 'sharki']"""
    normalized = normalize_ship_name(ship_name)
    aliases = [normalized]

    match = re.match(r'^(.+?)\s*\((.+?)\)$', normalized)
    if match:
        aliases.append(match.group(1).strip())  # "z-52"
        aliases.append(match.group(2).strip())  # "sharki"

    return aliases

def find_ship_match(user_input: str, tier_ships: dict) -> str:
    """Find ship considering all aliases"""
    normalized_input = normalize_ship_name(user_input)

    for tier_ship in tier_ships.keys():
        ship_aliases = extract_ship_aliases(tier_ship)
        if normalized_input in ship_aliases:
            return tier_ship

    return None

class ValidationStatus(Enum):
    """Fleet validation status codes"""
    VALID = "valid"
    INSUFFICIENT_SHIPS = "insufficient_ships"
    EXCEEDS_BUDGET = "exceeds_budget"
    INVALID_SHIPS = "invalid_ships"
    DUPLICATE_SHIPS = "duplicate_ships"


@dataclass
class ValidationResult:
    """Immutable result object for fleet validation"""
    status: ValidationStatus
    is_valid: bool
    total_points: int
    ship_count: int
    message: str
    details: Dict[str, any] = None

    def __post_init__(self):
        if self.details is None:
            self.details = {}


@dataclass
class Ship:
    """Ship data model"""
    name: str
    points: int

    def __hash__(self):
        return hash(normalize_ship_name(self.name))

    def __eq__(self, other):
        if isinstance(other, Ship):
            return normalize_ship_name(self.name) == normalize_ship_name(other.name)
        return False


@dataclass
class FleetConfig:
    """Configuration for fleet validation"""
    point_budget: int
    required_ships: int = 9
    max_ships: Optional[int] = None
    allow_duplicates: bool = False

    def __post_init__(self):
        if self.point_budget <= 0:
            raise ValueError("Point budget must be positive")
        if self.required_ships <= 0:
            raise ValueError("Required ships must be positive")
        if self.max_ships and self.max_ships < self.required_ships:
            raise ValueError("Max ships cannot be less than required ships")


class FleetValidator:
    """
    Professional ship fleet validator with comprehensive validation logic.
    Handles 44+ different ships with points-based system.
    Includes fuzzy matching for ship names (accent-insensitive).
    """

    def __init__(self, available_ships: List[Ship], config: FleetConfig):
        """
        Initialize validator with available ships and configuration.

        Args:
            available_ships: List of all available Ship objects
            config: FleetConfig with validation parameters
        """
        # Create lookup dicts - with alias support and fuzzy matching
        self.available_ships = {}
        self.ship_aliases = {}
        self.ship_name_map = {}

        for ship in available_ships:
            normalized_name = normalize_ship_name(ship.name)
            self.available_ships[normalized_name] = ship
            self.ship_name_map[normalized_name] = ship.name

            # ✅ NEW: Use extract_ship_aliases() for ALL variants
            aliases = extract_ship_aliases(ship.name)

            # Map all aliases to the normalized full name
            for alias in aliases:
                if alias != normalized_name:
                    self.ship_aliases[alias] = normalized_name

        self.config = config

    def validate(self, selected_ship_names: List[str]) -> ValidationResult:
        """
        Validate a fleet selection against all constraints.

        Args:
            selected_ship_names: List of ship names to validate

        Returns:
            ValidationResult with detailed validation information
        """
        # Step 1: Normalize and deduplicate input
        selected_normalized = [normalize_ship_name(name) for name in selected_ship_names]

        # Step 2: Check for duplicates (if not allowed)
        if not self.config.allow_duplicates:
            duplicate_check = self._check_duplicates(selected_normalized)
            if not duplicate_check:
                return ValidationResult(
                    status=ValidationStatus.DUPLICATE_SHIPS,
                    is_valid=False,
                    total_points=0,
                    ship_count=0,
                    message="Fleet contains duplicate ships",
                    details={"duplicates": self._find_duplicates(selected_normalized)}
                )

        # Step 3: Verify all ships exist (with alias support and fuzzy matching)
        resolved_ships = []
        invalid_ships = []

        for original_name, ship_name in zip(selected_ship_names, selected_normalized):
            # ✅ Use find_ship_match for better matching
            matched_ship = find_ship_match(original_name, self.available_ships)

            if matched_ship:
                resolved_ships.append(matched_ship)
            else:
                invalid_ships.append(original_name)

        if invalid_ships:
            return ValidationResult(
                status=ValidationStatus.INVALID_SHIPS,
                is_valid=False,
                total_points=0,
                ship_count=len(selected_normalized),
                message=f"Unknown ships in selection: {', '.join(invalid_ships)}",
                details={"invalid_ships": invalid_ships}
            )

        # Step 4: Calculate totals
        total_points = self._calculate_total_points(resolved_ships)
        ship_count = len(resolved_ships)

        # Step 5: Validate ship count
        if ship_count < self.config.required_ships:
            return ValidationResult(
                status=ValidationStatus.INSUFFICIENT_SHIPS,
                is_valid=False,
                total_points=total_points,
                ship_count=ship_count,
                message=f"Lineup requires {self.config.required_ships} ships, got {ship_count}",
                details={
                    "required": self.config.required_ships,
                    "provided": ship_count,
                    "shortfall": self.config.required_ships - ship_count
                }
            )

        # Step 6: Validate budget
        if total_points > self.config.point_budget:
            return ValidationResult(
                status=ValidationStatus.EXCEEDS_BUDGET,
                is_valid=False,
                total_points=total_points,
                ship_count=ship_count,
                message=f"Fleet exceeds budget: {total_points}/{self.config.point_budget} points",
                details={
                    "budget": self.config.point_budget,
                    "total": total_points,
                    "overage": total_points - self.config.point_budget
                }
            )

        # Step 7: All checks passed
        return ValidationResult(
            status=ValidationStatus.VALID,
            is_valid=True,
            total_points=total_points,
            ship_count=ship_count,
            message=f"Valid lineup: {ship_count} ships, {total_points}/{self.config.point_budget} points",
            details={
                "remaining_budget": self.config.point_budget - total_points,
                "ships": [self.available_ships[s].name for s in resolved_ships]
            }
        )

    def get_suggestions(self, selected_ship_names: List[str]) -> Dict[str, any]:
        """Provide helpful suggestions to fix an invalid fleet."""
        result = self.validate(selected_ship_names)

        if result.status == ValidationStatus.VALID:
            return {"message": "Fleet is already valid", "suggestions": []}

        suggestions = []

        if result.status == ValidationStatus.INSUFFICIENT_SHIPS:
            cheapest = self._get_cheapest_ships(
                self.config.required_ships - result.ship_count
            )
            suggestions.append({
                "type": "add_ships",
                "message": f"Add {self.config.required_ships - result.ship_count} more ships",
                "recommendations": cheapest
            })

        elif result.status == ValidationStatus.EXCEEDS_BUDGET:
            overage = result.details["overage"]
            removable = self._get_ships_to_remove(selected_ship_names, overage)
            suggestions.append({
                "type": "remove_ships",
                "message": f"Remove ships totaling at least {overage} points",
                "recommendations": removable
            })

        return {
            "status": result.status.value,
            "suggestions": suggestions
        }

    # ========== PRIVATE HELPER METHODS ==========

    def _check_duplicates(self, ships: List[str]) -> bool:
        """Check if fleet contains no duplicates"""
        return len(ships) == len(set(ships))

    def _find_duplicates(self, ships: List[str]) -> List[str]:
        """Find duplicate ship names"""
        seen = set()
        duplicates = []
        for ship in ships:
            if ship in seen and ship not in duplicates:
                duplicates.append(ship)
            seen.add(ship)
        return duplicates

    def _check_invalid_ships(self, ships: List[str]) -> List[str]:
        """Check for unknown ships"""
        return [ship for ship in ships if ship not in self.available_ships]

    def _calculate_total_points(self, ships: List[str]) -> int:
        """Calculate total points for ships"""
        return sum(self.available_ships[ship].points for ship in ships)

    def _get_cheapest_ships(self, count: int) -> List[Tuple[str, int]]:
        """Get cheapest N ships"""
        sorted_ships = sorted(
            self.available_ships.items(),
            key=lambda x: x[1].points
        )
        return [(ship.name, ship.points) for _, ship in sorted_ships[:count]]

    def _get_ships_to_remove(self, current_ships: List[str], points_to_remove: int):
        """Suggest ships to remove to stay within budget"""
        ships_with_points = []
        for name in current_ships:
            normalized = normalize_ship_name(name)
            if normalized in self.available_ships:
                ships_with_points.append((
                    self.available_ships[normalized].name,
                    self.available_ships[normalized].points
                ))

        # Sort by points descending (remove high-value ships first)
        sorted_ships = sorted(ships_with_points, key=lambda x: x[1], reverse=True)

        accumulated = 0
        removable = []
        for name, points in sorted_ships:
            if accumulated >= points_to_remove:
                break
            removable.append((name, points))
            accumulated += points

        return removable