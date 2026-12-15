#!/usr/bin/env python3
"""Read-only MAVLink heartbeat preflight for Q250-V3-Opti.

This script intentionally sends no MAVLink command, parameter request, ARM,
takeoff, mode change, or mission request. It only waits for HEARTBEAT frames.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Read-only MAVLink heartbeat preflight")
    p.add_argument("--port", required=True, help="Explicit FC serial device")
    p.add_argument("--baud", type=int, default=57600)
    p.add_argument("--heartbeat-timeout", type=float, default=5.0)
    p.add_argument("--output", type=Path, help="Optional JSON output path")
    return p.parse_args()


def main() -> int:
    args = parse_args()
    result = {
        "status": "ERROR",
        "port": args.port,
        "baud": args.baud,
        "heartbeat_timeout_s": args.heartbeat_timeout,
        "commandsSent": [],
        "hardware_status": "NOT_CHECKED",
    }

    try:
        from pymavlink import mavutil
    except ImportError as exc:
        result["error"] = f"pymavlink unavailable: {exc}"
        return finish(result, args.output, 2)

    try:
        connection = mavutil.mavlink_connection(
            args.port,
            baud=args.baud,
            autoreconnect=False,
            source_system=255,
        )
        heartbeat = connection.wait_heartbeat(timeout=args.heartbeat_timeout)
        if heartbeat is None:
            result["status"] = "NO_HEARTBEAT"
            return finish(result, args.output, 1)

        result.update(
            {
                "status": "CONNECTED",
                "hardware_status": "HARDWARE_PREFLIGHT",
                "sysid": connection.target_system,
                "compid": connection.target_component,
                "autopilot": int(heartbeat.autopilot),
                "mavlink_type": int(heartbeat.type),
                "base_mode": int(heartbeat.base_mode),
                "custom_mode": int(heartbeat.custom_mode),
                "armed": bool(heartbeat.base_mode & mavutil.mavlink.MAV_MODE_FLAG_SAFETY_ARMED),
                "mavlink_version": getattr(connection, "WIRE_PROTOCOL_VERSION", "unknown"),
            }
        )
        return finish(result, args.output, 0)
    except Exception as exc:  # transport/device errors are reported, not hidden
        result["error"] = f"{type(exc).__name__}: {exc}"
        return finish(result, args.output, 2)


def finish(result: dict, output: Path | None, code: int) -> int:
    text = json.dumps(result, ensure_ascii=False, indent=2)
    print(text)
    if output:
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(text + "\n", encoding="utf-8")
    return code


if __name__ == "__main__":
    raise SystemExit(main())
