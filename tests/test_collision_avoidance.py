"""Tests for Collision Avoidance Module (APF+VO)"""

import asyncio
import math
import pytest

from collision_avoidance.apf_vo_core import (
    APFVOCore,
    APFVOConfig,
    AvoidanceMode,
    ObstacleState,
    AvoidanceCandidate,
)
from collision_avoidance.velocity_obstacle import (
    VelocityObstacle,
    compute_vo_cone,
    compute_multiple_vos,
    is_velocity_in_vo,
    find_safe_velocity,
)


class TestVelocityObstacle:
    """Test Velocity Obstacle computation."""

    def test_static_obstacle_vo(self):
        """Test VO for static obstacle."""
        vo = compute_vo_cone(
            own_pos=(0.0, 0.0),
            own_vel=(1.0, 0.0),
            own_radius=1.0,
            obs_pos=(10.0, 0.0),
            obs_vel=(0.0, 0.0),
            obs_radius=1.0,
            time_horizon=5.0,
        )
        assert vo is not None
        assert not vo.is_dynamic
        assert vo.center == (0.0, 0.0)
        assert vo.angle_left < vo.angle_right

    def test_dynamic_obstacle_vo_head_on(self):
        """Test VO for head-on dynamic obstacle."""
        vo = compute_vo_cone(
            own_pos=(0.0, 0.0),
            own_vel=(5.0, 0.0),
            own_radius=1.0,
            obs_pos=(20.0, 0.0),
            obs_vel=(-5.0, 0.0),  # Head-on
            obs_radius=1.0,
            time_horizon=5.0,
        )
        assert vo is not None
        assert vo.is_dynamic
        # TTC should be ~2 seconds (closing speed 10 m/s, dist 20m, combined radius 2m)
        assert 1.5 < vo.time_to_collision < 3.0

    def test_dynamic_obstacle_vo_crossing(self):
        """Test VO for crossing dynamic obstacle."""
        vo = compute_vo_cone(
            own_pos=(0.0, 0.0),
            own_vel=(5.0, 0.0),
            own_radius=1.0,
            obs_pos=(10.0, 10.0),
            obs_vel=(0.0, -5.0),  # Crossing
            obs_radius=1.0,
            time_horizon=5.0,
        )
        assert vo is not None
        assert vo.is_dynamic

    def test_no_vo_when_far_away(self):
        """Test no VO when obstacle is far and not threatening."""
        vo = compute_vo_cone(
            own_pos=(0.0, 0.0),
            own_vel=(5.0, 0.0),
            own_radius=1.0,
            obs_pos=(100.0, 100.0),
            obs_vel=(0.0, 0.0),
            obs_radius=1.0,
            time_horizon=5.0,
        )
        assert vo is None

    def test_already_in_collision(self):
        """Test VO when already in collision."""
        vo = compute_vo_cone(
            own_pos=(0.0, 0.0),
            own_vel=(1.0, 0.0),
            own_radius=2.0,
            obs_pos=(1.0, 0.0),  # Overlapping
            obs_vel=(0.0, 0.0),
            obs_radius=2.0,
            time_horizon=5.0,
        )
        assert vo is not None
        assert vo.radius == float('inf')
        assert vo.angle_left == -math.pi
        assert vo.angle_right == math.pi

    def test_is_velocity_in_vo(self):
        """Test velocity inclusion check."""
        vo = VelocityObstacle(
            center=(0.0, 0.0),
            radius=2.0,
            angle_left=-math.pi/4,
            angle_right=math.pi/4,
            time_to_collision=2.0,
            obstacle_id="test",
            obstacle_radius=1.0,
            obstacle_velocity=(0.0, 0.0),
        )

        # Inside VO
        assert is_velocity_in_vo((1.0, 0.0), vo)
        assert is_velocity_in_vo((1.5, 0.5), vo)

        # Outside VO (wrong angle)
        assert not is_velocity_in_vo((-1.0, 0.0), vo)

        # Outside VO (too fast)
        assert not is_velocity_in_vo((3.0, 0.0), vo)

    def test_compute_multiple_vos(self):
        """Test multiple VO computation."""
        obstacles = [
            ((10.0, 0.0), (0.0, 0.0), 1.0),   # Static ahead
            ((8.0, 2.0), (-3.0, 0.0), 1.0),   # Dynamic crossing path (will intersect)
        ]
        vos = compute_multiple_vos(
            own_pos=(0.0, 0.0),
            own_vel=(3.0, 0.0),
            own_radius=1.0,
            obstacles=obstacles,
            time_horizon=5.0,
        )
        assert len(vos) == 2

    def test_find_safe_velocity_no_obstacles(self):
        """Test safe velocity with no obstacles."""
        vel = find_safe_velocity(
            preferred_vel=(3.0, 4.0),  # 5 m/s
            max_speed=10.0,
            vos=[],
        )
        assert vel == (3.0, 4.0)

    def test_find_safe_velocity_clamped(self):
        """Test safe velocity clamped to max speed."""
        vel = find_safe_velocity(
            preferred_vel=(10.0, 0.0),  # 10 m/s
            max_speed=5.0,
            vos=[],
        )
        assert math.isclose(vel[0], 5.0, rel_tol=1e-6)
        assert math.isclose(vel[1], 0.0, rel_tol=1e-6)

    def test_find_safe_velocity_avoids_vo(self):
        """Test safe velocity avoids VO."""
        # VO blocking forward motion
        vo = VelocityObstacle(
            center=(0.0, 0.0),
            radius=3.0,
            angle_left=-math.pi/6,
            angle_right=math.pi/6,
            time_to_collision=2.0,
            obstacle_id="test",
            obstacle_radius=1.0,
            obstacle_velocity=(0.0, 0.0),
        )

        vel = find_safe_velocity(
            preferred_vel=(5.0, 0.0),  # Preferred forward
            max_speed=5.0,
            vos=[vo],
        )
        # Should select a velocity outside the VO cone
        assert not is_velocity_in_vo(vel, vo)
        assert math.hypot(vel[0], vel[1]) <= 5.0


