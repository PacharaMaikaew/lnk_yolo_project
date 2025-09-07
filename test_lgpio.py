#!/usr/bin/env python3
import time
from datetime import datetime
import lgpio
import sys

# �� CONFIGURATION �� 
PIN          = 26       # BCM pin to test
CHIP         = 4        # gpiochip4 on Pi 5�s 40-pin header
INTERVAL     = 0.05     # poll interval (s)
UP_DURATION  = 20      # pull-up phase length (s)
DN_DURATION  = 20      # pull-down phase length (s)
LOGFILE      = "pin26_autotest.log"

def timestamp() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")

def log(msg: str) -> None:
    with open(LOGFILE, "a") as f:
        f.write(msg + "\n")

def run_phase(handle, pull_flag, name, duration):
    # header
    log(f"=== START pull-{name} phase at {timestamp()} (duration={duration}s) ===")
    # claim the line
    ret = lgpio.gpio_claim_input(handle, PIN, pull_flag)
    if ret != 0:
        log(f"!!! ERROR: failed to claim GPIO {PIN} for pull-{name}: {ret}")
        sys.exit(1)
    # initial read
    last = lgpio.gpio_read(handle, PIN)
    log(f"{timestamp()} | {name} | state={last}")
    # sample loop
    end = time.time() + duration
    while time.time() < end:
        cur = lgpio.gpio_read(handle, PIN)
        if cur != last:
            log(f"{timestamp()} | {name} | state={cur}")
            last = cur
        time.sleep(INTERVAL)
    # free
    lgpio.gpio_free(handle, PIN)
    log(f"=== END pull-{name} phase at {timestamp()} ===\n")

def main():
    # clear old log
    open(LOGFILE, "w").close()

    # open chip
    h = lgpio.gpiochip_open(CHIP)
    if h < 0:
        print(f"ERROR opening gpiochip{CHIP}: {h}")
        sys.exit(1)

    try:
        for i in range(10):
            run_phase(h, lgpio.SET_PULL_UP,   "pull-up",   UP_DURATION)
            run_phase(h, lgpio.SET_PULL_DOWN, "pull-down", DN_DURATION)
    finally:
        lgpio.gpiochip_close(h)
        log(f"=== TEST COMPLETE at {timestamp()} ===")

if __name__ == "__main__":
    main()
