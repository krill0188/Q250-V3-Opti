#!/usr/bin/env python3
"""
EKF2 Parameter Tuning for Q250-V3-Opti

Generates optimized EKF2 parameters for PX4 based on sensor characteristics
and desired navigation performance.
"""

import json
from dataclasses import dataclass, asdict
from typing import Dict, List, Optional
from pathlib import Path


@dataclass
class EKF2Params:
    """EKF2 parameter set for PX4."""

    # Sensor Noise
    EKF2_ACC_NOISE: float = 0.05          # Accelerometer noise (m/s^2)
    EKF2_GYR_NOISE: float = 0.003         # Gyroscope noise (rad/s)
    EKF2_MAG_NOISE: float = 0.05          # Magnetometer noise (Gauss)
    EKF2_BARO_NOISE: float = 2.0          # Barometer noise (Pa)
    EKF2_GPS_POS_NOISE: float = 0.5       # GPS position noise (m)
    EKF2_GPS_VEL_NOISE: float = 0.1       # GPS velocity noise (m/s)

    # Process Noise
    EKF2_ACC_BIAS_PNOISE: float = 0.0001  # Accel bias process noise
    EKF2_GYR_BIAS_PNOISE: float = 0.00001 # Gyro bias process noise
    EKF2_MAG_BIAS_PNOISE: float = 0.0001  # Mag bias process noise

    # Wind/Velocity
    EKF2_WIND_NOISE: float = 0.5          # Wind velocity noise
    EKF2_WIND_PNOISE: float = 0.001       # Wind process noise

    # Innovation Gates (Mahalanobis distance thresholds)
    EKF2_POSNE_GATE: float = 5.0          # Horizontal position gate
    EKF2_POSD_GATE: float = 5.0           # Vertical position gate
    EKF2_VELNE_GATE: float = 5.0          # Horizontal velocity gate
    EKF2_VELD_GATE: float = 5.0           # Vertical velocity gate
    EKF2_ANGLE_GATE: float = 5.0          # Angle gate
    EKF2_YAW_GATE: float = 5.0            # Yaw gate

    # Fusion Modes
    EKF2_AID_MASK: int = 0b111111         # All aids enabled (GPS, Optical Flow, etc.)
    EKF2_HGT_MODE: int = 3                # 3 = GPS + Baro + Vision
    EKF2_FUSE_BETA: int = 1               # Fuse sideslip

    # Optical Flow
    EKF2_OF_N_MIN: float = 10.0           # Min optical flow features
    EKF2_OF_QMIN: float = 0.1             # Min flow quality
    EKF2_OF_NOISE: float = 0.1            # Flow measurement noise

    # External Vision
    EKF2_EV_NOISE: float = 0.1            # External vision position noise
    EKF2_EV_VEL_NOISE: float = 0.05       # External vision velocity noise
    EKF2_EV_POS_X: float = 0.0            # Vision position offset X
    EKF2_EV_POS_Y: float = 0.0            # Vision position offset Y
    EKF2_EV_POS_Z: float = 0.0            # Vision position offset Z

    # Terrain/Range Finder
    EKF2_RNG_NOISE: float = 0.05          # Range finder noise
    EKF2_RNG_SFE: float = 0.1             # Range finder scale factor error

    # GPS
    EKF2_GPS_P_NOISE: float = 0.5         # GPS position noise
    EKF2_GPS_V_NOISE: float = 0.3         # GPS velocity noise
    EKF2_GPS_CHECK: int = 1               # Enable GPS checks

    # IMU
    IMU_GYRO_RATEMAX: float = 200.0       # Max gyro rate
    IMU_ACC_RATEMAX: float = 200.0        # Max accel rate

    # Initialization
    EKF2_GBIAS_INIT: float = 0.001        # Initial gyro bias uncertainty
    EKF2_ABIAS_INIT: float = 0.1          # Initial accel bias uncertainty
    EKF2_MAG_DECL: float = 0.0            # Magnetic declination

    # Multicopter specific
    EKF2_MULTICOPTER: int = 1             # Enable multicopter model

    def to_px4_params(self) -> Dict[str, float]:
        """Convert to PX4 parameter dictionary."""
        return asdict(self)

    def save_px4_params(self, filepath: str):
        """Save as PX4 parameter file format."""
        params = self.to_px4_params()
        with open(filepath, 'w') as f:
            for key, value in sorted(params.items()):
                if isinstance(value, bool):
                    value = int(value)
                f.write(f"{key} {value}\n")

    def save_json(self, filepath: str):
        """Save as JSON for documentation."""
        with open(filepath, 'w') as f:
            json.dump(self.to_px4_params(), f, indent=2)


