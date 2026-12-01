"""Seeded place data.

All places are synthetic examples created for this demo service. They are
not real Uber data, real business listings, or real addresses copied from
any provider. Coordinates are approximate points inside the named cities.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Place:
    place_id: str
    name: str
    address: str
    city: str
    category: str
    latitude: float
    longitude: float
    popularity: int  # 0-100, relative demand signal used for ranking
    provider: str  # which provider supplied this record


PLACES = [
    Place("plc-001", "Union Square", "333 Post St", "San Francisco", "shopping", 37.7880, -122.4074, 96, "uber-places"),
    Place("plc-002", "Ferry Plaza", "1 Ferry Building", "San Francisco", "market", 37.7955, -122.3937, 88, "uber-places"),
    Place("plc-003", "Golden Gate Park", "501 Stanyan St", "San Francisco", "park", 37.7694, -122.4862, 93, "uber-places"),
    Place("plc-004", "Salesforce Tower", "415 Mission St", "San Francisco", "office", 37.7897, -122.3966, 90, "uber-places"),
    Place("plc-005", "Fishermans Wharf", "2801 Leavenworth St", "San Francisco", "tourist", 37.8080, -122.4177, 91, "uber-places"),
    Place("plc-006", "Mission Dolores Park", "Dolores St & 19th St", "San Francisco", "park", 37.7596, -122.4269, 84, "uber-places"),
    Place("plc-007", "SFO International Airport", "780 S Airport Blvd", "San Francisco", "airport", 37.6213, -122.3790, 99, "uber-places"),
    Place("plc-008", "Times Square", "1560 Broadway", "New York", "tourist", 40.7580, -73.9855, 97, "uber-places"),
    Place("plc-009", "Central Park South", "59th St & 5th Ave", "New York", "park", 40.7677, -73.9719, 95, "third-party-a"),
    Place("plc-010", "Grand Central Terminal", "89 E 42nd St", "New York", "transit", 40.7527, -73.9772, 94, "uber-places"),
    Place("plc-011", "Millennium Park", "201 E Randolph St", "Chicago", "park", 41.8826, -87.6226, 89, "third-party-a"),
    Place("plc-012", "O'Hare International Airport", "10000 W O'Hare Ave", "Chicago", "airport", 41.9742, -87.9073, 98, "third-party-a"),
    Place("plc-013", "Pike Place Market", "85 Pike St", "Seattle", "market", 47.6096, -122.3422, 90, "third-party-b"),
    Place("plc-014", "Space Needle", "400 Broad St", "Seattle", "tourist", 47.6205, -122.3493, 92, "third-party-b"),
    Place("plc-015", "Downtown Austin Station", "201 E 4th St", "Austin", "transit", 30.2680, -97.7420, 76, "third-party-b"),
    Place("plc-016", "Zilker Park", "2200 Barton Springs Rd", "Austin", "park", 30.2672, -97.7726, 82, "third-party-b"),
    Place("plc-017", "Union Station", "800 N Alameda St", "Los Angeles", "transit", 34.0562, -118.2365, 87, "third-party-a"),
    Place("plc-018", "Griffith Observatory", "2800 E Observatory Rd", "Los Angeles", "tourist", 34.1184, -118.3004, 86, "third-party-a"),
]


def by_id(place_id):
    for place in PLACES:
        if place.place_id == place_id:
            return place
    return None
