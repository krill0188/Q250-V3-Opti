"""APF+VO Core Engine for Collision Avoidance

Implements Artificial Potential Field (APF) for preferred velocity generation
combined with Velocity Obstacle (VO) filtering for safe candidate selection.

APF Components:
- Attractive force: Inverse-square law toward goal
- Repulsive force: Gaussian/inverse-square from obstacles

VO Filtering:
- Constructs VO cones for dynamic/static obstacles
- Filters candidate velocities outside all VO cones
- Selects optimal candidate using weighted cost function

Performance target: < 5ms per cycle at 100Hz loop rate
"""

import asyncio
import math
import time
from dataclasses import dataclass, field
from enum import Enum
from typing import List, Tuple, Optional, Dict, Any
import numpy as np

from .velocity_obstacle import (
    VelocityObstacle,
    compute_multiple_vos,
    find_safe_velocity,
    is_velocity_in_vo,
)


class AvoidanceMode(Enum):
    """Collision avoidance operation modes."""
    PASSIVE = "PASSIVE"      # Monitoring only, no active avoidance
    REACTIVE = "REACTIVE"    # Reactive VO-based avoidance
    PREDICTIVE = "PREDICTIVE"  # APF+VO with trajectory prediction


@dataclass
class APFVOConfig:
    """Configuration for APF+VO collision avoidance."""

    # APF Parameters
    attractive_gain: float = 1.0          # Goal attraction strength
    repulsive_gain: float = 2.0           # Obstacle repulsion strength
    repulsive_range: float = 10.0         # Repulsion effective range (meters)
    repulsive_exponent: float = 2.0       # Inverse-power exponent (2=inverse-square)
    gaussian_sigma: float = 3.0           # Gaussian repulsion sigma

    # VO Parameters
    time_horizon: float = 5.0             # VO prediction horizon (seconds)
    min_time_to_collision: float = 0.5    # Minimum TTC to react (seconds)
    safety_margin: float = 1.2            # Radius inflation factor

    # Selection Weights
    pref_velocity_weight: float = 1.0     # Preference for goal-directed velocity
    clearance_weight: float = 2.0         # Preference for maximum clearance
    ttc_weight: float = 1.5               # Preference for maximum TTC
    smoothness_weight: float = 0.5        # Penalty for velocity changes

    # Operational Limits
    max_avoidance_accel: float = 5.0      # Max acceleration for avoidance (m/s^2)
    max_avoidance_vel: float = 5.0        # Max avoidance velocity (m/s)
    min_clearance_threshold: float = 1.0  # Minimum acceptable clearance (meters)
    min_ttc_threshold: float = 1.0        # Minimum acceptable TTC (seconds)

    # Sensor/Update Rate
    update_rate_hz: float = 100.0         # Control loop rate
    sensor_fov_deg: float = 120.0         # Sensor field of view (degrees)
    sensor_max_range: float = 30.0        # Sensor max range (meters)

    # Obstacle Classification
    static_obs_inflation: float = 0.5     # Extra radius for static obstacles
    dynamic_obs_inflation: float = 1.0    # Extra radius for dynamic obstacles

    def __post_init__(self):
        # Validate parameters
        assert self.attractive_gain > 0
        assert self.repulsive_gain > 0
        assert self.repulsive_range > 0
        assert self.time_horizon > 0
        assert self.safety_margin >= 1.0
        assert self.update_rate_hz > 0


@dataclass
class ObstacleState:
    """Obstacle state for collision avoidance."""
    obstacle_id: str
    position: Tuple[float, float]      # (x, y) in local frame
    velocity: Tuple[float, float]      # (vx, vy) in local frame
    radius: float                      # Collision radius
    is_dynamic: bool = True            # True for moving obstacles
    confidence: float = 1.0            # Detection confidence [0, 1]
    classification: str = "unknown"    # "static", "dynamic", "unknown"
    timestamp: float = field(default_factory=time.time)

    def inflated_radius(self, config: APFVOConfig) -> float:
        """Return radius with safety margin."""
        if self.is_dynamic:
            return self.radius * config.safety_margin * (1 + config.dynamic_obs_inflation)
        else:
            return self.radius * config.safety_margin * (1 + config.static_obs_inflation)