def create_ekf2_configs() -> Dict[str, EKF2Params]:
    """Create EKF2 configs for different scenarios."""

    # Base config
    base = EKF2Params()

    # Indoor/VIO only (no GPS)
    indoor = EKF2Params(
        **base.to_px4_params(),
        EKF2_AID_MASK=0b001010,  # Optical Flow + External Vision only
        EKF2_HGT_MODE=2,         # Vision height
        EKF2_GPS_POS_NOISE=10.0,  # Deweight GPS
        EKF2_GPS_VEL_NOISE=10.0,
        EKF2_OF_NOISE=0.05,
        EKF2_EV_NOISE=0.05,
        EKF2_EV_VEL_NOISE=0.02,
    )

    # Outdoor GPS + VIO
    outdoor = EKF2Params(
        **base.to_px4_params(),
        EKF2_AID_MASK=0b111111,  # All aids
        EKF2_HGT_MODE=3,         # GPS + Baro + Vision
        EKF2_GPS_POS_NOISE=0.5,
        EKF2_GPS_VEL_NOISE=0.1,
        EKF2_OF_NOISE=0.1,
        EKF2_EV_NOISE=0.1,
    )

    # High-precision (RTK GPS + VIO)
    high_precision = EKF2Params(
        **base.to_px4_params(),
        EKF2_AID_MASK=0b111111,
        EKF2_HGT_MODE=3,
        EKF2_GPS_POS_NOISE=0.02,   # RTK accuracy
        EKF2_GPS_VEL_NOISE=0.01,
        EKF2_GPS_CHECK=1,
        EKF2_OF_NOISE=0.05,
        EKF2_EV_NOISE=0.03,
        EKF2_ACC_NOISE=0.03,
        EKF2_GYR_NOISE=0.002,
    )

    # Simulation (perfect sensors)
    simulation = EKF2Params(
        **base.to_px4_params(),
        EKF2_ACC_NOISE=0.01,
        EKF2_GYR_NOISE=0.001,
        EKF2_MAG_NOISE=0.01,
        EKF2_BARO_NOISE=0.1,
        EKF2_GPS_POS_NOISE=0.01,
        EKF2_GPS_VEL_NOISE=0.005,
        EKF2_ACC_BIAS_PNOISE=0.00001,
        EKF2_GYR_BIAS_PNOISE=0.000001,
        EKF2_OF_NOISE=0.01,
        EKF2_EV_NOISE=0.01,
        EKF2_EV_VEL_NOISE=0.005,
    )

    return {
        'base': base,
        'indoor': indoor,
        'outdoor': outdoor,
        'high_precision': high_precision,
        'simulation': simulation,
    }


def create_ros2_params_yaml(config_name: str, output_path: str):
    """Generate ROS2 parameter YAML for EKF2 node."""
    configs = create_ekf2_configs()
    config = configs[config_name]
    params = config.to_px4_params()

    yaml_content = f"""# EKF2 Parameters for {config_name}
# Generated automatically - do not edit manually

/**:
  ros__parameters:
"""

    for key, value in sorted(params.items()):
        if isinstance(value, bool):
            value = 'true' if value else 'false'
        elif isinstance(value, float):
            value = f"{value:.6f}"
        yaml_content += f"    {key}: {value}\n"

    Path(output_path).write_text(yaml_content)
    print(f"Saved ROS2 params to {output_path}")


def main():
    import argparse

    parser = argparse.ArgumentParser(description="Generate EKF2 parameters for Q250-V3-Opti")
    parser.add_argument('--config', choices=['base', 'indoor', 'outdoor', 'high_precision', 'simulation'],
                        default='outdoor', help='Configuration profile')
    parser.add_argument('--output-dir', default='./config/ekf2', help='Output directory')
    parser.add_argument('--format', choices=['px4', 'json', 'ros2'], default='px4', help='Output format')
    args = parser.parse_args()

    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    configs = create_ekf2_configs()
    config = configs[args.config]

    if args.format == 'px4':
        filepath = output_dir / f"ekf2_{args.config}.params"
        config.save_px4_params(str(filepath))
        print(f"Saved PX4 params to {filepath}")

    elif args.format == 'json':
        filepath = output_dir / f"ekf2_{args.config}.json"
        config.save_json(str(filepath))
        print(f"Saved JSON params to {filepath}")

    elif args.format == 'ros2':
        filepath = output_dir / f"ekf2_{args.config}.yaml"
        create_ros2_params_yaml(args.config, str(filepath))

    # Also save all configs as JSON for reference
    all_json = output_dir / "ekf2_all_configs.json"
    with open(all_json, 'w') as f:
        json.dump({k: v.to_px4_params() for k, v in configs.items()}, f, indent=2)
    print(f"Saved all configs to {all_json}")


if __name__ == '__main__':
    main()