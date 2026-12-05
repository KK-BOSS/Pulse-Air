"""Map an AQI value to its CPCB category (boundaries are inclusive)."""
from __future__ import annotations

from typing import List, Optional

from aqi.breakpoints import BreakpointTable, Category, load_breakpoints
from aqi.health_advisory import get_advisory

# Display colours for the dashboard (the usual CPCB AQI colour scheme).
CATEGORY_COLORS = {
    "Good": "#00B050",
    "Satisfactory": "#92D050",
    "Moderate": "#FFC000",
    "Poor": "#ED7D31",
    "Very Poor": "#FF0000",
    "Severe": "#C00000",
}


def categorize(aqi: int, table: Optional[BreakpointTable] = None) -> Category:
    """Category for a whole-number AQI between 0 and 500."""
    if isinstance(aqi, bool) or not isinstance(aqi, int):
        raise ValueError(f"AQI must be a whole number, got {aqi!r}")
    table = table or load_breakpoints()
    for category in table.categories:
        if category.aqi_low <= aqi <= category.aqi_high:
            return category
    raise ValueError(f"AQI {aqi} is outside the valid range "
                     f"{table.categories[0].aqi_low}-{table.categories[-1].aqi_high}")


def all_categories(table: Optional[BreakpointTable] = None) -> List[dict]:
    """The six categories with range, colour and health advisory (for the API)."""
    table = table or load_breakpoints()
    return [
        {"name": c.name, "aqi_low": c.aqi_low, "aqi_high": c.aqi_high,
         "color": CATEGORY_COLORS.get(c.name), "advisory": get_advisory(c.name)}
        for c in table.categories
    ]