@dataclass
class AvoidanceCandidate:
    """A candidate avoidance velocity with evaluation metrics."""
    velocity: Tuple[float, float]      # (vx, vy) candidate velocity
    speed: float                       # Speed magnitude
    heading: float                     # Heading angle (radians)
    cost: float                        # Total cost (lower is better)
    pref_diff: float                   # Deviation from preferred velocity
    min_clearance: float               # Minimum clearance to any VO
    min_ttc: float                     # Minimum time to collision
    smoothness: float                  # Change from previous velocity
    is_safe: bool                      # Passes all safety thresholds
    in_any_vo: bool                    # Falls inside any VO


@dataclass
class APFVOOutput:
    """Output of APF+VO collision avoidance computation."""
    recommended_velocity: Tuple[float, float]   # (vx, vy) final recommended velocity
    candidates: List[AvoidanceCandidate]        # All evaluated candidates
    vos: List[VelocityObstacle]                 # Computed velocity obstacles
    apf_velocity: Tuple[float, float]           # Pure APF preferred velocity
    mode: AvoidanceMode                         # Current avoidance mode
    computation_time_ms: float                  # Time taken for computation
    safety_status: str                          # "SAFE", "CAUTION", "CRITICAL"
    closest_obstacle_dist: float                # Distance to closest obstacle
    closest_obstacle_ttc: float                 # TTC to closest obstacle


