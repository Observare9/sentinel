# Reproduce the duplicate without a board

This is the C scheduler from my synthetic firmware test, compiled for a desktop. A C++17 driver advances a virtual clock and checks the pause, repeat, restart and recovery at four loop intervals. It runs each interval twice, once near zero and once across the 32-bit millisecond boundary on a 64-bit clock. This doesn't exercise a physical timer rollover.

From this directory, with a C11 compiler, a C++17 compiler and Python 3.10+ on your path, run the commands for your platform. Stop on any build or run error.

**Windows · Visual Studio developer prompt**

```console
cl /nologo /std:c11 /W4 /WX /c bench.c
cl /nologo /std:c++17 /EHsc /W4 /WX run.cpp bench.obj
run.exe > trial.jsonl
python verify.py < trial.jsonl
```

**Linux or macOS · sh**

```sh
cc -std=c11 -Wall -Wextra -Werror -c bench.c
c++ -std=c++17 -Wall -Wextra -Werror run.cpp bench.o -o run
./run > trial.jsonl
python3 verify.py < trial.jsonl
```

Expect `5 matching sample messages, 17 heartbeats, 1 cached reading`. During the pause, heartbeats continue. At 140 seconds the scheduler emits sequence 3 again, still stamped 61 seconds. Sequence 4 arrives at 170.

The verifier compares sample messages through second 170 against [demo.csv](../demo.csv). It checks the full CSV for valid event fields and receipt order, without requiring the scheduler to produce the later events. The CSV adds a repeated online event, a timer check and a later reconnect scenario. The scheduler doesn't generate those. This test requires no sensor, network, broker or device credentials.
