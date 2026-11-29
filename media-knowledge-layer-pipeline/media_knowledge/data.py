"""Seeded synthetic catalog data for the media knowledge layer.

All titles, people, contracts and events are invented. No real Paramount,
Skydance, or other studio catalog data is used, and nothing here describes
a real platform's content or rights.
"""

TITLES = [
    {"title_id": "T001", "title": "Harbor Lights", "kind": "series", "genre": "drama",
     "year": 2024, "studio": "North Pier Studios",
     "synopsis": "A harbor master and her estranged brother rebuild a family ferry business while a storm season tests the town."},
    {"title_id": "T002", "title": "The Long Signal", "kind": "film", "genre": "thriller",
     "year": 2025, "studio": "North Pier Studios",
     "synopsis": "A radio operator intercepts a coded broadcast and must decide who to trust before the signal repeats."},
    {"title_id": "T003", "title": "Second Harvest", "kind": "series", "genre": "drama",
     "year": 2023, "studio": "Fieldstone Pictures",
     "synopsis": "Two farming families share one valley, one water right, and a harvest that cannot feed them both."},
    {"title_id": "T004", "title": "Orbit Dogs", "kind": "series", "genre": "comedy",
     "year": 2025, "studio": "Comet Works",
     "synopsis": "A retired astronaut runs a shelter for rescue dogs that keep escaping into a decommissioned space center."},
    {"title_id": "T005", "title": "The Cartographer", "kind": "film", "genre": "drama",
     "year": 2024, "studio": "Fieldstone Pictures",
     "synopsis": "A mapmaker hired to chart a disputed border discovers the maps themselves are the dispute."},
    {"title_id": "T006", "title": "Night Shift Bakery", "kind": "series", "genre": "comedy",
     "year": 2023, "studio": "Comet Works",
     "synopsis": "A night-shift bakery crew solves neighborhood mysteries between batches, one loaf at a time."},
    {"title_id": "T007", "title": "Static", "kind": "film", "genre": "thriller",
     "year": 2026, "studio": "North Pier Studios",
     "synopsis": "A sound engineer cleaning up an old recording hears a voice that was never in the room."},
    {"title_id": "T008", "title": "River Court", "kind": "series", "genre": "drama",
     "year": 2026, "studio": "Fieldstone Pictures",
     "synopsis": "A small-town judge balances the law against the people she has known her whole life."},
    {"title_id": "T009", "title": "Paper Rockets", "kind": "film", "genre": "comedy",
     "year": 2024, "studio": "Comet Works",
     "synopsis": "Three friends build a rocket from scrap to win a county fair and end up launching a town's hopes with it."},
    {"title_id": "T010", "title": "The Winter Ledger", "kind": "film", "genre": "thriller",
     "year": 2025, "studio": "Fieldstone Pictures",
     "synopsis": "An auditor finds a second set of books in a ski resort and the numbers point at the owner."},
    {"title_id": "T011", "title": "Blue Hour", "kind": "series", "genre": "drama",
     "year": 2025, "studio": "North Pier Studios",
     "synopsis": "A lighthouse keeper and a ferry captain trade letters across a strait neither can cross in winter."},
    {"title_id": "T012", "title": "Game Night", "kind": "film", "genre": "comedy",
     "year": 2026, "studio": "Comet Works",
     "synopsis": "A board-game championship collapses into chaos when the trophy goes missing an hour before the final."},
]

# Talent as it arrives from the HR/casting system (source A).
TALENT_A = [
    {"person_id": "P01", "name": "Ana Ruiz", "role": "actor"},
    {"person_id": "P02", "name": "Marcus Bell", "role": "director"},
    {"person_id": "P03", "name": "Priya Nair", "role": "writer"},
    {"person_id": "P04", "name": "Tom Okafor", "role": "actor"},
    {"person_id": "P05", "name": "Elena Marsh", "role": "producer"},
    {"person_id": "P06", "name": "David Chen", "role": "director"},
    {"person_id": "P07", "name": "Sofia Lindt", "role": "actor"},
    {"person_id": "P08", "name": "James Whitfield", "role": "writer"},
]

