// Single-producer / single-consumer lock-free ring buffer.
//
// The hot path between the auction intake thread and a worker thread.
// One writer, one reader, no locks: the producer only touches `head_`
// and the consumer only touches `tail_`, both cache-line padded so the
// two threads do not share a cache line. Capacity must be a power of two.
#pragma once

#include <atomic>
#include <cstddef>
#include <cstdint>
#include <new>
#include <vector>

namespace bid {

template <typename T, std::size_t Capacity>
class RingBuffer {
    static_assert((Capacity & (Capacity - 1)) == 0,
                  "RingBuffer capacity must be a power of two");

public:
    RingBuffer() : slots_(Capacity) {}

    // Producer side. False when the buffer is full; the caller decides
    // whether to retry, drop, or back off (never blocks the intake).
    bool Push(const T& item) {
        std::uint64_t head = head_.load(std::memory_order_relaxed);
        std::uint64_t tail = tail_.load(std::memory_order_acquire);
        if (head - tail >= Capacity) return false;  // full
        slots_[head & (Capacity - 1)] = item;
        head_.store(head + 1, std::memory_order_release);
        return true;
    }

    // Consumer side. False when the buffer is empty.
    bool Pop(T& item_out) {
        std::uint64_t tail = tail_.load(std::memory_order_relaxed);
        std::uint64_t head = head_.load(std::memory_order_acquire);
        if (head == tail) return false;  // empty
        item_out = slots_[tail & (Capacity - 1)];
        tail_.store(tail + 1, std::memory_order_release);
        return true;
    }

    std::size_t Size() const {
        return static_cast<std::size_t>(head_.load(std::memory_order_acquire) -
                                        tail_.load(std::memory_order_acquire));
    }

    bool Empty() const { return Size() == 0; }

private:
    std::vector<T> slots_;
    alignas(64) std::atomic<std::uint64_t> head_{0};
    alignas(64) std::atomic<std::uint64_t> tail_{0};
};

}  // namespace bid
