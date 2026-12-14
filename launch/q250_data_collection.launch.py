"""Gazebo SITL Data Collection Launch File (ROS2 Python)"""

from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument, IncludeLaunchDescription, OpaqueFunction
from launch.conditions import IfCondition
from launch.launch_description_sources import PythonLaunchDescriptionSource
from launch.substitutions import LaunchConfiguration, PathJoinSubstitution, FindPackageShare
from launch_ros.actions import Node


def generate_launch_description():
    # Launch arguments
    model_arg = DeclareLaunchArgument(
        'model', default_value='q250_v3_opti',
        description='PX4 model name'
    )
    world_arg = DeclareLaunchArgument(
        'world',
        default_value=PathJoinSubstitution([FindPackageShare('px4_simulation'), 'worlds', 'empty.world']),
        description='Gazebo world file'
    )
    headless_arg = DeclareLaunchArgument(
        'headless', default_value='true',
        description='Run Gazebo headless'
    )
    collection_enabled_arg = DeclareLaunchArgument(
        'collection_enabled', default_value='true',
        description='Enable data collection'
    )

    # PX4 SITL
    px4_sitl = IncludeLaunchDescription(
        PythonLaunchDescriptionSource([
            PathJoinSubstitution([FindPackageShare('px4_simulation'), 'launch', 'px4_sitl.launch.py'])
        ]),
        launch_arguments={
            'model': LaunchConfiguration('model'),
            'world': LaunchConfiguration('world'),
            'headless': LaunchConfiguration('headless'),
        }.items()
    )

    # MAVROS
    mavros = IncludeLaunchDescription(
        PythonLaunchDescriptionSource([
            PathJoinSubstitution([FindPackageShare('mavros'), 'launch', 'px4.launch.py'])
        ]),
        launch_arguments={
            'fcu_url': 'udp://:14540@127.0.0.1:14557',
            'gcs_url': 'udp://@127.0.0.1:14550',
            'tgt_system': '1',
            'tgt_component': '1',
        }.items()
    )

    # Gazebo Camera Bridge
    camera_bridge = Node(
        package='ros_gz_bridge',
        executable='parameter_bridge',
        name='camera_bridge',
        output='screen',
        parameters=[{
            'config_file': PathJoinSubstitution([
                FindPackageShare('q250_v3_opti'), 'config', 'ros_gz_bridge.yaml'
            ])
        }]
    )

    # Static TF for camera frames
    base_to_camera_left = Node(
        package='tf2_ros',
        executable='static_transform_publisher',
        name='base_to_camera_left',
        arguments=['0.05', '-0.06', '0.02', '0', '0', '0', 'base_link', 'camera_left_link']
    )

    base_to_camera_right = Node(
        package='tf2_ros',
        executable='static_transform_publisher',
        name='base_to_camera_right',
        arguments=['0.05', '0.06', '0.02', '0', '0', '0', 'base_link', 'camera_right_link']
    )

    # Ground Truth Publisher
    ground_truth_publisher = Node(
        package='px4_simulation',
        executable='ground_truth_publisher',
        name='ground_truth_publisher',
        output='screen',
        parameters=[{'model_name': LaunchConfiguration('model')}]
    )

    # Data Collector Node
    gazebo_data_collector = Node(
        package='q250_v3_opti',
        executable='gazebo_data_collector',
        name='gazebo_data_collector',
        output='screen',
        condition=IfCondition(LaunchConfiguration('collection_enabled')),
        parameters=[{
            'output_dir': '/home/user/datasets/q250_vio_sitl',
            'max_sequences': 100,
            'pattern_duration': 30.0,
            'camera_fps': 30.0,
            'pattern_types': ['hover', 'circle', 'figure8', 'random_walk'],
            'lighting_conditions': ['bright', 'dim', 'shadows'],
            'texture_types': ['high', 'medium', 'low'],
        }]
    )

    # RViz
    rviz = Node(
        package='rviz2',
        executable='rviz2',
        name='rviz2',
        output='screen',
        arguments=['-d', PathJoinSubstitution([
            FindPackageShare('q250_v3_opti'), 'config', 'rviz', 'data_collection.rviz'
        ])]
    )

    return LaunchDescription([
        model_arg,
        world_arg,
        headless_arg,
        collection_enabled_arg,
        px4_sitl,
        mavros,
        camera_bridge,
        base_to_camera_left,
        base_to_camera_right,
        ground_truth_publisher,
        gazebo_data_collector,
        rviz,
    ])