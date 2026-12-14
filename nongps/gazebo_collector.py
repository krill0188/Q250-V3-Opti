#!/usr/bin/env python3
"""
Gazebo SITL Data Collection Integration for Q250-V3-Opti

Connects to running PX4 SITL + Gazebo and collects synchronized sensor data
using MAVROS/ROS2 topics.
"""

import asyncio
import rclpy
from rclpy.node import Node
from rclpy.qos import QoSProfile, ReliabilityPolicy, HistoryPolicy

from sensor_msgs.msg import Image, Imu, CameraInfo
from nav_msgs.msg import Odometry
from geometry_msgs.msg import PoseStamped, TwistStamped
from mavros_msgs.msg import State

from cv_bridge import CvBridge
import cv2
import numpy as np
import message_filters

from nongps.data_collector import (
    SimulationDataCollector,
    DataCollectorConfig,
)


class GazeboDataCollector(Node):
    """
    ROS2 node that collects synchronized data from Gazebo SITL.
    """

    def __init__(self, config: DataCollectorConfig):
        super().__init__('gazebo_data_collector')
        self.config = config
        self.collector = SimulationDataCollector(config)
        self.bridge = CvBridge()

        # State
        self.current_sequence = None
        self.frame_count = 0
        self.collection_active = False

        # Buffers for synchronization
        self.latest_left = None
        self.latest_right = None
        self.latest_depth = None
        self.latest_imu = None
        self.latest_odom = None
        self.latest_gt_pose = None

        # Camera info
        self.camera_info_left = None
        self.camera_info_right = None

        # Setup subscribers with synchronized topics
        self._setup_subscribers()

        # Timer for data collection loop
        self.collection_timer = self.create_timer(
            1.0 / self.config.camera_fps,
            self.collection_callback
        )

        self.get_logger().info("Gazebo Data Collector initialized")

    def _setup_subscribers(self):
        """Setup synchronized subscribers for all sensor topics."""

        # QoS for sensor data (best effort, keep last)
        sensor_qos = QoSProfile(
            reliability=ReliabilityPolicy.BEST_EFFORT,
            history=HistoryPolicy.KEEP_LAST,
            depth=10
        )

        # Stereo cameras
        self.left_sub = message_filters.Subscriber(
            self, Image, '/camera/left/image_raw', qos_profile=sensor_qos)
        self.right_sub = message_filters.Subscriber(
            self, Image, '/camera/right/image_raw', qos_profile=sensor_qos)
        self.depth_sub = message_filters.Subscriber(
            self, Image, '/camera/depth/image_raw', qos_profile=sensor_qos)

        # IMU
        self.imu_sub = self.create_subscription(
            Imu, '/imu/data', self.imu_callback, qos_profile=sensor_qos)

        # Ground truth odometry (from Gazebo)
        self.odom_sub = self.create_subscription(
            Odometry, '/ground_truth/odometry', self.odom_callback, qos_profile=sensor_qos)

        # MAVROS state
        self.state_sub = self.create_subscription(
            State, '/mavros/state', self.state_callback, qos_profile=sensor_qos)

        # Synchronize stereo + depth (approximate time sync)
        self.sync = message_filters.ApproximateTimeSynchronizer(
            [self.left_sub, self.right_sub, self.depth_sub],
            queue_size=10,
            slop=0.05  # 50ms tolerance
        )
        self.sync.registerCallback(self.stereo_callback)

        # Camera info (for intrinsics)
        self.caminfo_left_sub = self.create_subscription(
            CameraInfo, '/camera/left/camera_info', self.caminfo_left_callback, 10)
        self.caminfo_right_sub = self.create_subscription(
            CameraInfo, '/camera/right/camera_info', self.caminfo_right_callback, 10)

    def caminfo_left_callback(self, msg: CameraInfo):
        """Store left camera intrinsics."""
        if self.camera_info_left is None:
            self.camera_info_left = msg
            self.get_logger().info("Received left camera info")

    def caminfo_right_callback(self, msg: CameraInfo):
        """Store right camera intrinsics."""
        if self.camera_info_right is None:
            self.camera_info_right = msg
            self.get_logger().info("Received right camera info")

    def stereo_callback(self, left_msg: Image, right_msg: Image, depth_msg: Image):
        """Synchronized stereo + depth callback."""
        try:
            self.latest_left = self.bridge.imgmsg_to_cv2(left_msg, desired_encoding='bgr8')
            self.latest_right = self.bridge.imgmsg_to_cv2(right_msg, desired_encoding='bgr8')
            self.latest_depth = self.bridge.imgmsg_to_cv2(depth_msg, desired_encoding='32FC1')
        except Exception as e:
            self.get_logger().error(f"Image conversion failed: {e}")

    def imu_callback(self, msg: Imu):
        """IMU callback."""
        self.latest_imu = {
            'timestamp': msg.header.stamp.sec + msg.header.stamp.nanosec * 1e-9,
            'accel': [msg.linear_acceleration.x, msg.linear_acceleration.y, msg.linear_acceleration.z],
            'gyro': [msg.angular_velocity.x, msg.angular_velocity.y, msg.angular_velocity.z],
        }

    def odom_callback(self, msg: Odometry):
        """Ground truth odometry callback."""
        self.latest_gt_pose = {
            'timestamp': msg.header.stamp.sec + msg.header.stamp.nanosec * 1e-9,
            'position': [
                msg.pose.pose.position.x,
                msg.pose.pose.position.y,
                msg.pose.pose.position.z,
            ],
            'quaternion': [
                msg.pose.pose.orientation.w,
                msg.pose.pose.orientation.x,
                msg.pose.pose.orientation.y,
                msg.pose.pose.orientation.z,
            ],
            'velocity': [
                msg.twist.twist.linear.x,
                msg.twist.twist.linear.y,
                msg.twist.twist.linear.z,
            ],
        }

    def state_callback(self, msg: State):
        """MAVROS state callback."""
        # Could use for mode detection, arming state, etc.
        pass

    def start_collection(self, pattern: str, lighting: str, texture: str):
        """Start a new data collection sequence."""
        if self.collection_active:
            self.get_logger().warn("Collection already active")
            return

        self.current_sequence = self.collector.current_sequence
        self.collection_active = True
        self.frame_count = 0
        self.get_logger().info(f"Started collection: {pattern}/{lighting}/{texture}")

    def stop_collection(self):
        """Stop current collection and save data."""
        if not self.collection_active:
            return

        self.collection_active = False
        self.get_logger().info(f"Stopped collection after {self.frame_count} frames")

        # The collector handles saving in its async loop
        # We just signal completion

    def collection_callback(self):
        """Main collection loop - called at camera FPS."""
        if not self.collection_active:
            return

        # Check if we have all required data
        if (self.latest_left is None or self.latest_right is None or
            self.latest_imu is None or self.latest_gt_pose is None):
            return

        # Save frame data
        self._save_frame()

        self.frame_count += 1

    def _save_frame(self):
        """Save current frame to collector buffers."""
        if self.current_sequence is None:
            return

        seq = self.current_sequence
        i = self.frame_count

        # Save images
        left_path = f"images_left/{seq.sequence_id}_{i:05d}.png"
        right_path = f"images_right/{seq.sequence_id}_{i:05d}.png"

        cv2.imwrite(str(self.collector.output_path / left_path), self.latest_left)
        cv2.imwrite(str(self.collector.output_path / right_path), self.latest_right)

        if self.config.save_depth_gt and self.latest_depth is not None:
            depth_path = f"depth/{seq.sequence_id}_{i:05d}.npy"
            np.save(self.collector.output_path / depth_path, self.latest_depth)
            seq.depth_gt_files.append(depth_path)

        # Buffer IMU and poses (the collector saves these in batches)
        seq.image_files.append(left_path)
        seq.image_right_files.append(right_path)

        # Store in collector's buffers for later saving
        if not hasattr(self.collector, '_imu_buffer'):
            self.collector._imu_buffer = []
            self.collector._pose_buffer = []
            self.collector._vel_buffer = []

        self.collector._imu_buffer.append(self.latest_imu)
        self.collector._pose_buffer.append(self.latest_gt_pose)
        self.collector._vel_buffer.append({
            'timestamp': self.latest_gt_pose['timestamp'],
            'velocity': self.latest_gt_pose['velocity'],
        })

        # Compute optical flow GT if enabled
        if self.config.save_optical_flow_gt and i > 0 and len(seq.image_files) >= 2:
            # This would use the previous frame
            pass