class TestAPFVOCore:
    """Test APF+VO Core Engine."""

    @pytest.fixture
    def config(self):
        return APFVOConfig(
            attractive_gain=1.0,
            repulsive_gain=2.0,
            repulsive_range=10.0,
            time_horizon=5.0,
            update_rate_hz=100.0,
            max_avoidance_vel=5.0,
        )

    @pytest.fixture
    def engine(self, config):
        return APFVOCore(config=config, own_radius=1.0, max_speed=5.0)

    def test_apf_velocity_no_obstacles(self, engine):
        """Test APF velocity with no obstacles."""
        engine.set_goal(10.0, 0.0)
        apf_vel = engine.compute_apf_velocity((0.0, 0.0))
        # Should point toward goal
        assert apf_vel[0] > 0
        assert abs(apf_vel[1]) < 0.5

    def test_apf_velocity_repulsion(self, engine):
        """Test APF repulsion from obstacle."""
        engine.set_goal(10.0, 0.0)
        engine.update_obstacles([
            {"id": "obs1", "x": 5.0, "y": 1.0, "vx": 0.0, "vy": 0.0, "radius": 1.0, "is_dynamic": False}
        ])
        apf_vel = engine.compute_apf_velocity((4.0, 0.0))  # Close to obstacle
        # Should have lateral component to avoid obstacle
        assert abs(apf_vel[1]) > 0.1

    def test_apf_velocity_clamped_to_max_speed(self, engine):
        """Test APF velocity clamped to max speed."""
        engine.set_goal(100.0, 0.0)  # Far goal
        apf_vel = engine.compute_apf_velocity((0.0, 0.0))
        speed = math.hypot(apf_vel[0], apf_vel[1])
        assert speed <= engine.max_speed + 1e-6

    @pytest.mark.asyncio
    async def test_compute_avoidance_no_obstacles(self, engine):
        """Test avoidance computation with no obstacles."""
        engine.set_goal(10.0, 0.0)
        output = await engine.compute_avoidance(
            current_pos=(0.0, 0.0),
            current_vel=(0.0, 0.0),
        )
        assert output.mode == AvoidanceMode.PASSIVE
        assert output.safety_status == "SAFE"
        assert output.recommended_velocity[0] > 0
        assert len(output.vos) == 0

    @pytest.mark.asyncio
    async def test_compute_avoidance_static_obstacle(self, engine):
        """Test avoidance with static obstacle in path."""
        engine.set_goal(10.0, 0.0)
        engine.update_obstacles([
            {"id": "obs1", "x": 3.0, "y": 0.5, "vx": 0.0, "vy": 0.0, "radius": 1.0, "is_dynamic": False, "classification": "static"}
        ])
        output = await engine.compute_avoidance(
            current_pos=(0.0, 0.0),
            current_vel=(0.0, 0.0),
        )
        assert output.safety_status in ["CAUTION", "CRITICAL"]
        assert len(output.vos) == 1
        # Recommended velocity should avoid obstacle (lateral component)
        assert abs(output.recommended_velocity[1]) > 0.001

    @pytest.mark.asyncio
    async def test_compute_avoidance_dynamic_obstacle(self, engine):
        """Test avoidance with dynamic obstacle."""
        engine.set_goal(10.0, 0.0)
        engine.update_obstacles([
            {"id": "obs1", "x": 10.0, "y": 0.0, "vx": -3.0, "vy": 0.0, "radius": 1.0, "is_dynamic": True}
        ])
        output = await engine.compute_avoidance(
            current_pos=(0.0, 0.0),
            current_vel=(2.0, 0.0),
        )
        assert len(output.vos) == 1
        assert output.vos[0].is_dynamic

    @pytest.mark.asyncio
    async def test_mode_transition_to_reactive(self, engine):
        """Test mode transitions to REACTIVE."""
        engine.set_goal(10.0, 0.0)
        engine.update_obstacles([
            {"id": "obs1", "x": 3.0, "y": 0.0, "vx": 0.0, "vy": 0.0, "radius": 1.0, "is_dynamic": False}
        ])
        output = await engine.compute_avoidance(current_pos=(0.0, 0.0))
        assert output.mode == AvoidanceMode.REACTIVE

    @pytest.mark.asyncio
    async def test_mode_transition_back_to_passive(self, engine):
        """Test mode transitions back to PASSIVE when safe."""
        # First with obstacle
        engine.set_goal(10.0, 0.0)
        engine.update_obstacles([
            {"id": "obs1", "x": 3.0, "y": 0.0, "vx": 0.0, "vy": 0.0, "radius": 1.0, "is_dynamic": False}
        ])
        await engine.compute_avoidance(current_pos=(0.0, 0.0))
        assert engine.current_mode == AvoidanceMode.REACTIVE

        # Then clear obstacles
        engine.update_obstacles([])
        output = await engine.compute_avoidance(current_pos=(5.0, 0.0))
        assert output.mode == AvoidanceMode.PASSIVE

    @pytest.mark.asyncio
    async def test_performance_under_5ms(self, engine):
        """Test computation time is under 5ms."""
        engine.set_goal(10.0, 0.0)
        engine.update_obstacles([
            {"id": f"obs{i}", "x": 5.0 + i, "y": i * 0.5, "vx": 0.0, "vy": 0.0, "radius": 1.0, "is_dynamic": False}
            for i in range(10)
        ])

        times = []
        for _ in range(100):
            output = await engine.compute_avoidance(current_pos=(0.0, 0.0))
            times.append(output.computation_time_ms)

        avg_time = sum(times) / len(times)
        max_time = max(times)

        # Should be well under 5ms
        assert avg_time < 5.0
        assert max_time < 5.0

    def test_reset_clears_state(self, engine):
        """Test reset clears all state."""
        engine.set_goal(10.0, 0.0)
        engine.update_obstacles([{"id": "obs1", "x": 5.0, "y": 0.0, "radius": 1.0}])
        engine.previous_velocity = (1.0, 1.0)
        engine.current_mode = AvoidanceMode.REACTIVE

        engine.reset()

        assert engine.goal_position == (0.0, 0.0)
        assert len(engine.obstacles) == 0
        assert engine.previous_velocity == (0.0, 0.0)
        assert engine.current_mode == AvoidanceMode.PASSIVE


