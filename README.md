# Sentinel

**The Pi answered. How old was the reading?**

On poll 8, my Raspberry Pi returned a reading that was 30 seconds old. On poll 9, it sent the same one back. Now it was 60 seconds old.

Poll 10 looked identical if you watched the temperature. It still read 73.094 °F. But the timestamp had advanced a minute, and the reported humidity had gone from 33.88% to 33.92%. [Check those three rows](evidence/long.csv).

I wrote Sentinel to replay those replies offline. It subtracts the last reading time reported by the Pi from the time I checked it. Both times are recorded in whole seconds.

![Each dot is one poll. The oldest readings were 37 seconds in two minutes and 60 seconds in fifteen minutes.](evidence/windows.svg)

## Try it

From the project folder, run these with Python 3.10 or newer. The standard library is enough.

```sh
python windows.py
python check.py
python -m unittest
```

`windows.py` prints the summary of all three recordings, timer results for the two 30-second runs, and six start offsets for the five-second run. It also redraws the two-panel chart. `check.py` puts the five original replies next to a replay where I froze the first reading.

| Recording | Poll interval | Polls | Oldest reading | At least 60 s old |
|---|---:|---:|---:|---:|
| [2 minutes](evidence/pi.csv) | 30 s | 5 | 37 s | 0 |
| [15 minutes](evidence/long.csv) | 30 s | 31 | 60 s | 12 |
| [8 minutes](evidence/fast.csv) | 5 s | 97 | 62 s | 1 |

All 12 flagged replies in the 15-minute run landed **exactly** on the cutoff. Poll 9 came at 299 seconds with a reading stamped 239. That's 60 seconds. Change the rule from `>= 60` to `> 60` and the count drops to zero.

The collector and USB link reported up at every poll. A fresh timestamp alone can't tell me whether the sensor took a new measurement. I left the cable connected for all three recordings. I haven't tested a physical disconnect or live alert delivery here.

## What a 30-second poll can miss

I took [the same eight-minute recording](evidence/README.md#six-views-of-one-recording) and kept every sixth reply. Starting 20 seconds into the recording, the oldest reading I saw was **62 seconds**. Starting at 25 seconds, it was **37 seconds**.

Those are two ways of sampling one recording. You can check all six starting points in the last six lines of `python windows.py`.

## When the timer and the reply arrive together

At a 90-second limit, every poll in the 15-minute recording ended with a fresh reading. The [replay timer](evidence/README.md#what-counts-as-stale) still expired 11 times. Each time, the next timestamp arrived in the same recorded second. Sentinel checks the deadline first, so all 11 expired and cleared with zero seconds spent stale.

I also froze the first reading in each of the two 30-second runs. The first poll to catch it came [7 seconds past the deadline in one run and 29 seconds past in the other](evidence/README.md#fifteen-minutes-on-28-december-2026). The poll schedule accounts for the difference.

## Would you restart the timer?

In this [simulated message trace](demo.csv), the controller sends a reading stamped 61 seconds. At 140 seconds it sends that same reading again. Sentinel ignores the duplicate. With a 90-second limit, the reading expires at 151 seconds. A new reading arrives at 170.

![Simulated replay. A 60-second limit flags 49 seconds, a 90-second limit flags 19, and a 120-second limit flags none.](timeline.svg)

```sh
python sentinel.py demo.csv --explain
python compare.py demo.csv 60 90 120
```

You can also pipe a trace into `python compare.py - 60 90 120`. Each limit sees the same rows in one pass. End the stream to print the table.

After a disconnect, the replay waits for a reading from the new session. The three limits are examples. Three short recordings won't tell me where to set a field alarm.

## Replay your own trace

Save these four lines as `trace.csv` in UTF-8. Use the event format below for `sentinel.py` and `compare.py`. The files in `evidence/` are poll snapshots for `check.py` and `windows.py`.

```csv
received_s,event,sampled_s,temp_c
0,online,,
15,sample,5,22.0
95,tick,,
```

Use nonnegative whole seconds on one clock. Keep receipt times in order. Only `sample` takes a measurement time and a finite temperature in Celsius. Leave both fields empty for `online`, `offline` and `tick`. The replay stops at the last row. Add a `tick` to see what happens during silence.

```sh
python sentinel.py trace.csv --timeout 90 --fail-on-alert
python compare.py trace.csv 90 91
```

The sample arrived ten seconds late. It expires at second **95** (5 + 90). The first command reports `STALE` and exits with code **1**. In the comparison, the 90-second limit shows one gap and **zero** stale seconds because the trace ends exactly at expiry. The 91-second limit shows no gap.

With `--fail-on-alert`, exit code **0** means no alert, **1** means the replay entered `STALE` or `OFFLINE` at least once, and **2** means a command or input error. Try `python sentinel.py demo.csv --timeout 120 --fail-on-alert`. It finishes `FRESH` and still exits with **1** because of the disconnect at second 190.

## Look closer

- [Python](sentinel.py) decides when a reading expires. [Tests](test_capture.py) cover a frozen timestamp, a flat temperature and a delayed delivery.
- Run `python viewer/build.py` and open `Sentinel.html` to switch limits on the five-poll example. [JavaScript](viewer/view.html) draws the results Python calculated.
- The optional [C and C++ bench](bench/README.md) reproduces the duplicate while heartbeats continue. It runs on a desktop without a board or broker.
- Use the [MQTT broker remediation checklist](mqtt-remediation.md) to review access and TLS settings that the replay cannot verify.
