// Exercise the firmware's scheduler with a virtual clock. No USB or network.
extern "C" {
#include "bench.h"
}

#include <cstdint>
#include <iostream>
#include <stdexcept>

namespace {
bool sink(const char *record, void *context) {
    return static_cast<bool>(*static_cast<std::ostream *>(context) << record << '\n');
}

void require(bool ok) {
    if (!ok) throw std::runtime_error("scheduler invariant or output failed");
}

bool discard(const char *, void *) { return true; }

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
