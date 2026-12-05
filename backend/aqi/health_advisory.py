"""Health statements for each AQI category.

The wording follows the "associated health impacts" column of the CPCB
National Air Quality Index. Like the breakpoint table, it was taken from a
secondary summary and must be checked against the official report.
"""
from __future__ import annotations

HEALTH_ADVISORY = {
    "Good": "Minimal impact.",
    "Satisfactory": "May cause minor breathing discomfort to sensitive people.",
    "Moderate": ("May cause breathing discomfort to people with lung disease such as asthma, "
                 "and discomfort to people with heart disease, children and older adults."),
    "Poor": ("May cause breathing discomfort to people on prolonged exposure, "
             "and discomfort to people with heart disease."),
    "Very Poor": ("May cause respiratory illness to people on prolonged exposure. "
                  "The effect may be more pronounced in people with lung and heart diseases."),
    "Severe": ("May cause respiratory impact even on healthy people, and serious health impacts "
               "on people with lung or heart disease. The health impacts may be experienced "
               "even during light physical activity."),
}


def get_advisory(category_name: str) -> str:
    try:
        return HEALTH_ADVISORY[category_name]
    except KeyError:
        raise KeyError(f"no health advisory for category '{category_name}'") from None