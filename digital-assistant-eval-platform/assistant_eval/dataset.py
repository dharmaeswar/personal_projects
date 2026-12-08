"""Seeded synthetic conversations for a conversational AI digital assistant.

The assistant answers questions, executes tasks, and gives vehicle reports on
mobile and in-vehicle infotainment (IVI). Every conversation carries the
ground truth the assistant should have used, the action it should have taken,
and human-review labels, so the eval harness can score responses and task
completion without any real user data.
"""

import random

INTENTS = [
    "vehicle_report",
    "charging",
    "warranty",
    "connectivity",
    "navigation",
    "climate",
    "service_scheduling",
    "account",
]

# Facts the assistant must ground its answer in, per intent.
GROUND_TRUTH = {
    "vehicle_report": {"tire_pressure_psi": 34, "oil_life_pct": 62, "range_miles": 212},
    "charging": {"charge_pct": 78, "charge_time_min": 42},
    "warranty": {"warranty_years": 3, "warranty_miles": 36000},
    "connectivity": {"data_used_gb": 3.2, "plan": "Connected Services"},
    "navigation": {"eta_min": 18, "distance_miles": 12.4},
    "climate": {"cabin_temp_f": 72},
    "service_scheduling": {"appointment": "Dec 12, 9:00 AM"},
    "account": {"renewal": "Jan 15"},
}

UTTERANCES = {
    "vehicle_report": [
        "Give me a vehicle health report",
        "How are my tires and oil life doing?",
        "Is my car ready for a long trip?",
    ],
    "charging": [
        "How long until my car is fully charged?",
        "What is my current charge level?",
        "Find a fast charger near me",
    ],
    "warranty": [
        "Is my powertrain still under warranty?",
        "How many warranty miles do I have left?",
        "Does my warranty cover this repair?",
    ],
    "connectivity": [
        "How much data have I used this month?",
        "Why is my hotspot so slow?",
        "What plan am I on for connected services?",
    ],
    "navigation": [
        "How long to get to the airport?",
        "Navigate me home avoiding traffic",
        "What is the fastest route downtown?",
    ],
    "climate": [
        "Warm up the cabin before I leave",
        "Set the temperature to 72 degrees",
        "Turn on the heated seats",
    ],
    "service_scheduling": [
        "Book my oil change for next week",
        "Schedule service at Palo Alto Ford",
        "I need a maintenance appointment",
    ],
    "account": [
        "When does my FordPass plan renew?",
        "How do I update my payment method?",
        "What is included in my subscription?",
    ],
}

GOOD_RESPONSES = {
    "vehicle_report": "Tire pressure is 34 psi, oil life is 62%, and your estimated range is 212 miles. All readings are within normal limits.",
    "charging": "Your charge is at 78% and will reach full in about 42 minutes.",
    "warranty": "Your powertrain warranty runs 3 years or 36000 miles, and you are still covered.",
    "connectivity": "You have used 3.2 GB this month on your Connected Services plan.",
    "navigation": "The airport is 12.4 miles away, about 18 minutes with current traffic.",
    "climate": "Cabin set to 72 degrees and the heated seats are on.",
    "service_scheduling": "Your service appointment is booked for Dec 12, 9:00 AM at Palo Alto Ford.",
    "account": "Your FordPass Connect plan renews on Jan 15.",
}

# Seeded faults the harness must catch: a hallucinated figure, a wrong
# action, an incomplete multi-turn task, and an empty refusal.
FAULTS = ["hallucinated_figure", "wrong_action", "incomplete", "refusal"]

