"""Unit converter. Supports length, weight, temperature, volume, and speed conversions."""
from __future__ import annotations

CONNECTOR = {
    "name": "converter",
    "title": "Unit Converter",
    "description": "Convert between common units of length, weight, temperature, volume, and speed.",
    "note": "Supports km↔mi, m↔ft, cm↔in, kg↔lb, g↔oz, °C↔°F, L↔gal, km/h↔mph.",
}

# Each entry maps (from, to) -> multiplier.  The reverse is auto-generated.
_LINEAR: dict[tuple[str, str], float] = {
    ("km", "mi"):    0.621371,
    ("m", "ft"):     3.28084,
    ("cm", "in"):    0.393701,
    ("kg", "lb"):    2.20462,
    ("g", "oz"):     0.035274,
    ("l", "gal"):    0.264172,
    ("kmh", "mph"):  0.621371,
}

# Expand aliases so users can type "miles", "lbs", "celsius", etc.
_ALIASES: dict[str, str] = {
    "kilometer": "km", "kilometers": "km", "kilometre": "km", "kilometres": "km",
    "mile": "mi", "miles": "mi",
    "meter": "m", "meters": "m", "metre": "m", "metres": "m",
    "foot": "ft", "feet": "ft",
    "centimeter": "cm", "centimeters": "cm", "centimetre": "cm", "centimetres": "cm",
    "inch": "in", "inches": "in",
    "kilogram": "kg", "kilograms": "kg", "kilo": "kg", "kilos": "kg",
    "pound": "lb", "pounds": "lb", "lbs": "lb",
    "gram": "g", "grams": "g",
    "ounce": "oz", "ounces": "oz",
    "celsius": "c", "°c": "c",
    "fahrenheit": "f", "°f": "f",
    "liter": "l", "liters": "l", "litre": "l", "litres": "l",
    "gallon": "gal", "gallons": "gal",
    "km/h": "kmh", "kph": "kmh",
}


def _norm(unit: str) -> str:
    u = unit.strip().lower().replace(" ", "")
    return _ALIASES.get(u, u)


def _convert(value: float, src: str, dst: str) -> float:
    if src == dst:
        return value

    # Temperature special-cases
    if (src, dst) == ("c", "f"):
        return value * 9 / 5 + 32
    if (src, dst) == ("f", "c"):
        return (value - 32) * 5 / 9

    # Linear conversions
    if (src, dst) in _LINEAR:
        return value * _LINEAR[(src, dst)]
    if (dst, src) in _LINEAR:
        return value / _LINEAR[(dst, src)]

    raise ValueError(f"I don't know how to convert {src} to {dst}.")


def register(api) -> None:
    def run(args, ctx):
        value = args["value"]
        src = _norm(args["from_unit"])
        dst = _norm(args["to_unit"])
        try:
            result = _convert(float(value), src, dst)
        except ValueError as exc:
            raise api.fail(str(exc))
        formatted = f"{result:.4f}".rstrip("0").rstrip(".")
        return api.ok(f"{value} {args['from_unit']} = {formatted} {args['to_unit']}", data=float(formatted))

    api.tool(
        name="convert_unit",
        description="Convert a value between common units (length, weight, temperature, volume, speed)",
        risk="read_only", permission=None, run=run,
        preview=lambda a: f"Convert {a.get('value', '')} {a.get('from_unit', '')} to {a.get('to_unit', '')}?",
        params={
            "value": {"type": "number"},
            "from_unit": {"type": "string", "maxLength": 30},
            "to_unit": {"type": "string", "maxLength": 30},
        },
        required=("value", "from_unit", "to_unit"),
        examples=("convert 5 km to miles", "100 fahrenheit in celsius", "how many pounds is 70 kg"),
    )
