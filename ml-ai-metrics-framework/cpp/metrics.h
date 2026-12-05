// metrics.h — C++ metrics core for ML/AI software performance.
//
// A small, dependency-free metrics framework: counters, gauges,
// histograms and timers, safe to call from many threads, with a plain
// C ABI so Python (or any other language) can bind to it. The Python
// package mlmetrics loads the shared library built from this file
// through ctypes — that is the project's Python binding for C++.
#pragma once

#include <cstddef>
#include <cstdint>

#ifdef __cplusplus
extern "C" {
#endif

typedef struct MetricsRegistry MetricsRegistry;

// Create / destroy a registry. Returns NULL on allocation failure.
MetricsRegistry* metrics_create(void);
void metrics_destroy(MetricsRegistry* reg);

// Counter: add `value` to the named counter (default 1.0).
void metrics_counter_inc(MetricsRegistry* reg, const char* name, double value);
// Gauge: set the named gauge to `value` (latest value wins).
void metrics_gauge_set(MetricsRegistry* reg, const char* name, double value);
// Histogram: record one observation (e.g. a latency in milliseconds).
void metrics_histogram_observe(MetricsRegistry* reg, const char* name, double value);
// Timer: start returns a handle; stop records the elapsed milliseconds
// into the named histogram. Handles are per-registry and monotonic.
std::uint64_t metrics_timer_start(MetricsRegistry* reg);
void metrics_timer_stop(MetricsRegistry* reg, std::uint64_t handle, const char* name);

// Snapshot: JSON describing every metric (counters, gauges, histogram
// count/sum/min/max/mean and p50/p90/p95/p99). The caller owns the
// returned string and must release it with metrics_free_string().
char* metrics_snapshot_json(MetricsRegistry* reg);
void metrics_free_string(char* s);

#ifdef __cplusplus
}
#endif
