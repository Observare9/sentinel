# Five polls on 26 December 2026

I took five snapshots of the metrics exporter on a Raspberry Pi 3 B+ connected over USB to an ESP32 with an SHT31 temperature and humidity sensor. The collector reported success and USB present at each poll. The first and last polls were 120 seconds apart.

[Open the five rows](pi.csv) · [Check the arithmetic](../check.py)

| Poll (s) | Last reading (s) | Age (s) | °F | Relative humidity (%) |
|---:|---:|---:|---:|---:|
| 7 | 0 | 7 | 69.494 | 31.95 |
| 37 | 0 | 37 | 69.494 | 31.95 |
| 67 | 60 | 7 | 69.512 | 31.97 |
| 97 | 60 | 37 | 69.512 | 31.97 |
| 127 | 120 | 7 | 69.476 | 32.01 |

The capture script requested `/metrics` on the Pi. It recorded the Pi's clock after each response and read `sentinel_last_reading_timestamp_seconds` from the exporter. Both times are whole seconds. I subtracted the first reading time from **both** columns. That keeps the seven seconds of age already present at the first poll.

I kept all five rows. I renamed the two time fields, wrote the true flags as 1 and kept the recorded temperatures and humidity. The collector converted Celsius to Fahrenheit. The decimal places show the conversion, not the sensor's accuracy. Absolute timestamps and machine identifiers stay private.

## What the rows can tell us

The last-reading time advanced twice. The largest age I saw **at a poll** was 37 seconds. The capture doesn't tell us the peak between polls, when the sensor physically made each conversion, or what happens during an outage. A collector that stamps cached values with the current time could fool this check.

## What I changed for the test

In the frozen replay I held the first reading time, temperature and humidity constant. I left the five poll times and status flags alone. The 90-second deadline falls between polls. The first poll that can reveal it is at 97 seconds. If you reset the timer every time a poll succeeds, you miss the freeze.

The replay starts an assumed session at zero. The Pi capture contains no broker session history. The separate [message trace](../demo.csv) is entirely synthetic and uses Celsius. No phone alert or hardware fault was tested.

## Fifteen minutes on 28 December 2026

The [second recording](long.csv) used the same exporter and column mapping. All 31 polls returned both measurements and positive collector and serial flags across 900 seconds. The first reading already had 59 seconds on the clock when I polled. I kept that offset in the CSV. Each panel in the [chart](windows.svg) instead starts at its first poll.

| Window | First three poll times | Frozen reading first seen stale | Past 90 s deadline | Since first poll |
|---|---|---|---|---|
| 2 minutes | 7, 37, 67 s | 97 s | 7 s | 90 s |
| 15 minutes | 59, 89, 119 s | 119 s | 29 s | 60 s |

The times in the first two numeric columns start at the first reported reading in each file. The freeze is synthetic. The two ages at the first poll are measured. The exporter timestamps and poll clocks are whole seconds, so events in the same second can be ambiguous. Each decision uses only the rows available at that poll.

Run `python windows.py` from the project root to regenerate the chart and summaries. The separate offline alert preview uses an older rule that expires a timestamp once its age exceeds 120 seconds. This comparison uses a 90-second example with expiry at equality.

## What counts as stale?

The capture summary counts the reported ages directly. The timer summary counts the replay's state after processing that row. These can differ if an exporter returns an older timestamp after a newer one: the age is still observed, but the replay ignores the out-of-order timestamp. The replay also runs a timer between rows. It expires the last reading **before** it handles a new arrival at the same second.

| Capture | Limit | Stale after poll | Timer expirations | Cleared in same second | Modeled seconds stale |
|---|---:|---:|---:|---:|---:|
| Short | 60 s | 0 | 2 | 0 | 14 |
| Short | 90 s | 0 | 0 | 0 | 0 |
| Long | 60 s | 12 | 16 | 0 | 446 |
| Long | 90 s | 0 | 11 | 11 | 0 |

For example, in the longer recording the reading stamped 239 expires at 329 with a 90-second limit. That very poll delivers a timestamp of 299. The timer expires, then the new reading clears it immediately. No time elapses between those two transitions in this model.

The 60-second run ends on a deadline. I stop counting at the last poll and leave that interval open. The modeled seconds describe how long a timer would consider its last known reading stale. They don't measure equipment downtime or count messages sent. Use the poll result to describe what the exporter returned and the timer result to test how an alert policy would behave.

## Six views of one recording

I took [97 polls](fast.csv) at five-second intervals over eight minutes. The sensor stayed connected. The exporter and serial flag reported up at all 97 polls. The planned unplug test is still open.

To see how much the polling schedule matters, I kept every sixth row, starting at six different offsets. The first 96 rows split evenly into six sets of 16. I left the last row in the file and out of this comparison.

| Start offset | Youngest | Oldest | Age ≥ 60 s | Age ≥ 90 s |
|---:|---:|---:|---:|---:|
| 0 s | 8 s | 42 s | 0 | 0 |
| 5 s | 13 s | 47 s | 0 | 0 |
| 10 s | 18 s | 52 s | 0 | 0 |
| 15 s | 23 s | 57 s | 0 | 0 |
| 20 s | 28 s | 62 s | 1 | 0 |
| 25 s | 3 s | 37 s | 0 | 0 |

The oldest age you would see ranges from 37 to 62 seconds depending on which row you start with. These slices reuse a single recording. They show what each schedule would have observed if we discarded the other replies. They do not test how a real device behaves under different request loads. Run `python windows.py` to reproduce the table.
