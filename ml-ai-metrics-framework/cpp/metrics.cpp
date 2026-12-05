// metrics.cpp — implementation of the C++ metrics core.
//
// Design notes:
// - One mutex guards the registry; histogram observations are appended
//   to a vector per metric, so percentiles are exact, not estimated.
// - Percentiles use the nearest-rank method over the sorted samples.
// - Timers use std::chrono::steady_clock, so wall-clock jumps cannot
//   corrupt a measurement. A stopped handle is removed; stopping an
//   unknown handle is a no-op, never a crash.
// - The snapshot is built as JSON by hand (no JSON dependency) with
//   fixed 6-decimal formatting, so the Python side can parse it with
//   the standard json module.
#include "metrics.h"

#include <algorithm>
#include <chrono>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <map>
#include <mutex>
#include <string>
#include <unordered_map>
#include <vector>

namespace {

struct Histogram {
    std::vector<double> samples;
    double sum = 0.0;
    double min_v = 0.0;
    double max_v = 0.0;
};

double percentile(const std::vector<double>& sorted, double q) {
    if (sorted.empty()) return 0.0;
    std::size_t n = sorted.size();
    // Nearest-rank: rank = ceil(q * n), 1-based, converted to a 0-based index.
    std::size_t idx = static_cast<std::size_t>(q * static_cast<double>(n) + 0.999999999);
    if (idx == 0) idx = 1;
    if (idx > n) idx = n;
    return sorted[idx - 1];
}

std::string json_escape(const std::string& s) {
    std::string out;
    for (char c : s) {
        if (c == '"' || c == '\\') { out += '\\'; out += c; }
        else if (static_cast<unsigned char>(c) < 0x20) {
            char buf[8];
            std::snprintf(buf, sizeof buf, "\\u%04x", c);
            out += buf;
        } else out += c;
    }
    return out;
}

}  // namespace

struct MetricsRegistry {
    std::mutex mu;
    std::map<std::string, double> counters;
    std::map<std::string, double> gauges;
    std::map<std::string, Histogram> histograms;
    std::unordered_map<std::uint64_t, std::chrono::steady_clock::time_point> timers;
    std::uint64_t next_handle = 1;
};

extern "C" {

MetricsRegistry* metrics_create(void) {
    try { return new MetricsRegistry(); } catch (...) { return nullptr; }
}

void metrics_destroy(MetricsRegistry* reg) { delete reg; }

void metrics_counter_inc(MetricsRegistry* reg, const char* name, double value) {
    if (!reg || !name) return;
    std::lock_guard<std::mutex> lock(reg->mu);
    reg->counters[std::string(name)] += value;
}

void metrics_gauge_set(MetricsRegistry* reg, const char* name, double value) {
    if (!reg || !name) return;
    std::lock_guard<std::mutex> lock(reg->mu);
    reg->gauges[std::string(name)] = value;
}

void metrics_histogram_observe(MetricsRegistry* reg, const char* name, double value) {
    if (!reg || !name) return;
    std::lock_guard<std::mutex> lock(reg->mu);
    Histogram& h = reg->histograms[std::string(name)];
    if (h.samples.empty()) { h.min_v = value; h.max_v = value; }
    if (value < h.min_v) h.min_v = value;
    if (value > h.max_v) h.max_v = value;
    h.samples.push_back(value);
    h.sum += value;
}

std::uint64_t metrics_timer_start(MetricsRegistry* reg) {
    if (!reg) return 0;
    std::lock_guard<std::mutex> lock(reg->mu);
    std::uint64_t handle = reg->next_handle++;
    reg->timers[handle] = std::chrono::steady_clock::now();
    return handle;
}

void metrics_timer_stop(MetricsRegistry* reg, std::uint64_t handle, const char* name) {
    if (!reg || !name || handle == 0) return;
    auto end = std::chrono::steady_clock::now();
    std::chrono::steady_clock::time_point start;
    {
        std::lock_guard<std::mutex> lock(reg->mu);
        auto it = reg->timers.find(handle);
        if (it == reg->timers.end()) return;  // unknown handle: no-op
        start = it->second;
        reg->timers.erase(it);
    }
    double ms = std::chrono::duration<double, std::milli>(end - start).count();
    metrics_histogram_observe(reg, name, ms);
}

char* metrics_snapshot_json(MetricsRegistry* reg) {
    std::string out = "{\"counters\":{";
    bool first = true;
    if (reg) {
        std::lock_guard<std::mutex> lock(reg->mu);
        for (const auto& kv : reg->counters) {
            if (!first) out += ",";
            first = false;
            char buf[64];
            std::snprintf(buf, sizeof buf, "\"%s\":%.6f", json_escape(kv.first).c_str(), kv.second);
            out += buf;
        }
        out += "},\"gauges\":{";
        first = true;
        for (const auto& kv : reg->gauges) {
            if (!first) out += ",";
            first = false;
            char buf[64];
            std::snprintf(buf, sizeof buf, "\"%s\":%.6f", json_escape(kv.first).c_str(), kv.second);
            out += buf;
        }
        out += "},\"histograms\":{";
        first = true;
        for (const auto& kv : reg->histograms) {
            if (!first) out += ",";
            first = false;
            const Histogram& h = kv.second;
            std::vector<double> sorted = h.samples;
            std::sort(sorted.begin(), sorted.end());
            double mean = h.samples.empty() ? 0.0 : h.sum / static_cast<double>(h.samples.size());
            char buf[512];
            std::snprintf(buf, sizeof buf,
                "\"%s\":{\"count\":%zu,\"sum\":%.6f,\"min\":%.6f,\"max\":%.6f,"
                "\"mean\":%.6f,\"p50\":%.6f,\"p90\":%.6f,\"p95\":%.6f,\"p99\":%.6f}",
                json_escape(kv.first).c_str(), h.samples.size(), h.sum,
                h.samples.empty() ? 0.0 : h.min_v,
                h.samples.empty() ? 0.0 : h.max_v, mean,
                percentile(sorted, 0.50), percentile(sorted, 0.90),
                percentile(sorted, 0.95), percentile(sorted, 0.99));
            out += buf;
        }
        out += "}}";
    } else {
        out += "},\"gauges\":{},\"histograms\":{}}";
    }
    char* s = static_cast<char*>(std::malloc(out.size() + 1));
    if (!s) return nullptr;
    std::memcpy(s, out.c_str(), out.size() + 1);
    return s;
}

void metrics_free_string(char* s) { std::free(s); }

}  // extern "C"
