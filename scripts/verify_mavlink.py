#!/usr/bin/env python3
"""Verify generated MAVLink messages match expected message IDs.

Used by CI Gate 3 (MAVLink Generation Test) to validate that
mavgen-generated Python and C++ messages contain the expected
message IDs and classes.
"""

import sys
from pathlib import Path

EXPECTED_IDS = {
    "MAVLINK_MSG_ID_VOICE_COMMAND": 30000,
    "MAVLINK_MSG_ID_VOICE_STATUS": 30001,
    "MAVLINK_MSG_ID_VOICE_FEEDBACK": 30002,
    "MAVLINK_MSG_ID_VOICE_WAYPOINT": 30003,
    "MAVLINK_MSG_ID_VOICE_EMERGENCY": 30004,
}

EXPECTED_CLASSES = [
    "MAVLink_voice_command_message",
    "MAVLink_voice_status_message",
    "MAVLink_voice_feedback_message",
    "MAVLink_voice_waypoint_message",
    "MAVLink_voice_emergency_message",
]


def verify_python_messages(gen_dir: Path) -> bool:
    """Verify Python MAVLink module has expected IDs and classes."""
    sys.path.insert(0, str(gen_dir))
    try:
        import python as mavlink  # type: ignore
    except ImportError as exc:
        print(f"FAIL: Cannot import generated MAVLink module: {exc}")
        return False

    errors = []
    for name, exp_id in EXPECTED_IDS.items():
        actual = getattr(mavlink, name, None)
        if actual is None:
            errors.append(f"  MISSING: {name}")
        elif actual != exp_id:
            errors.append(f"  MISMATCH: {name}: expected {exp_id}, got {actual}")
        else:
            print(f"  OK: {name} = {actual}")

    for cls_name in EXPECTED_CLASSES:
        cls = getattr(mavlink, cls_name, None)
        if cls is None:
            errors.append(f"  MISSING class: {cls_name}")
        else:
            print(f"  OK: {cls_name}")

    if errors:
        print("FAIL: MAVLink Python verification errors:")
        for err in errors:
            print(err)
        return False
    print("PASS: All MAVLink Python messages verified!")
    return True


def verify_cpp_headers(gen_dir: Path) -> bool:
    """Verify C++ MAVLink headers exist."""
    cpp_dir = gen_dir / "cpp" / "voice_control"
    required = [
        "voice_control.hpp",
        "mavlink_msg_voice_command.hpp",
    ]
    errors = []
    for fname in required:
        fpath = cpp_dir / fname
        if not fpath.exists():
            errors.append(f"  MISSING: {fpath}")
        else:
            print(f"  OK: {fpath}")
    if errors:
        print("FAIL: MAVLink C++ header errors:")
        for err in errors:
            print(err)
        return False
    print("PASS: All MAVLink C++ headers verified!")
    return True


def main() -> int:
    gen_dir = Path("generated/mavlink/python")
    cpp_gen_dir = Path("generated/mavlink")

    py_ok = verify_python_messages(gen_dir)
    cpp_ok = verify_cpp_headers(cpp_gen_dir)

    if py_ok and cpp_ok:
        print("\nAll MAVLink verification checks PASSED")
        return 0
    print("\nSome MAVLink verification checks FAILED")
    return 1


if __name__ == "__main__":
    sys.exit(main())
