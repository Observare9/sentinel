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
