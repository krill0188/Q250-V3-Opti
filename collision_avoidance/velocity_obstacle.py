"""Velocity Obstacle (VO) Computation for Collision Avoidance

Implements Velocity Obstacle algorithm for multi-agent collision avoidance.
Supports heterogeneous UAVs with different radii and velocities.
"""

import math
from dataclasses import dataclass
from typing import List, Tuple, Optional
import numpy as np


@dataclass
class VelocityObstacle:
    """Represents a velocity obstacle cone for a single obstacle."""
    center: Tuple[float, float]  # (vx, vy) - center of VO cone in velocity space
    radius: float  # Radius of VO cone
    angle_left: float  # Left boundary angle (radians)
    angle_right: float  # Right boundary angle (radians)
    time_to_collision: float  # Time to collision if no avoidance
    obstacle_id: str
    obstacle_radius: float
    obstacle_velocity: Tuple[float, float]
    is_dynamic: bool = True


def compute_vo_cone(
    own_pos: Tuple[float, float],
    own_vel: Tuple[float, float],
    own_radius: float,
    obs_pos: Tuple[float, float],
    obs_vel: Tuple[float, float],
    obs_radius: float,
    time_horizon: float = 5.0,
    min_time_to_collision: float = 0.1,
) -> Optional[VelocityObstacle]:
    """
    Compute the Velocity Obstacle cone for a single obstacle.

    Based on "Velocity Obstacles for Dynamic Obstacle Avoidance" (Fiorini & Shiller, 1998)
    Extended for heterogeneous agents with different radii.

    Args:
        own_pos: (x, y) position of ownship
        own_vel: (vx, vy) current velocity of ownship
        own_radius: Collision radius of ownship
        obs_pos: (x, y) position of obstacle
        obs_vel: (vx, vy) velocity of obstacle
        obs_radius: Collision radius of obstacle
        time_horizon: Prediction horizon (seconds)
        min_time_to_collision: Minimum TTC to consider as threat

    Returns:
        VelocityObstacle or None if no collision threat within horizon
    """
    # Relative position and velocity
    rel_pos = (obs_pos[0] - own_pos[0], obs_pos[1] - own_pos[1])
    rel_vel = (obs_vel[0] - own_vel[0], obs_vel[1] - own_vel[1])

    dist = math.hypot(rel_pos[0], rel_pos[1])
    combined_radius = own_radius + obs_radius

    # Already in collision
    if dist < combined_radius:
        # Return a full-circle VO (all velocities blocked)
        return VelocityObstacle(
            center=obs_vel,
            radius=float('inf'),
            angle_left=-math.pi,
            angle_right=math.pi,
            time_to_collision=0.0,
            obstacle_id=f"obs_{obs_pos[0]:.1f}_{obs_pos[1]:.1f}",
            obstacle_radius=obs_radius,
            obstacle_velocity=obs_vel,
            is_dynamic=True,
        )

    # Time to collision assuming current velocities
    rel_speed = math.hypot(rel_vel[0], rel_vel[1])
    obs_speed = math.hypot(obs_vel[0], obs_vel[1])
    if obs_speed < 1e-6:
        # Static obstacle case - check if ownship is moving toward obstacle
        # or if obstacle is close enough to be a threat regardless
        own_speed = math.hypot(own_vel[0], own_vel[1])
        moving_toward = False
        if own_speed > 1e-6:
            # Check if velocity vector points toward obstacle
            vel_to_obs_dot = (own_vel[0] * rel_pos[0] + own_vel[1] * rel_pos[1]) / (own_speed * dist)
            moving_toward = vel_to_obs_dot > 0.5  # cos(60°) - within 60 degrees

        if dist <= combined_radius * 3 or (moving_toward and dist <= own_speed * time_horizon * 2):  # Close enough or moving toward within horizon
            # VO is a circle around obstacle velocity (which is 0 for static)
            angle_to_obs = math.atan2(rel_pos[1], rel_pos[0])
            half_angle = math.asin(min(1.0, combined_radius / dist))
            return VelocityObstacle(
                center=(0.0, 0.0),
                radius=combined_radius / max(min_time_to_collision, time_horizon),
                angle_left=angle_to_obs - half_angle,
                angle_right=angle_to_obs + half_angle,
                time_to_collision=dist / max(own_speed, 1e-3),  # Time to reach if continuing
                obstacle_id=f"static_{obs_pos[0]:.1f}_{obs_pos[1]:.1f}",
                obstacle_radius=obs_radius,
                obstacle_velocity=(0.0, 0.0),
                is_dynamic=False,
            )
        return None

    # Project relative velocity onto relative position
    rel_pos_norm = math.hypot(rel_pos[0], rel_pos[1])
    rel_vel_proj = (rel_vel[0] * rel_pos[0] + rel_vel[1] * rel_pos[1]) / rel_pos_norm

    # Time to closest approach
    tca = -rel_pos_norm / rel_vel_proj if rel_vel_proj < 0 else float('inf')

    # Distance at closest approach
    rel_vel_perp_sq = rel_speed**2 - rel_vel_proj**2
    dca_sq = rel_pos_norm**2 - rel_vel_proj**2 * tca**2 if tca != float('inf') else rel_pos_norm**2

    # Check if collision will occur within time horizon
    if tca < min_time_to_collision or tca > time_horizon or dca_sq > combined_radius**2:
        # Check if we'll be within combined radius at time horizon
        future_dist_sq = (rel_pos[0] + rel_vel[0] * time_horizon)**2 + \
                         (rel_pos[1] + rel_vel[1] * time_horizon)**2
        if future_dist_sq > combined_radius**2:
            return None  # No threat within horizon

    # Compute VO cone
    angle_to_obs = math.atan2(rel_pos[1], rel_pos[0])

    # Half-angle of VO cone
    # sin(half_angle) = combined_radius / dist
    sin_half = min(1.0, combined_radius / dist)
    half_angle = math.asin(sin_half)

    # VO center is at obstacle velocity (translated VO)
    vo_center = obs_vel

    # Radius of VO in velocity space
    # For dynamic obstacles, the VO expands over time
    if tca != float('inf') and tca > 0:
        vo_radius = combined_radius / tca
    else:
        vo_radius = combined_radius / time_horizon

    # Expand slightly for safety margin
    vo_radius *= 1.1

    return VelocityObstacle(
        center=vo_center,
        radius=vo_radius,
        angle_left=angle_to_obs - half_angle,
        angle_right=angle_to_obs + half_angle,
        time_to_collision=tca if tca != float('inf') else time_horizon,
        obstacle_id=f"obs_{obs_pos[0]:.1f}_{obs_pos[1]:.1f}",
        obstacle_radius=obs_radius,
        obstacle_velocity=obs_vel,
        is_dynamic=rel_speed > 1e-6,
    )


