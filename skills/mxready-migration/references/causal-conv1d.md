# Worked comparison from causal-conv1d

The MXReady examples for Dao-AILab/causal-conv1d use commit `cd81f0413cad2fc1e6f17e785ac39f59aae690cd`. The first scan used a clean checkout. The second used a working-tree change to `setup.py` at the same HEAD. Both analyzed 26 files with ruleset 5.

| Observation | Before | After |
| --- | --- | --- |
| Warning groups | 6 | 5 |
| Blockers | 0 | 0 |
| Hardware status | not-run | not-run |

One warning group disappeared, with nine findings retained and none added. The old `MXR-ARCH-002` group had 18 hits, not 18 separate fixes. The changed file and distinct input digests support reviewing the flag selection branch. They do not establish that compilation worked.

The next review starts with the CUDA path in `.github/scripts/build.sh:10`, followed by launch constraints and warp synchronization. Verify that the build selects the intended flags on both targets. Use fresh numerical tests for the affected kernels.

[Original evidence and reproduction instructions](https://github.com/shuljyli/MXReady/tree/b2fe0523a0a772c8693ea51abdf745362627d991/examples/reports/rescan)
