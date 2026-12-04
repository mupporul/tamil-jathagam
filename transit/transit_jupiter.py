from __future__ import annotations

from models.types import BirthDetails, ChartResult
from transit.transit_saturn import TransitPlanetState, compute_transit_planet_for_engine


def compute_transit_jupiter(
    natal_birth: BirthDetails,
    natal_chart: ChartResult,
    transit_date: str,
    transit_time: str = "06:00:00",
    ayanamsa_label: str = "Lahiri / Chitrapaksha",
    use_true_node: bool = True,
    compute_timeline: bool = True,
) -> TransitPlanetState:
    """Compute independent Transit Jupiter (கோச்சார குரு) state for the chart's engine."""
    return compute_transit_planet_for_engine(
        planet_key="jupiter",
        natal_birth=natal_birth,
        natal_chart=natal_chart,
        transit_date=transit_date,
        transit_time=transit_time,
        ayanamsa_label=ayanamsa_label,
        use_true_node=use_true_node,
        compute_timeline=compute_timeline,
    )