class APFVOCore:
    """
    Core APF+VO Collision Avoidance Engine.

    Combines Artificial Potential Fields for goal-directed motion
    with Velocity Obstacles for collision-free velocity selection.

    Designed for 100Hz real-time operation on embedded hardware.
    """

    def __init__(
        self,
        config: Optional[APFVOConfig] = None,
        own_radius: float = 1.0,
        max_speed: float = 5.0,
    ):
        """
        Initialize APF+VO core engine.

        Args:
            config: APFVOConfig instance (uses defaults if None)
            own_radius: Collision radius of ownship (meters)
            max_speed: Maximum speed of ownship (m/s)
        """
        self.config = config or APFVOConfig()
        self.own_radius = own_radius
        self.max_speed = max_speed

        # State
        self.current_mode = AvoidanceMode.PASSIVE
        self.previous_velocity = (0.0, 0.0)
        self.goal_position = (0.0, 0.0)  # Relative to current position
        self.obstacles: List[ObstacleState] = []

        # Performance tracking
        self.last_computation_time = 0.0
        self.computation_times: List[float] = []
        self.max_computation_time_ms = 5.0  # Target: < 5ms

        # Caching for performance
        self._vo_cache: Dict[str, VelocityObstacle] = {}
        self._cache_timestamp = 0.0

    def set_goal(self, goal_x: float, goal_y: float) -> None:
        """Set goal position relative to current position."""
        self.goal_position = (goal_x, goal_y)

    def set_mode(self, mode: AvoidanceMode) -> None:
        """Set avoidance mode."""
        self.current_mode = mode

    def update_obstacles(self, obstacles: List[Dict[str, Any]]) -> None:
        """
        Update obstacle list from sensor data.

        Args:
            obstacles: List of dicts with keys:
                - id: str
                - x, y: position (meters)
                - vx, vy: velocity (m/s)
                - radius: collision radius (meters)
                - is_dynamic: bool
                - confidence: float [0, 1]
                - classification: str
        """
        self.obstacles = [
            ObstacleState(
                obstacle_id=obs.get("id", f"obs_{i}"),
                position=(obs["x"], obs["y"]),
                velocity=(obs.get("vx", 0.0), obs.get("vy", 0.0)),
                radius=obs.get("radius", 1.0),
                is_dynamic=obs.get("is_dynamic", True),
                confidence=obs.get("confidence", 1.0),
                classification=obs.get("classification", "unknown"),
                timestamp=time.time(),
            )
            for i, obs in enumerate(obstacles)
        ]

    def compute_apf_velocity(self, current_pos: Tuple[float, float] = (0.0, 0.0)) -> Tuple[float, float]:
        """
        Compute pure APF preferred velocity (without VO filtering).

        Attractive force: F_att = k_att * (goal - pos) / ||goal - pos||^2
        Repulsive force: F_rep = k_rep * (1/d - 1/d0) * (1/d^2) * (pos - obs) / ||pos - obs||
                           for d < d0 (repulsive range)

        Args:
            current_pos: Current position (x, y) relative to local frame origin

        Returns:
            Preferred velocity (vx, vy) from APF
        """
        # Attractive force toward goal
        goal_vec = (self.goal_position[0] - current_pos[0], self.goal_position[1] - current_pos[1])
        goal_dist = math.hypot(goal_vec[0], goal_vec[1])

        if goal_dist < 1e-3:
            att_force = (0.0, 0.0)
        else:
            # Inverse-square attractive force (normalized)
            att_magnitude = self.config.attractive_gain / (goal_dist + 1e-3)
            att_force = (
                goal_vec[0] / goal_dist * att_magnitude,
                goal_vec[1] / goal_dist * att_magnitude,
            )

        # Repulsive forces from obstacles
        rep_force = (0.0, 0.0)
        for obs in self.obstacles:
            rel_pos = (current_pos[0] - obs.position[0], current_pos[1] - obs.position[1])
            dist = math.hypot(rel_pos[0], rel_pos[1])
            inflated_r = obs.inflated_radius(self.config)

            if dist < inflated_r:
                # Very close - strong repulsion
                if dist < 1e-3:
                    rep_dir = (1.0, 0.0)  # Arbitrary direction
                else:
                    rep_dir = (rel_pos[0] / dist, rel_pos[1] / dist)
                rep_magnitude = self.config.repulsive_gain * 10.0
            elif dist < self.config.repulsive_range:
                # Within repulsive range
                if dist < 1e-3:
                    continue
                rep_dir = (rel_pos[0] / dist, rel_pos[1] / dist)

                # Combined inverse-power + Gaussian repulsion
                inv_power = self.config.repulsive_gain * (1.0 / dist - 1.0 / self.config.repulsive_range) / (dist**2)
                gaussian = self.config.repulsive_gain * math.exp(-dist**2 / (2 * self.config.gaussian_sigma**2))
                rep_magnitude = inv_power + gaussian
            else:
                continue

            rep_force = (
                rep_force[0] + rep_dir[0] * rep_magnitude,
                rep_force[1] + rep_dir[1] * rep_magnitude,
            )

        # Total APF force
        total_force = (att_force[0] + rep_force[0], att_force[1] + rep_force[1])

        # Convert force to velocity (assuming unit mass and damping)
        # Velocity = force * time_step (approximate)
        dt = 1.0 / self.config.update_rate_hz
        vel = (total_force[0] * dt, total_force[1] * dt)

        # Clamp to max speed
        speed = math.hypot(vel[0], vel[1])
        if speed > self.max_speed:
            vel = (vel[0] * self.max_speed / speed, vel[1] * self.max_speed / speed)

        return vel

    def compute_velocity_obstacles(self, current_vel: Tuple[float, float]) -> List[VelocityObstacle]:
        """
        Compute velocity obstacles for all tracked obstacles.

        Args:
            current_vel: Current velocity (vx, vy)

        Returns:
            List of VelocityObstacle objects
        """
        obstacle_tuples = [
            (obs.position, obs.velocity, obs.inflated_radius(self.config))
            for obs in self.obstacles
        ]

        vos = compute_multiple_vos(
            own_pos=(0.0, 0.0),  # Relative frame
            own_vel=current_vel,
            own_radius=self.own_radius,
            obstacles=obstacle_tuples,
            time_horizon=self.config.time_horizon,
        )

        # Filter by minimum TTC
        filtered_vos = [
            vo for vo in vos
            if vo.time_to_collision >= self.config.min_time_to_collision
        ]

        return filtered_vos

    def evaluate_candidates(
        self,
        preferred_vel: Tuple[float, float],
        vos: List[VelocityObstacle],
    ) -> List[AvoidanceCandidate]:
        """
        Generate and evaluate avoidance candidates.

        Uses sampling around preferred velocity direction and speed.

        Args:
            preferred_vel: Preferred velocity from APF
            vos: List of velocity obstacles

        Returns:
            List of evaluated AvoidanceCandidate objects, sorted by cost
        """
        candidates = []

        pref_speed = math.hypot(preferred_vel[0], preferred_vel[1])
        pref_heading = math.atan2(preferred_vel[1], preferred_vel[0])

        # Sample angles: ±90° around preferred heading
        num_angles = 19  # 10° increments
        for i in range(num_angles):
            angle = pref_heading + (i - num_angles // 2) * (math.pi / 9)  # ±90° in 10° steps

            # Sample speeds: 0.2 to 1.0 of max_speed
            for speed_factor in [0.2, 0.4, 0.6, 0.8, 1.0]:
                speed = self.max_speed * speed_factor

                # Also consider preferred speed if within range
                if speed_factor == 1.0 and pref_speed < self.max_speed:
                    speed = min(pref_speed, self.max_speed)

                cand_vel = (speed * math.cos(angle), speed * math.sin(angle))

                # Check if in any VO
                in_any_vo = any(is_velocity_in_vo(cand_vel, vo) for vo in vos)

                # Compute clearance and TTC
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

                # Smoothness penalty (change from previous velocity)
                smoothness = math.hypot(
                    cand_vel[0] - self.previous_velocity[0],
                    cand_vel[1] - self.previous_velocity[1]
                )

                # Cost function
                pref_diff = math.hypot(
                    cand_vel[0] - preferred_vel[0],
                    cand_vel[1] - preferred_vel[1]
                )

                cost = (
                    self.config.pref_velocity_weight * pref_diff**2 +
                    self.config.clearance_weight * (1.0 / max(min_clearance, 0.1)) +
                    self.config.ttc_weight * (1.0 / max(min_ttc, 0.1)) +
                    self.config.smoothness_weight * smoothness**2
                )

                # Safety check
                is_safe = (
                    not in_any_vo and
                    min_clearance >= self.config.min_clearance_threshold and
                    min_ttc >= self.config.min_ttc_threshold
                )

                candidates.append(AvoidanceCandidate(
                    velocity=cand_vel,
                    speed=speed,
                    heading=angle,
                    cost=cost,
                    pref_diff=pref_diff,
                    min_clearance=min_clearance,
                    min_ttc=min_ttc,
                    smoothness=smoothness,
                    is_safe=is_safe,
                    in_any_vo=in_any_vo,
                ))

        # Sort by cost (lowest first)
        candidates.sort(key=lambda c: c.cost)

        return candidates

    def select_best_candidate(self, candidates: List[AvoidanceCandidate]) -> AvoidanceCandidate:
        """
        Select the best candidate from evaluated list.

        Priority:
        1. Safe candidates (is_safe=True) with lowest cost
        2. If no safe candidates, least unsafe (highest clearance + TTC)
        3. Fallback: zero velocity (hover)
        """
        # First, try to find safe candidates
        safe_candidates = [c for c in candidates if c.is_safe]
        if safe_candidates:
            return safe_candidates[0]

        # No safe candidates - find least unsafe
        if candidates:
            # Sort by clearance + TTC (highest is least unsafe)
            candidates.sort(key=lambda c: -(c.min_clearance + c.min_ttc))
            return candidates[0]

        # Fallback: hover
        return AvoidanceCandidate(
            velocity=(0.0, 0.0),
            speed=0.0,
            heading=0.0,
            cost=float('inf'),
            pref_diff=0.0,
            min_clearance=0.0,
            min_ttc=0.0,
            smoothness=0.0,
            is_safe=False,
            in_any_vo=True,
        )

    def determine_safety_status(self, vos: List[VelocityObstacle], closest_dist: float) -> str:
        """Determine overall safety status."""
        if not vos:
            return "SAFE"

        min_ttc = min(vo.time_to_collision for vo in vos) if vos else float('inf')
        min_clearance = min(vo.radius for vo in vos) if vos else float('inf')

        if min_ttc < 1.0 or closest_dist < self.own_radius * 2 or min_clearance < 0:
            return "CRITICAL"
        elif min_ttc < 3.0 or closest_dist < self.own_radius * 5:
            return "CAUTION"
        return "SAFE"

    async def compute_avoidance(
        self,
        current_pos: Tuple[float, float] = (0.0, 0.0),
        current_vel: Tuple[float, float] = (0.0, 0.0),
        goal_pos: Optional[Tuple[float, float]] = None,
    ) -> APFVOOutput:
        """
        Main computation loop for collision avoidance.

        Performs:
        1. APF preferred velocity computation
        2. VO construction for all obstacles
        3. Candidate generation and evaluation
        4. Best candidate selection
        5. Safety status determination

        Target: < 5ms at 100Hz

        Args:
            current_pos: Current position (x, y)
            current_vel: Current velocity (vx, vy)
            goal_pos: Optional goal position override

        Returns:
            APFVOOutput with recommended velocity and diagnostics
        """
        start_time = time.perf_counter()

        # Update goal if provided
        if goal_pos is not None:
            self.goal_position = goal_pos

        # Step 1: Compute APF preferred velocity
        apf_vel = self.compute_apf_velocity(current_pos)

        # Step 2: Compute velocity obstacles
        vos = self.compute_velocity_obstacles(current_vel)

        # Step 3: Evaluate candidates
        candidates = self.evaluate_candidates(apf_vel, vos)

        # Step 4: Select best candidate
        best_candidate = self.select_best_candidate(candidates)

        # Update state
        self.previous_velocity = best_candidate.velocity

        # Determine safety status
        closest_dist = float('inf')
        closest_ttc = float('inf')
        for obs in self.obstacles:
            dist = math.hypot(obs.position[0] - current_pos[0], obs.position[1] - current_pos[1])
            if dist < closest_dist:
                closest_dist = dist
        if vos:
            closest_ttc = min(vo.time_to_collision for vo in vos)

        safety_status = self.determine_safety_status(vos, closest_dist)

        # Mode transition logic
        if safety_status == "CRITICAL":
            self.current_mode = AvoidanceMode.REACTIVE
        elif safety_status == "CAUTION" and self.current_mode == AvoidanceMode.PASSIVE:
            self.current_mode = AvoidanceMode.REACTIVE
        elif safety_status == "SAFE" and self.current_mode != AvoidanceMode.PASSIVE:
            self.current_mode = AvoidanceMode.PASSIVE

        # Performance tracking
        computation_time = (time.perf_counter() - start_time) * 1000
        self.last_computation_time = computation_time
        self.computation_times.append(computation_time)
        if len(self.computation_times) > 1000:
            self.computation_times = self.computation_times[-1000:]

        return APFVOOutput(
            recommended_velocity=best_candidate.velocity,
            candidates=candidates[:10],  # Return top 10 for diagnostics
            vos=vos,
            apf_velocity=apf_vel,
            mode=self.current_mode,
            computation_time_ms=computation_time,
            safety_status=safety_status,
            closest_obstacle_dist=closest_dist if closest_dist != float('inf') else 0.0,
            closest_obstacle_ttc=closest_ttc if closest_ttc != float('inf') else 0.0,
        )

    def get_performance_stats(self) -> Dict[str, float]:
        """Get performance statistics."""
        if not self.computation_times:
            return {"avg_ms": 0.0, "max_ms": 0.0, "p99_ms": 0.0, "target_met": True}

        times = self.computation_times
        return {
            "avg_ms": sum(times) / len(times),
            "max_ms": max(times),
            "p99_ms": sorted(times)[int(len(times) * 0.99)],
            "target_met": max(times) < self.max_computation_time_ms,
        }

    def reset(self) -> None:
        """Reset engine state."""
        self.previous_velocity = (0.0, 0.0)
        self.goal_position = (0.0, 0.0)
        self.obstacles = []
        self.current_mode = AvoidanceMode.PASSIVE
        self.computation_times = []
        self._vo_cache.clear()
        self._cache_timestamp = 0.0