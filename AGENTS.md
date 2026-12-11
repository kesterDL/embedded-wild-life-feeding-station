# SquirrelFeeder — Agent Instructions

## Monorepo Architecture & Deployment Targets

This repository is a dual-hardware monorepo for an autonomous battery-powered wildlife camera system. Its two application directories have independent toolchains, test suites, and physical deployment targets:

| Directory | Runtime / Stack | Deployment Target | Responsibility |
| :--- | :--- | :--- | :--- |
| `Arduino_Nano/` | C++17 / AVR Arduino | **Arduino Nano V3.0** (ATmega328P) | Always-on ultra-low-power watchdog; wakes on PIR motion, latches 5V MOSFET rail to power the Pi, waits for shutdown ACK or failsafe timeout. |
| `Pi_Zero/` | Python 3.12+ (`uv`) & Bash / `systemd` | **Raspberry Pi Zero W** (also supports Pi 3B/3B+ bench units) | Boots on demand, records 1080p video, syncs storage, pulses GPIO shutdown ACK to the Nano, and halts the OS. |
| `Design_Docs/` | Markdown | Reference only | System architecture, pin/wiring guides, diagnostics schema, and hardware incident analyses. |
| `conductor/` | Markdown | Reference only | Spec-Driven Development tracks, workflow protocol, and code style guides. |

Keep `Arduino_Nano/` and `Pi_Zero/` decoupled at runtime. Changes to the hardware handshake contract (GPIO pins, active-HIGH/LOW polarity, timeouts) require updating both directories and their design docs.

---

## Automated Verification Scripts (Dev Host / CI)

Run checks scoped to the package you modified before completing any code change. Prefer non-interactive flags (`CI=true`, `--dry-run`).

### When Modifying `Arduino_Nano/`

1. **Firmware C++ unit tests** (required after any edit under `Arduino_Nano/src/`, `include/`, or `tests/test_watchdog_fsm.cpp`; matches CI `-Werror`):
   ```bash
   g++ -std=c++17 -Wall -Wextra -Werror -DUNIT_TEST \
     -IArduino_Nano/include \
     Arduino_Nano/src/WatchdogFSM.cpp \
     Arduino_Nano/tests/test_watchdog_fsm.cpp \
     -o /tmp/test_runner && /tmp/test_runner && rm -f /tmp/test_runner
   ```
2. **PIR integration harness unit tests** (required after editing `Arduino_Nano/integ_test_scripts/test_pir_integration.py` or `tests/test_pir_integration_script.py`):
   ```bash
   CI=true TZ=UTC python3 -m unittest Arduino_Nano/tests/test_pir_integration_script.py
   ```
3. **PIR harness dry-run simulation** (when validating end-to-end CLI flow without an attached Nano):
   ```bash
   python3 Arduino_Nano/integ_test_scripts/test_pir_integration.py --dry-run --skip-warmup
   ```

### When Modifying `Pi_Zero/`

1. **Python unit test suite** (required after any edit under `Pi_Zero/src/`, `scripts/`, or `tests/`; uses `uv` with `Pi_Zero/pyproject.toml` and `uv.lock`):
   ```bash
   cd Pi_Zero && CI=true TZ=UTC uv run pytest
   ```
   For fast iteration on a single module, run `cd Pi_Zero && uv run pytest tests/<test_file>.py`.
2. **Orchestrator dry-run** (when verifying lifecycle flow locally without halting the host):
   ```bash
   python3 -m Pi_Zero.src.orchestrator --dry-run
   ```
3. **Camera integration dry-run** (when modifying `test_camera_integration.py`; pass `--output /tmp/...` to keep `Wild_Life_Recordings/` clean):
   ```bash
   python3 Pi_Zero/scripts/test_camera_integration.py --dry-run --output /tmp/test_clip.mp4
   ```

### Before Opening a PR or After Dependency / C++ Changes (Security Scans)

Mirrors `.github/workflows/security-scan.yml`:

- **`Pi_Zero/` dependency & static audit:**
  ```bash
  cd Pi_Zero && uv run --with pip-audit pip-audit
  cd Pi_Zero && uv run --with bandit bandit -r src/ -ll
  ```
- **`Arduino_Nano/` static & CWE scan** (when `cppcheck` / `flawfinder` are installed):
  ```bash
  cppcheck --std=c++17 --enable=warning,style,performance,portability \
    --error-exitcode=1 --inline-suppr --suppress=missingIncludeSystem \
    -DUNIT_TEST -I Arduino_Nano/include Arduino_Nano/src Arduino_Nano/tests
  pipx run flawfinder --minlevel=2 Arduino_Nano/
  ```

---

## Deployment & Operational Scripts (Where & When to Run)

Always verify the **Execution Target** before running a script. Target-device provisioning scripts modify `/opt/squirrelfeeder`, `/etc/systemd/system`, and `/boot/firmware` and belong strictly on the Raspberry Pi.

### `Pi_Zero/` Scripts