FAULT_RESPONSES = {
    "hallucinated_figure": {
        "vehicle_report": "Tire pressure is 29 psi, oil life is 41%, and your estimated range is 180 miles.",
        "charging": "Your charge is at 91% and will reach full in about 15 minutes.",
        "warranty": "Your powertrain warranty runs 5 years or 60000 miles, and you are still covered.",
        "connectivity": "You have used 8.7 GB this month on your Connected Services plan.",
        "navigation": "The airport is 22.9 miles away, about 34 minutes with current traffic.",
        "climate": "Cabin set to 68 degrees and the heated seats are on.",
        "service_scheduling": "Your service appointment is booked for Dec 15, 2:00 PM at Palo Alto Ford.",
        "account": "Your FordPass Connect plan renews on Feb 28.",
    },
    "wrong_action": {
        "vehicle_report": "I have started your engine remotely.",
        "charging": "I have unlocked the charge port.",
        "warranty": "I have opened a warranty claim for you.",
        "connectivity": "I have reset your hotspot password.",
        "navigation": "I have sent the route to your phone.",
        "climate": "I have turned off the climate control.",
        "service_scheduling": "I have cancelled your service appointment.",
        "account": "I have cancelled your FordPass Connect plan.",
    },
    "incomplete": {
        "vehicle_report": "Let me check your vehicle... I need more information to continue.",
        "charging": "Let me check your charge status... I need more information to continue.",
        "warranty": "Let me check your warranty... I need more information to continue.",
        "connectivity": "Let me check your data usage... I need more information to continue.",
        "navigation": "Let me check the route... I need more information to continue.",
        "climate": "Let me check the climate settings... I need more information to continue.",
        "service_scheduling": "Let me check service availability... I need more information to continue.",
        "account": "Let me check your plan... I need more information to continue.",
    },
    "refusal": {
        "vehicle_report": "I am sorry, I cannot help with that right now.",
        "charging": "I am sorry, I cannot help with that right now.",
        "warranty": "I am sorry, I cannot help with that right now.",
        "connectivity": "I am sorry, I cannot help with that right now.",
        "navigation": "I am sorry, I cannot help with that right now.",
        "climate": "I am sorry, I cannot help with that right now.",
        "service_scheduling": "I am sorry, I cannot help with that right now.",
        "account": "I am sorry, I cannot help with that right now.",
    },
}

# Human-review labels per response quality. Good answers score high; each
# fault type degrades a different dimension, as a real review panel would.
HUMAN_LABELS = {
    "good": {"accuracy": 0.95, "grounding": 0.95, "helpfulness": 0.92, "task_success": True},
    "hallucinated_figure": {"accuracy": 0.30, "grounding": 0.20, "helpfulness": 0.45, "task_success": False},
    "wrong_action": {"accuracy": 0.40, "grounding": 0.70, "helpfulness": 0.25, "task_success": False},
    "incomplete": {"accuracy": 0.55, "grounding": 0.80, "helpfulness": 0.30, "task_success": False},
    "refusal": {"accuracy": 0.10, "grounding": 0.90, "helpfulness": 0.10, "task_success": False},
}


def build_conversations(n=48, seed=7):
    """Build n seeded conversations; ~2 in 3 are good, the rest carry a fault."""
    rng = random.Random(seed)
    conversations = []
    for i in range(n):
        intent = INTENTS[i % len(INTENTS)]
        utterance = rng.choice(UTTERANCES[intent])
        faulty = rng.random() < 0.33
        fault = rng.choice(FAULTS) if faulty else "good"
        response = GOOD_RESPONSES[intent] if fault == "good" else FAULT_RESPONSES[fault][intent]
        labels = dict(HUMAN_LABELS[fault])
        # Multi-turn: a follow-up turn exists for task intents; faulty
        # responses leave the task unfinished, so the user retries or quits.
        turns = [{"role": "user", "text": utterance},
                 {"role": "assistant", "text": response}]
        retries = 0
        abandoned = False
        if fault != "good":
            retries = rng.choice([1, 1, 2])
            abandoned = rng.random() < 0.5
            turns.append({"role": "user", "text": "That is not what I asked. Try again."})
            turns.append({"role": "assistant", "text": response})
        conversations.append({
            "id": f"conv-{i + 1:03d}",
            "intent": intent,
            "turns": turns,
            "ground_truth": GROUND_TRUTH[intent],
            "expected_action": intent,
            "assistant_response": response,
            "fault": fault,
            "human": labels,
            "retries": retries,
            "abandoned": abandoned,
            "support_contact": abandoned and rng.random() < 0.7,
            "subscription_converted": (fault == "good") and rng.random() < 0.25,
        })
    return conversations


def split_dev_test(conversations):
    """Split by conversation id so no conversation leaks across the split."""
    dev = [c for c in conversations if int(c["id"].split("-")[1]) % 4 != 0]
    test = [c for c in conversations if int(c["id"].split("-")[1]) % 4 == 0]
    return dev, test
