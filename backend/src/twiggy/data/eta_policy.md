# Deterministic delivery ETA policy

The dataset provides restaurant coordinates and preparation minutes, but
evaluation profiles may provide only a city and no delivery coordinates.

When an address with validated coordinates is available, use the Haversine
great-circle distance from the restaurant coordinates to those coordinates.
When the profile supplies only a city, use the arithmetic mean of the
coordinates of all restaurants in that city in the canonical dataset as the
fallback destination. Calculate travel minutes as
`ceil(distance_km / 20 * 60)` at a fixed simulated travel speed of 20 km/h.
The reported ETA is `prep_minutes + travel_minutes`.

This is a deterministic competition simulator estimate, not road-network
routing. The commerce services use this formula for restaurant listings, menus,
carts, previews, and orders; future MCP tools should reuse those services.
Never invent or persist an address for a city-only user.

