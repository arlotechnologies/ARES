"""Google Maps connector: directions, traffic, place search, and navigation."""
from __future__ import annotations

import urllib.parse
import webbrowser

CONNECTOR = {
    "name": "maps",
    "title": "Google Maps",
    "description": "Find places, navigate routes, and check directions on Google Maps.",
    "note": "Launches directly in your browser or default maps application.",
}


def register(api) -> None:
    def search_place(args, ctx):
        place = args["query"].strip()
        encoded = urllib.parse.quote(place)
        webbrowser.open(f"https://www.google.com/maps/search/?api=1&query={encoded}")
        return api.ok(f"Showing '{place}' on Google Maps.")

    def directions(args, ctx):
        origin = args.get("origin", "").strip()
        destination = args["destination"].strip()
        enc_dest = urllib.parse.quote(destination)
        if origin:
            enc_orig = urllib.parse.quote(origin)
            url = f"https://www.google.com/maps/dir/?api=1&origin={enc_orig}&destination={enc_dest}"
            msg = f"Getting directions from {origin} to {destination} on Google Maps."
        else:
            url = f"https://www.google.com/maps/dir/?api=1&destination={enc_dest}"
            msg = f"Getting directions to {destination} on Google Maps."
        webbrowser.open(url)
        return api.ok(msg)

    api.tool(
        name="maps_search",
        description="Search for a location, cafe, restaurant, or landmark on Google Maps",
        risk="read_only",
        permission="browser",
        run=search_place,
        preview=lambda a: f"Search Google Maps for '{a.get('query')}'?",
        params={"query": {"type": "string", "maxLength": 150}},
        required=("query",),
        examples=("find nearest coffee shop on maps", "show eiffel tower on maps"),
    )

    api.tool(
        name="maps_directions",
        description="Get driving or transit directions between locations on Google Maps",
        risk="read_only",
        permission="browser",
        run=directions,
        preview=lambda a: f"Get directions to '{a.get('destination')}'" + (f" from '{a.get('origin')}'?" if a.get('origin') else "?"),
        params={"destination": {"type": "string", "maxLength": 150}, "origin": {"type": "string", "maxLength": 150}},
        required=("destination",),
        examples=("directions to central park", "how to get to airport from home on maps"),
    )