# Talent as it arrives from the credits feed (source B): same people, variant spellings.
TALENT_B = [
    {"credit_id": "C101", "name": "Ana M. Ruiz", "role": "actor"},
    {"credit_id": "C102", "name": "Marcus Bell", "role": "director"},
    {"credit_id": "C103", "name": "Priya Nair", "role": "writer"},
    {"credit_id": "C104", "name": "Tom Okafor", "role": "actor"},
    {"credit_id": "C105", "name": "Elena Marsh", "role": "producer"},
    {"credit_id": "C106", "name": "D. Chen", "role": "director"},
    {"credit_id": "C107", "name": "Sofia Lindt", "role": "actor"},
    {"credit_id": "C108", "name": "J. Whitfield", "role": "writer"},
]

# Title -> talent credits (person_id from source A).
CREDITS = [
    ("T001", "P01", "actor"), ("T001", "P02", "director"), ("T001", "P03", "writer"),
    ("T002", "P04", "actor"), ("T002", "P06", "director"),
    ("T003", "P07", "actor"), ("T003", "P08", "writer"), ("T003", "P05", "producer"),
    ("T004", "P01", "actor"), ("T004", "P06", "director"),
    ("T005", "P03", "writer"), ("T005", "P02", "director"),
    ("T006", "P07", "actor"), ("T006", "P05", "producer"),
    ("T007", "P04", "actor"), ("T007", "P06", "director"),
    ("T008", "P07", "actor"), ("T008", "P08", "writer"),
    ("T009", "P01", "actor"), ("T009", "P02", "director"),
    ("T010", "P04", "actor"), ("T010", "P03", "writer"),
    ("T011", "P01", "actor"), ("T011", "P05", "producer"),
    ("T012", "P07", "actor"), ("T012", "P06", "director"),
]

RIGHTS = [
    {"contract_id": "R01", "title_id": "T001", "territory": "US", "rights_type": "streaming",
     "window_start": "2024-03-01", "window_end": "2027-02-28", "financial_terms": "MG $1.2M, rev share 60/40"},
    {"contract_id": "R02", "title_id": "T001", "territory": "UK", "rights_type": "broadcast",
     "window_start": "2024-06-01", "window_end": "2026-05-31", "financial_terms": "Flat fee $400K"},
    {"contract_id": "R03", "title_id": "T002", "territory": "US", "rights_type": "streaming",
     "window_start": "2025-01-15", "window_end": "2028-01-14", "financial_terms": "MG $2.0M, rev share 55/45"},
    {"contract_id": "R04", "title_id": "T003", "territory": "US", "rights_type": "streaming",
     "window_start": "2023-09-01", "window_end": "2026-08-31", "financial_terms": "MG $900K, rev share 65/35"},
    {"contract_id": "R05", "title_id": "T005", "territory": "US", "rights_type": "streaming",
     "window_start": "2024-05-01", "window_end": "2026-04-30", "financial_terms": "Flat fee $750K"},
    {"contract_id": "R06", "title_id": "T008", "territory": "US", "rights_type": "streaming",
     "window_start": "2026-02-01", "window_end": "2029-01-31", "financial_terms": "MG $1.5M, rev share 60/40"},
    # Deliberately broken row: end before start, so the quality checks have something real to catch.
    {"contract_id": "R07", "title_id": "T007", "territory": "US", "rights_type": "streaming",
     "window_start": "2026-09-01", "window_end": "2026-03-01", "financial_terms": "MG $800K, rev share 50/50"},
]

# Real-time style event feed: metadata updates and rights changes arriving after the batch load.
EVENTS = [
    {"event_id": "E1", "event_type": "title_update", "title_id": "T007",
     "payload": {"year": 2026}, "event_time": "2026-11-29T08:05:00"},
    {"event_id": "E2", "event_type": "rights_extension", "title_id": "T003",
     "payload": {"contract_id": "R04", "window_end": "2027-08-31"}, "event_time": "2026-11-29T08:10:00"},
    {"event_id": "E3", "event_type": "credit_add", "title_id": "T011",
     "payload": {"person_id": "P03", "role": "writer"}, "event_time": "2026-11-29T08:12:00"},
    {"event_id": "E4", "event_type": "title_update", "title_id": "T012",
     "payload": {"genre": "comedy"}, "event_time": "2026-11-29T08:15:00"},
    # Bad event: unknown title, so the pipeline must quarantine it, not crash.
    {"event_id": "E5", "event_type": "title_update", "title_id": "T999",
     "payload": {"year": 2026}, "event_time": "2026-11-29T08:20:00"},
    {"event_id": "E6", "event_type": "rights_extension", "title_id": "T005",
     "payload": {"contract_id": "R05", "window_end": "2027-04-30"}, "event_time": "2026-11-29T08:22:00"},
]
