"""End-to-end home-energy demo on seeded synthetic data."""
import json
from bas_controller.home_energy import (
    HourReading, summarize_day, forecast_next_day, automation_plan, insights)

# Seeded day: morning/evening peaks, midday solar, EV in the evening.
BASE = [0.4,0.3,0.3,0.3,0.4,0.6,1.0,1.4,1.1,0.8,0.7,0.7,
        0.8,0.8,0.9,1.1,1.6,2.2,2.6,2.4,1.9,1.4,0.9,0.6]
SOLAR = [0,0,0,0,0,0,0.1,0.4,0.9,1.5,2.1,2.5,2.7,2.6,2.2,1.6,0.9,0.4,0.1,0,0,0,0,0]
day = [HourReading(h, BASE[h], SOLAR[h],
                   {"thermostat": round(BASE[h]*0.45, 2),
                    "ev_charger": 0.0, "water_heater": round(BASE[h]*0.15, 2)})
       for h in range(24)]
history = [[HourReading(h, BASE[h]*f) for h in range(24)]
           for f in (0.9, 1.0, 1.1)]

print(json.dumps(summarize_day(day), indent=1))
print("forecast peak hour kWh:", max(forecast_next_day(history).values()))
for line in insights(day):
    print("-", line)
for step in automation_plan(day, ev_kwh_needed=21.0, ev_hours=3,
                            battery_kwh=10.0):
    print("*", step["reason"])