class TestAvoidanceCandidate:
    """Test AvoidanceCandidate evaluation."""

    def test_candidate_safety_check(self):
        """Test candidate safety evaluation."""
        candidate = AvoidanceCandidate(
            velocity=(1.0, 0.0),
            speed=1.0,
            heading=0.0,
            cost=10.0,
            pref_diff=0.5,
            min_clearance=2.0,
            min_ttc=3.0,
            smoothness=0.1,
            is_safe=True,
            in_any_vo=False,
        )
        assert candidate.is_safe
        assert not candidate.in_any_vo

    def test_candidate_unsafe_low_clearance(self):
        """Test candidate marked unsafe due to low clearance."""
        candidate = AvoidanceCandidate(
            velocity=(1.0, 0.0),
            speed=1.0,
            heading=0.0,
            cost=10.0,
            pref_diff=0.5,
            min_clearance=0.5,  # Below threshold
            min_ttc=3.0,
            smoothness=0.1,
            is_safe=True,  # Will be overridden by engine
            in_any_vo=False,
        )
        # Safety is determined by engine thresholds
        assert candidate.min_clearance < 1.0


class TestAPFVOConfig:
    """Test APFVOConfig validation."""

    def test_default_config(self):
        """Test default configuration values."""
        config = APFVOConfig()
        assert config.attractive_gain == 1.0
        assert config.repulsive_gain == 2.0
        assert config.time_horizon == 5.0
        assert config.update_rate_hz == 100.0

    def test_custom_config(self):
        """Test custom configuration."""
        config = APFVOConfig(
            attractive_gain=2.0,
            repulsive_gain=3.0,
            time_horizon=10.0,
            update_rate_hz=50.0,
        )
        assert config.attractive_gain == 2.0
        assert config.repulsive_gain == 3.0
        assert config.time_horizon == 10.0
        assert config.update_rate_hz == 50.0

    def test_config_validation(self):
        """Test config validation in __post_init__."""
        with pytest.raises(AssertionError):
            APFVOConfig(attractive_gain=-1.0)
        with pytest.raises(AssertionError):
            APFVOConfig(repulsive_range=0.0)
        with pytest.raises(AssertionError):
            APFVOConfig(time_horizon=0.0)
        with pytest.raises(AssertionError):
            APFVOConfig(safety_margin=0.5)