async def run_collection_scenarios(
    config: DataCollectorConfig,
    node: GazeboDataCollector,
):
    """Run predefined collection scenarios."""
    scenarios = []

    for pattern in config.pattern_types:
        for lighting in config.lighting_conditions:
            for texture in config.texture_types:
                scenarios.append((pattern, lighting, texture))

    for pattern, lighting, texture in scenarios:
        if node.collector.sequence_count >= config.max_sequences:
            break

        node.get_logger().info(f"Starting scenario: {pattern}/{lighting}/{texture}")

        # Start collection
        node.start_collection(pattern, lighting, texture)

        # Wait for sequence duration
        await asyncio.sleep(config.pattern_duration)

        # Stop collection
        node.stop_collection()

        # Save metadata
        node.collector._save_sequence_metadata(node.current_sequence)
        node.collector.sequence_count += 1

        # Small delay between sequences
        await asyncio.sleep(2.0)

    # Save dataset index
    node.collector._save_dataset_index([])  # Would need collected sequences list


def main(args=None):
    rclpy.init(args=args)

    # Configuration
    config = DataCollectorConfig(
        output_dir="/home/user/datasets/q250_vio_sitl",
        sequence_length=10,
        max_sequences=100,
        pattern_types=["hover", "circle", "figure8", "random_walk"],
        lighting_conditions=["bright", "dim"],
        texture_types=["high", "medium"],
        pattern_duration=30.0,
    )

    node = GazeboDataCollector(config)

    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.destroy_node()
        rclpy.shutdown()


if __name__ == '__main__':
    main()