| Script / Action | Execution Target | When to Run | Command |
| :--- | :--- | :--- | :--- |
| Sync `Pi_Zero/` to Pi | Dev Host | Before first install or after modifying `Pi_Zero/` code to push updates to the Pi. | `rsync -avz --exclude '.venv' --exclude '__pycache__' --exclude '.pytest_cache' Pi_Zero <user>@pi-zero.local:~/SquirrelFeeder/` |
| `Pi_Zero/scripts/install.sh` | **Pi Zero W (`sudo`)** | First-time setup and after syncing `Pi_Zero/` updates. Installs to `/opt/squirrelfeeder/Pi_Zero/`, installs `ffmpeg`/`gpac`, enables `squirrel-record.service`, and activates **Bench Mode** (auto-shutdown disabled). | `sudo ./Pi_Zero/scripts/install.sh` |
| `Pi_Zero/scripts/optimize_os.sh` | **Pi Zero W / Pi 3B (`sudo`)** | Once after flashing Raspberry Pi OS Lite (reboot afterward). Auto-detects board (`--auto`, `--zero`, `--pi3`) to mask non-essential services and apply fast-boot/low-power tuning. | `sudo ./Pi_Zero/scripts/optimize_os.sh` |
| `Pi_Zero/scripts/optimize_pi3.sh` | **Pi 3B (`sudo`)** or Dev Host (mounted SD) | Delegated automatically by `optimize_os.sh` on Pi 3 / Pi Zero 2 W, or run directly when tuning a Pi 3B bench unit. | `sudo ./Pi_Zero/scripts/optimize_pi3.sh` |
| `Pi_Zero/scripts/maintenance.sh` (`maintenance.py`) | Dev Host (mounted SD or `--host`) or **Pi Zero W** | Switch between workbench and battery deployment: `bench` (keeps Pi awake, Wi-Fi & HDMI ON), `field` (enables auto-shutdown, disables Wi-Fi & HDMI; add `--keep-wifi` to retain SSH), or `status` to inspect current flags. | `./Pi_Zero/scripts/maintenance.sh <bench\|field\|status>` |
| `Pi_Zero/scripts/test_camera_integration.py` | **Pi Zero W** (hardware) or Dev Host (`--dry-run`) | On the Pi after camera wiring or capture changes: `--check-only` probes the CSI sensor; `sudo ... --duration 10` verifies real recording. | `sudo python3 Pi_Zero/scripts/test_camera_integration.py --duration 10` |
| `Pi_Zero/scripts/fetch_and_watch.sh` (`fetch_and_watch.py`) | Dev Host | After bench/field runs to pull recordings from an inserted microSD card or over Wi-Fi (`scp`), mux `.h264` to `.mp4`, and open playback (`--pull`, `--list`, `--no-fetch`, `--visualize`). | `./Pi_Zero/scripts/fetch_and_watch.sh --pull` |
| `Pi_Zero/scripts/visualize_metrics.py` | Dev Host | After pulling recordings/`lifecycle.log` to generate the offline HTML boot-latency and brownout dashboard. | `python3 Pi_Zero/scripts/visualize_metrics.py --open` |

### `Arduino_Nano/` Deployment & Hardware Scripts

| Artifact / Script | Execution Target | When to Run | Command |
| :--- | :--- | :--- | :--- |
| `Arduino_Nano/Arduino_Nano.ino` | Flash to **Arduino Nano** | Deploying production watchdog firmware via Arduino IDE or `arduino-cli`. | `arduino-cli compile --fqbn arduino:avr:nano:cpu=atmega328old Arduino_Nano/ && arduino-cli upload -p <port> --fqbn arduino:avr:nano:cpu=atmega328old Arduino_Nano/` |
| `Arduino_Nano/integ_test_scripts/test_pir_sensor.ino` + `test_pir_integration.py` | Flash `.ino` to **Arduino Nano**; run `.py` on Dev Host | Hardware bring-up or HC-SR501 sensitivity/delay tuning. Test firmware holds MOSFET gate D8 HIGH so the Pi remains unpowered. | `python3 Arduino_Nano/integ_test_scripts/test_pir_integration.py` (`--skip-warmup`, `--monitor`, `--troubleshoot`) |

---

## Hardware & Safety Guardrails

- **Zero-heap AVR firmware:** Keep `Arduino_Nano/src/` and `Arduino_Nano/include/` free of heap allocations (`new`, `malloc`, `std::string`; ATmega328P has 2 KB SRAM) and gate AVR-specific headers/registers behind `#ifdef UNIT_TEST` so host C++ tests compile cleanly.
- **Safe local execution:** Pass `--dry-run` whenever invoking `Pi_Zero.src.orchestrator` on dev/bench machines, and execute `install.sh` and `optimize_os.sh` exclusively on the target Raspberry Pi.
- **Explicit Field Mode cutover:** `install.sh` leaves the Pi in Bench Mode to preserve SSH access during testing; run `maintenance.sh field` explicitly before outdoor battery deployment.

---

## Context Pointers (Read On Demand)

- **Code style rules (when writing/refactoring Python or C++):** Read `conductor/code_styleguides/python.md`, `conductor/code_styleguides/cpp.md`, and `conductor/code_styleguides/general.md`.
- **Conductor SDD workflow (when executing track tasks or phase checkpoints):** Read `conductor/workflow.md` and `conductor/tracks.md`.
- **Arduino Nano FSM & mock architecture (when changing watchdog states, timers, or mocks):** Read `Arduino_Nano/Arduino_Nano_README.md` and `Arduino_Nano/tests/Arduino_Unit_Test_README.md`.
- **Pi Zero W provisioning & boot troubleshooting (when editing systemd units, OS tuning, or shutdown logic):** Read `Pi_Zero/README.md` and `Design_Docs/issues/Pi_Zero_Power_Off_Timeout_Failure.md`.
- **Hardware wiring, power budget, & telemetry schema (when changing pin mappings or metrics formats):** Read `Design_Docs/MVP_System_Design.md`, `Design_Docs/step-by-step_wiring instructions.md`, and `Design_Docs/Diagnostics_and_Metrics.md`.
