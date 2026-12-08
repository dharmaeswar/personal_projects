"""Tableau KPI Dashboard Delivery.

Automates the delivery of KPI dashboards the way a Business Analytics
Advisor does it: governed KPI SQL over a claims mart, a Tableau-style
workbook spec, a Tableau Server publish step (permission groups and
extract refresh), and self-service report exports for business users.

All data is synthetic and seeded. Nothing here drives real Tableau or
Tableau Server: the workbook spec is a JSON document in Tableau's shape
and the Server publish is a local simulation of its permission and
refresh rules, so the delivery pipeline can be tested end to end.
"""
