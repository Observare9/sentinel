#pragma once

#include <stdbool.h>
#include <stdint.h>

typedef enum { BENCH_STEADY, BENCH_PAUSE, BENCH_REPEAT } bench_mode_t;

typedef struct {
    uint64_t boot;
    uint32_t session;
    uint32_t seq;
    uint64_t start_ms, last_ms, next_sample_ms, next_heartbeat_ms, sampled_ms;
    int temp_tenths;
    bench_mode_t mode;
    bool paused, repeated, resumed;
} bench_t;

// Consume each message before returning. False aborts the current trial.
typedef bool (*bench_sink_t)(const char *json, void *context);

// Zero-initialize the state. Use monotonic timestamps and leave 30 s of
// uint64_t headroom for deadlines. Session and sample counters never wrap.
// Abort the trial on any false return.
bool bench_start(bench_t *b, uint64_t now_ms, bench_mode_t mode,
                 bench_sink_t sink, void *context);
bool bench_tick(bench_t *b, uint64_t now_ms, bench_sink_t sink, void *context);
