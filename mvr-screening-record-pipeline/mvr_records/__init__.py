"""MVR screening-record pipeline: order, retrieve, normalize, validate, report.

Simulates the motor-vehicle-record screening lifecycle Checkr's MVR team
owns: a screening is ordered for a driver, records are retrieved from
external data-provider sources, processed and normalized into one canonical
record, validated for data quality, and delivered in a customer report.

All providers, drivers, license numbers, and violations are synthetic and
seeded. No real DMV, driver, or screening data is used. Standard library
only at runtime.
"""
