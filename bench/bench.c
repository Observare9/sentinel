#include "bench.h"

#include <inttypes.h>
#include <stdio.h>

static bool emit(const bench_t *b, uint64_t now, const char *event, bool sample,
                 bench_sink_t sink, void *context)
{
    char fields[80] = "";
    if (sample) {
        unsigned magnitude = b->temp_tenths < 0 ? 0u - (unsigned)b->temp_tenths
                                                : (unsigned)b->temp_tenths;
        int n = snprintf(fields, sizeof fields,
                         ",\"sampled_ms\":%" PRIu64 ",\"temp_c\":%s%u.%u",
                         b->sampled_ms, b->temp_tenths < 0 ? "-" : "",
                         magnitude / 10, magnitude % 10);
        if (n < 0 || (size_t)n >= sizeof fields) return false;
    }
    char json[256];
    int n = snprintf(json, sizeof json,
                     "{\"boot\":\"%016" PRIx64 "\",\"session\":%" PRIu32
                     ",\"seq\":%" PRIu32 ",\"event\":\"%s\",\"uptime_ms\":%" PRIu64
                     ",\"source\":\"synthetic\"%s}",
                     b->boot, b->session, b->seq, event, now, fields);
    return n > 0 && (size_t)n < sizeof json && sink(json, context);
}

bool bench_start(bench_t *b, uint64_t now, bench_mode_t mode,
                 bench_sink_t sink, void *context)
{
    // A reconnect starts a new trial. Never replay a previous session's sample.
    if (!b || !sink || b->session == UINT32_MAX || b->seq == UINT32_MAX ||
        now < b->last_ms ||
        // Leave room for the first conversion and its next deadline.
        now > UINT64_MAX - 31000 ||
        (mode != BENCH_STEADY && mode != BENCH_PAUSE && mode != BENCH_REPEAT))
        return false;
    *b = (bench_t){
        .boot = b->boot, .session = b->session + 1, .seq = b->seq,
        .start_ms = now, .last_ms = now, .next_sample_ms = now + 1000,
        .next_heartbeat_ms = now + 10000, .mode = mode,
    };
    return emit(b, now, "online", false, sink, context);
}

bool bench_tick(bench_t *b, uint64_t now, bench_sink_t sink, void *context)
{
    if (!b || !sink || b->session == 0 || now < b->last_ms ||
        now > UINT64_MAX - 30000 || b->seq == UINT32_MAX)
        return false;
    b->last_ms = now;
    uint64_t elapsed = now - b->start_ms;
    if (b->mode != BENCH_STEADY && !b->resumed) {
        if (elapsed >= 91000 && !b->paused) {
            b->paused = true;
            if (!emit(b, now, "pause", false, sink, context)) return false;
        }
        if (elapsed >= 170000) {
            b->paused = false;
            b->resumed = true;
            b->next_sample_ms = now;
            if (!emit(b, now, "resume", false, sink, context)) return false;
        } else if (b->mode == BENCH_REPEAT && elapsed >= 140000 &&
                   !b->repeated && b->sampled_ms != 0) {
            b->repeated = true;
            if (!emit(b, now, "sample", true, sink, context)) return false;
        }
    }
    if (!b->paused && now >= b->next_sample_ms) {
        // Deterministic signal. Only a new conversion advances the sample clock.
        static const int tenths[] = {221, 223, 224, 226, 222};
        b->temp_tenths = tenths[b->seq % (sizeof tenths / sizeof tenths[0])];
        b->seq++;
        b->sampled_ms = now;
        b->next_sample_ms = now + 30000;
        if (!emit(b, now, "sample", true, sink, context)) return false;
    }
    if (now >= b->next_heartbeat_ms) {
        b->next_heartbeat_ms = now + 10000;
        if (!emit(b, now, "heartbeat", false, sink, context)) return false;
    }
    return true;
}
