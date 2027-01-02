// Exercise the firmware's scheduler with a virtual clock. No USB or network.
extern "C" {
#include "bench.h"
}

#include <cstdint>
#include <iostream>
#include <string_view>
#include <stdexcept>

namespace {
bool sink(const char *record, void *context) {
    return static_cast<bool>(*static_cast<std::ostream *>(context) << record << '\n');
}

void require(bool ok) {
    if (!ok) throw std::runtime_error("scheduler invariant or output failed");
}

bool discard(const char *, void *) { return true; }

// Check what reaches the receiver, including heartbeats during a pause.
struct Counts {
    unsigned samples{}, heartbeats{}, pauses{}, resumes{};
};

bool count_events(const char *record, void *context) {
    auto &counts = *static_cast<Counts *>(context);
    const std::string_view row(record);
    if (row.find("\"event\":\"sample\"") != row.npos) ++counts.samples;
    if (row.find("\"event\":\"heartbeat\"") != row.npos) ++counts.heartbeats;
    if (row.find("\"event\":\"pause\"") != row.npos) ++counts.pauses;
    if (row.find("\"event\":\"resume\"") != row.npos) ++counts.resumes;
    return true;
}

void check_modes(bench_mode_t mode) {
    bench_t b{};
    Counts c{};
    require(bench_start(&b, 0, mode, count_events, &c));
    for (unsigned ms = 1000; ms < 170000; ms += 1000)
        require(bench_tick(&b, ms, count_events, &c));
    const bool steady = mode == BENCH_STEADY;
    require(c.heartbeats == 16 && c.pauses == (steady ? 0u : 1u) && c.resumes == 0);
    require(b.seq == (steady ? 6u : 3u));
    require(c.samples == b.seq + (mode == BENCH_REPEAT ? 1u : 0u));
    const auto before = c.samples;
    require(bench_tick(&b, 170000, count_events, &c));
    require(c.heartbeats == 17 && c.resumes == c.pauses);
    require(c.samples == before + c.resumes);
    require(b.sampled_ms == (steady ? 151000u : 170000u));
}

// After reconnect, the first tick may arrive inside or beyond the pause.
// No conversion from the previous session may reach the receiver.
void check_late_reconnect() {
    for (auto first_tick : {140000u, 170000u, 180000u}) {
        bench_t b{};
        require(bench_start(&b, 0, BENCH_REPEAT, discard, nullptr));
        require(bench_tick(&b, 1000, discard, nullptr));
        require(b.seq == 1 && b.sampled_ms == 1000);

        Counts counts{};
        const unsigned start = 2000;
        require(bench_start(&b, start, BENCH_REPEAT, count_events, &counts));
        require(bench_tick(&b, start + first_tick, count_events, &counts));
        if (first_tick < 170000) {
            require(b.paused && counts.samples == 0 && counts.heartbeats == 1);
            require(bench_tick(&b, start + 170000, count_events, &counts));
        }
        require(counts.pauses == 1 && counts.resumes == 1 && counts.samples == 1);
        require(b.session == 2 && b.seq == 2 && !b.repeated);
        require(b.sampled_ms == b.last_ms && b.sampled_ms >= start + 170000);
    }
}

// A failed write must stop the tick, even when more events are due.
struct OutputLimit {
    unsigned calls{}, fail_at{};
};

bool fail_write(const char *, void *context) {
    auto &output = *static_cast<OutputLimit *>(context);
    return ++output.calls != output.fail_at;
}

// The last legal conversion can schedule its next deadline exactly at
// UINT64_MAX. A later or backward tick must fail before the sink is called.
void check_clock_limits() {
    constexpr std::uint64_t last = UINT64_MAX - 30000;
    OutputLimit out{};
    bench_t b{};
    require(bench_start(&b, last - 1000, BENCH_STEADY, fail_write, &out));
    require(bench_tick(&b, last, fail_write, &out));
    require(b.next_sample_ms == UINT64_MAX && out.calls == 2);
    require(!bench_tick(&b, last + 1, fail_write, &out));
    require(out.calls == 2);

    bench_t late{};
    require(!bench_start(&late, last + 1, BENCH_STEADY, fail_write, &out));
    require(out.calls == 2);

    // No start may announce an online session whose first sample tick
    // would necessarily violate the tick clock bound.
    for (auto start : {last - 999, last}) {
        bench_t near_end{};
        require(!bench_start(&near_end, start, BENCH_STEADY, fail_write, &out));
        require(near_end.session == 0 && near_end.seq == 0 && out.calls == 2);
    }

    bench_t clock{};
    require(bench_start(&clock, 1000, BENCH_REPEAT, fail_write, &out));
    require(bench_tick(&clock, 2000, fail_write, &out));
    require(!bench_tick(&clock, 1999, fail_write, &out));
    require(out.calls == 4);
}

// A reconnect must not announce a session that can never emit a conversion.
// Check the last legal sequence/session values without billions of ticks.
void check_counter_limits() {
    OutputLimit out{};
    bench_t b{};
    b.seq = UINT32_MAX - 1;
    require(bench_start(&b, 0, BENCH_STEADY, fail_write, &out));
    require(bench_tick(&b, 1000, fail_write, &out));
    require(b.seq == UINT32_MAX && out.calls == 2);
    require(!bench_tick(&b, 2000, fail_write, &out));
    require(!bench_start(&b, 2000, BENCH_STEADY, fail_write, &out));
    require(b.session == 1 && b.seq == UINT32_MAX && b.last_ms == 1000 && out.calls == 2);

    bench_t last{};
    last.session = UINT32_MAX - 1;
    require(bench_start(&last, 0, BENCH_STEADY, fail_write, &out));
    require(last.session == UINT32_MAX && out.calls == 3);
    require(bench_tick(&last, 1000, fail_write, &out));
    require(!bench_start(&last, 2000, BENCH_REPEAT, fail_write, &out));
    require(last.session == UINT32_MAX && last.seq == 1 && last.last_ms == 1000 && out.calls == 4);
}

void check_write_failures() {
    // Fail each of the 25 messages in turn, including the three at 170 s.
    for (unsigned n = 1; n <= 25; ++n) {
        bench_t b{};
        OutputLimit out{0, n};
        bool ok = bench_start(&b, 0, BENCH_REPEAT, fail_write, &out);
        for (unsigned ms = 1000; ok && ms <= 170000; ms += 1000)
            ok = bench_tick(&b, ms, fail_write, &out);
        require(!ok && out.calls == n);
    }
}

// A late loop iteration must never turn the cached conversion into a new one.
void check_jitter(std::uint64_t origin, std::uint64_t step) {
    bench_t b{};
    require(bench_start(&b, origin, BENCH_REPEAT, discard, nullptr));
    for (std::uint64_t ms = 0; ms <= 172000; ms += step) {
        const auto previous = b;
        require(bench_tick(&b, origin + ms, discard, nullptr));
        if (ms >= 91000 && ms < 170000) {
            require(b.paused && previous.seq == b.seq);
            require(b.sampled_ms == previous.sampled_ms && b.temp_tenths == previous.temp_tenths);
        }
        if (ms >= 140000) require(b.repeated);
        if (ms >= 170000) require(b.resumed && !b.paused && b.sampled_ms >= origin + 170000);
    }
    require(bench_start(&b, origin + 173000, BENCH_STEADY, discard, nullptr));
    require(b.session == 2 && b.sampled_ms == 0 && !b.repeated);
}
}

int main() {
    try {
        check_late_reconnect();
        check_clock_limits();
        check_counter_limits();
        check_write_failures();
        for (auto mode : {BENCH_STEADY, BENCH_PAUSE, BENCH_REPEAT}) check_modes(mode);
        for (auto step : {1u, 17u, 113u, 997u}) {
            check_jitter(0, step);
            // Cross the 32-bit millisecond boundary using the scheduler's 64-bit clock.
            check_jitter((std::uint64_t{1} << 32) - 100000, step);
        }
        bench_t b{};
        require(bench_start(&b, 0, BENCH_REPEAT, sink, &std::cout));
        for (std::uint64_t ms = 1000; ms <= 170000; ms += 1000)
            require(bench_tick(&b, ms, sink, &std::cout));
        require(static_cast<bool>(std::cout.flush()));
    } catch (const std::exception &error) {
        std::cerr << error.what() << '\n';
        return 1;
    }
}