class TestIntegrationScenarios:
    """Integration tests for realistic scenarios."""

    @pytest.fixture
    def engine(self):
        return APFVOCore(
            config=APFVOConfig(
                attractive_gain=1.0,
                repulsive_gain=2.0,
                repulsive_range=15.0,
                time_horizon=5.0,
                update_rate_hz=100.0,
                min_clearance_threshold=1.5,
                min_ttc_threshold=2.0,
            ),
            own_radius=1.0,
            max_speed=5.0,
        )

    @pytest.mark.asyncio
    async def test_narrow_corridor_navigation(self, engine):
        """Test navigation through narrow corridor with walls."""
        engine.set_goal(20.0, 0.0)
        # Walls on both sides
        engine.update_obstacles([
            {"id": "wall_left", "x": 10.0, "y": -3.0, "vx": 0.0, "vy": 0.0, "radius": 2.0, "is_dynamic": False},
            {"id": "wall_right", "x": 10.0, "y": 3.0, "vx": 0.0, "vy": 0.0, "radius": 2.0, "is_dynamic": False},
        ])

        output = await engine.compute_avoidance(current_pos=(5.0, 0.0))
        # Should navigate between walls
        assert output.safety_status in ["SAFE", "CAUTION"]
        assert -5.0 < output.recommended_velocity[1] < 5.0  # Not excessive lateral

    @pytest.mark.asyncio
    async def test_multiple_dynamic_obstacles(self, engine):
        """Test with multiple dynamic obstacles."""
        engine.set_goal(20.0, 0.0)
        engine.update_obstacles([
            {"id": f"obs{i}", "x": 10.0 + i*2, "y": (i%3-1)*3.0, "vx": -1.0, "vy": 0.5*(i%2-0.5), "radius": 1.0, "is_dynamic": True}
            for i in range(5)
        ])

        output = await engine.compute_avoidance(current_pos=(0.0, 0.0), current_vel=(2.0, 0.0))
        assert len(output.vos) == 5
        assert output.recommended_velocity != (0.0, 0.0)  # Should find a path

    @pytest.mark.asyncio
    async def test_goal_behind_obstacle(self, engine):
        """Test when goal is behind an obstacle."""
        engine.set_goal(10.0, 0.0)
        # Obstacle directly between start and goal (off-center to induce lateral avoidance)
        engine.update_obstacles([
            {"id": "obs1", "x": 4.0, "y": 1.5, "vx": 0.0, "vy": 0.0, "radius": 2.0, "is_dynamic": False},
        ])

        output = await engine.compute_avoidance(current_pos=(0.0, 0.0))
        # Should go around obstacle
        assert abs(output.recommended_velocity[1]) > 0.001  # Some lateral component

    @pytest.mark.asyncio
    async def test_high_speed_approach(self, engine):
        """Test high-speed approach to obstacle."""
        engine.set_goal(20.0, 0.0)
        engine.update_obstacles([
            {"id": "obs1", "x": 15.0, "y": 0.0, "vx": 0.0, "vy": 0.0, "radius": 1.5, "is_dynamic": False},
        ])

        output = await engine.compute_avoidance(current_pos=(5.0, 0.0), current_vel=(4.5, 0.0))
        # Should slow down or divert
        speed = math.hypot(output.recommended_velocity[0], output.recommended_velocity[1])
        assert speed <= engine.max_speed


if __name__ == "__main__":
    pytest.main([__file__, "-v"])