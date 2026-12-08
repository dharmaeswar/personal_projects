package com.dharma.mortgage.model;

/** What kind of security signal an event carries. Kept small on purpose: the feed is a triage queue, not a SIEM. */
public enum SecurityEventType {
    LOGIN_FAILURE,
    ACCESS_DENIED,
    POLICY_VIOLATION,
    SUSPICIOUS_ACTIVITY,
    DATA_EXPORT
}
