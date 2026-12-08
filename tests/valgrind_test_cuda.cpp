#include <iostream>
#include <cuda_runtime.h>
#include "trajectory_kernels.cuh"

int main() {
    // Test geometric_dive_trajectory
    DiveTrajectoryParams params = {0};
    params.start_x = 0.0f;
    params.start_y = 0.0f;
    params.start_z = 100.0f;
    params.target_alt = 50.0f;
    params.dive_angle_deg = 45.0f;
    params.max_speed = 25.0f;
    params.max_dive_speed = 30.0f;
    params.max_dive_angle_deg = 60.0f;
    params.num_points = 50;

    TrajectoryPoint* output = new TrajectoryPoint[51];

    for (int i = 0; i < 1000; ++i) {
        launch_geometric_dive_trajectory(&params, output, 50);
        cudaDeviceSynchronize();
    }

    // Test spiral_dive_trajectory
    SpiralDiveParams spiral_params = {0};
    spiral_params.start_x = 0.0f;
    spiral_params.start_y = 0.0f;
    spiral_params.start_z = 100.0f;
    spiral_params.radius = 50.0f;
    spiral_params.turns = 3.0f;
    spiral_params.descent_rate = 10.0f;
    spiral_params.duration = 10.0f;
    spiral_params.num_points = 50;

    for (int i = 0; i < 1000; ++i) {
        launch_spiral_dive_trajectory(&spiral_params, output, 50);
        cudaDeviceSynchronize();
    }

    // Test sine_dive_trajectory
    SineDiveParams sine_params = {0};
    sine_params.start_x = 0.0f;
    sine_params.start_y = 0.0f;
    sine_params.start_z = 100.0f;
    sine_params.amplitude = 20.0f;
    sine_params.frequency = 0.5f;
    sine_params.descent_rate = 15.0f;
    sine_params.duration = 10.0f;
    sine_params.num_points = 50;

    for (int i = 0; i < 1000; ++i) {
        launch_sine_dive_trajectory(&sine_params, output, 50);
        cudaDeviceSynchronize();
    }

    // Test jink_trajectory
    JinkParams jink_params = {0};
    jink_params.start_x = 0.0f;
    jink_params.start_y = 0.0f;
    jink_params.start_z = 100.0f;
    jink_params.speed = 20.0f;
    jink_params.descent_rate = 10.0f;
    jink_params.duration = 10.0f;
    jink_params.num_segments = 20;
    jink_params.seed = 42;

    // Allocate device memory for seed state
    unsigned int *d_seed_state;
    cudaMalloc(&d_seed_state, sizeof(unsigned int));
    cudaMemcpy(d_seed_state, &jink_params.seed, sizeof(unsigned int), cudaMemcpyHostToDevice);

    for (int i = 0; i < 1000; ++i) {
        launch_jink_trajectory(&jink_params, output, 20, d_seed_state);
        cudaDeviceSynchronize();
    }

    cudaFree(d_seed_state);

    // Test lut_interpolate
    CachedTrajectory cache;
    cache.num_points = 51;
    cache.points = output;  // Reuse output array as cache

    for (int i = 0; i < 1000; ++i) {
        launch_lut_interpolate(&cache, 2.0f, 0.5f, output, 20);
        cudaDeviceSynchronize();
    }

    delete[] output;
    std::cout << "CUDA kernel tests completed" << std::endl;
    return 0;
}