def compute_multiple_vos(
    own_pos: Tuple[float, float],
    own_vel: Tuple[float, float],
    own_radius: float,
    obstacles: List[Tuple[Tuple[float, float], Tuple[float, float], float]],  # [(pos, vel, radius), ...]
    time_horizon: float = 5.0,
) -> List[VelocityObstacle]:
    """Compute VOs for multiple obstacles."""
    vos = []
    for i, (obs_pos, obs_vel, obs_radius) in enumerate(obstacles):
        vo = compute_vo_cone(
            own_pos, own_vel, own_radius,
            obs_pos, obs_vel, obs_radius,
            time_horizon=time_horizon
        )
        if vo:
            vo.obstacle_id = f"obs_{i}"
            vos.append(vo)
    return vos


def is_velocity_in_vo(vel: Tuple[float, float], vo: VelocityObstacle) -> bool:
    """Check if a velocity vector falls within a VO cone."""
    if vo.radius == float('inf'):
        return True

    # Translate velocity to VO frame
    rel_vel = (vel[0] - vo.center[0], vel[1] - vo.center[1])
    rel_speed = math.hypot(rel_vel[0], rel_vel[1])

    if rel_speed > vo.radius:
        return False

    # Check angle
    if rel_speed < 1e-6:
        return True  # Zero velocity is inside if within radius

    vel_angle = math.atan2(rel_vel[1], rel_vel[0])

    # Normalize angles
    left = vo.angle_left
    right = vo.angle_right

    # Handle wraparound
    if right - left >= 2 * math.pi:
        return True

    # Normalize vel_angle to be in same range as left/right
    while vel_angle < left:
        vel_angle += 2 * math.pi
    while vel_angle > right + 2 * math.pi:
        vel_angle -= 2 * math.pi

    return left <= vel_angle <= right


def find_safe_velocity(
    preferred_vel: Tuple[float, float],
    max_speed: float,
    vos: List[VelocityObstacle],
    clearance_weight: float = 1.0,
    ttc_weight: float = 1.0,
    num_samples: int = 36,
) -> Tuple[float, float]:
    """
    Find the safest velocity that avoids all VOs.

    Uses sampling-based approach: samples velocities around preferred velocity
    and selects the one that minimizes cost function.

    Cost = ||v - v_pref||^2 + clearance_weight * (1/clearance) + ttc_weight * (1/TTC)
    """
    if not vos:
        # No obstacles, return preferred velocity clamped to max speed
        speed = math.hypot(preferred_vel[0], preferred_vel[1])
        if speed > max_speed:
            return (
                preferred_vel[0] * max_speed / speed,
                preferred_vel[1] * max_speed / speed,
            )
        return preferred_vel

    best_vel = preferred_vel
    best_cost = float('inf')

    # Sample directions around preferred velocity
    pref_angle = math.atan2(preferred_vel[1], preferred_vel[0])
    pref_speed = math.hypot(preferred_vel[0], preferred_vel[1])

    for i in range(num_samples):
        # Sample angle
        angle = pref_angle + (i - num_samples // 2) * (2 * math.pi / num_samples)

        # Sample speed (0 to max_speed)
        for speed_factor in [0.3, 0.5, 0.7, 1.0]:
            speed = min(pref_speed * speed_factor, max_speed)
            if speed < 0.1:
                continue

            cand_vel = (speed * math.cos(angle), speed * math.sin(angle))

            # Check if in any VO
            in_any_vo = any(is_velocity_in_vo(cand_vel, vo) for vo in vos)
            if in_any_vo:
                continue

            # Compute clearance (minimum distance to any VO boundary)
            min_clearance = float('inf')
            min_ttc = float('inf')
            for vo in vos:
                rel_vel = (cand_vel[0] - vo.center[0], cand_vel[1] - vo.center[1])
                rel_speed = math.hypot(rel_vel[0], rel_vel[1])
                clearance = vo.radius - rel_speed
                if clearance < min_clearance:
                    min_clearance = clearance
                if vo.time_to_collision < min_ttc:
                    min_ttc = vo.time_to_collision

            # Cost function
            pref_diff = math.hypot(cand_vel[0] - preferred_vel[0], cand_vel[1] - preferred_vel[1])
            cost = pref_diff**2
            if min_clearance > 0:
                cost += clearance_weight / min_clearance
            if min_ttc > 0:
                cost += ttc_weight / min_ttc

            if cost < best_cost:
                best_cost = cost
                best_vel = cand_vel

    # If no safe velocity found, return zero velocity (hover)
    if best_cost == float('inf'):
        return (0.0, 0.0)

    return best_vel