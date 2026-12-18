"""The range around a wall: the owner's starting rule, the wall plus and minus a half-width."""


def wall_range(wall: float, half_width_pct: float) -> tuple[float, float]:
    """Return (low, high) = wall -/+ half_width_pct percent of the wall.

    Example: a wall at 40,000 with 1.25 % gives (39,500.0, 40,500.0). The half-width is the
    `wall_half_width_pct` setting, a starting value until study M1/M2 calibrates it.
    """
    half_width = wall * half_width_pct / 100
    return (wall - half_width, wall + half_width)
