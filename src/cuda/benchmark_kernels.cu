// =============================================================================
// Q250-V3-Opti: CUDA Kernel Performance Benchmark
// Micro-benchmark each kernel using CUDA events (10k iterations, discard 1k)
// Reports p50/p99 latency per kernel and end-to-end
// Outputs CSV with per-kernel stats
// =============================================================================

#include <cuda_runtime.h>
#include <cuda_fp16.h>
#include <cstdio>
#include <cstdlib>
#include <cmath>
#include <algorithm>
#include <vector>
#include <chrono>

#include "trajectory_kernels.cuh"

// =============================================================================
// Benchmark Configuration
// =============================================================================

#define WARMUP_ITERATIONS   1000
#define BENCHMARK_ITERATIONS 10000
#define TOTAL_ITERATIONS    (WARMUP_ITERATIONS + BENCHMARK_ITERATIONS)

// Test parameters
#define TEST_NUM_POINTS     50
#define TEST_NUM_SEGMENTS   20

// =============================================================================
// Statistics Helpers
// =============================================================================

struct KernelStats {
    const char* name;
    std::vector<float> latencies_ms;  // in milliseconds
    
    void add_latency(float ms) {
        latencies_ms.push_back(ms);
    }
    
    void sort_latencies() {
        std::sort(latencies_ms.begin(), latencies_ms.end());
    }
    
    float percentile(float p) const {
        if (latencies_ms.empty()) return 0.0f;
        size_t idx = static_cast<size_t>(p * (latencies_ms.size() - 1));
        return latencies_ms[idx];
    }
    
    float mean() const {
        if (latencies_ms.empty()) return 0.0f;
        float sum = 0.0f;
        for (float v : latencies_ms) sum += v;
        return sum / latencies_ms.size();
    }
    
    float stddev() const {
        if (latencies_ms.size() < 2) return 0.0f;
        float m = mean();
        float sum = 0.0f;
        for (float v : latencies_ms) sum += (v - m) * (v - m);
        return sqrtf(sum / (latencies_ms.size() - 1));
    }
    
    void print() const {
        printf("%-30s: p50=%.4f ms, p99=%.4f ms, mean=%.4f ms, std=%.4f ms, min=%.4f, max=%.4f\n",
               name, percentile(0.50f), percentile(0.99f), mean(), stddev(),
               latencies_ms.front(), latencies_ms.back());
    }
    
    void write_csv_row(FILE* f) const {
        fprintf(f, "%s,%.6f,%.6f,%.6f,%.6f,%.6f,%.6f,%zu\n",
                name, percentile(0.50f), percentile(0.99f), mean(), stddev(),
                latencies_ms.front(), latencies_ms.back(), latencies_ms.size());
    }
};

// =============================================================================
// CUDA Error Checking
// =============================================================================

#define CUDA_CHECK(call) \
    do { \
        cudaError_t err = call; \
        if (err != cudaSuccess) { \
            fprintf(stderr, "CUDA error at %s:%d - %s: %s\n", \
                    __FILE__, __LINE__, #call, cudaGetErrorString(err)); \
            exit(1); \
        } \
    } while(0)

// =============================================================================
// Benchmark: Single Kernel
// =============================================================================

void benchmark_geometric_dive(KernelStats& stats) {
    DiveTrajectoryParams params = {
        .start_x = 0.0f, .start_y = 0.0f, .start_z = 100.0f,
        .target_alt = 50.0f, .dive_angle_deg = 45.0f,
        .max_speed = 25.0f, .max_dive_speed = 30.0f,
        .max_dive_angle_deg = 60.0f, .num_points = TEST_NUM_POINTS
    };
    
    DiveTrajectoryParams* d_params;
    TrajectoryPoint* d_output;
    CUDA_CHECK(cudaMalloc(&d_params, sizeof(DiveTrajectoryParams)));
    CUDA_CHECK(cudaMalloc(&d_output, (TEST_NUM_POINTS + 1) * sizeof(TrajectoryPoint)));
    CUDA_CHECK(cudaMemcpy(d_params, &params, sizeof(DiveTrajectoryParams), cudaMemcpyHostToDevice));
    
    dim3 block(256);
    dim3 grid((TEST_NUM_POINTS + 1 + 255) / 256);
    
    cudaEvent_t start, stop;
    CUDA_CHECK(cudaEventCreate(&start));
    CUDA_CHECK(cudaEventCreate(&stop));
    
    // Warmup
    for (int i = 0; i < WARMUP_ITERATIONS; ++i) {
        geometric_dive_trajectory_kernel<<<grid, block>>>(d_params, d_output);
    }
    CUDA_CHECK(cudaDeviceSynchronize());
    
    // Benchmark
    stats.latencies_ms.reserve(BENCHMARK_ITERATIONS);
    for (int i = 0; i < BENCHMARK_ITERATIONS; ++i) {
        CUDA_CHECK(cudaEventRecord(start));
        geometric_dive_trajectory_kernel<<<grid, block>>>(d_params, d_output);
        CUDA_CHECK(cudaEventRecord(stop));
        CUDA_CHECK(cudaEventSynchronize(stop));
        
        float ms = 0.0f;
        CUDA_CHECK(cudaEventElapsedTime(&ms, start, stop));
        stats.add_latency(ms);
    }
    
    CUDA_CHECK(cudaEventDestroy(start));
    CUDA_CHECK(cudaEventDestroy(stop));
    cudaFree(d_params);
    cudaFree(d_output);
}

void benchmark_spiral_dive(KernelStats& stats) {
    SpiralDiveParams params = {
        .start_x = 0.0f, .start_y = 0.0f, .start_z = 100.0f,
        .radius = 50.0f, .turns = 3.0f,
        .descent_rate = 10.0f, .duration = 10.0f,
        .num_points = TEST_NUM_POINTS
    };
    
    SpiralDiveParams* d_params;
    TrajectoryPoint* d_output;
    CUDA_CHECK(cudaMalloc(&d_params, sizeof(SpiralDiveParams)));
    CUDA_CHECK(cudaMalloc(&d_output, (TEST_NUM_POINTS + 1) * sizeof(TrajectoryPoint)));
    CUDA_CHECK(cudaMemcpy(d_params, &params, sizeof(SpiralDiveParams), cudaMemcpyHostToDevice));
    
    dim3 block(256);
    dim3 grid((TEST_NUM_POINTS + 1 + 255) / 256);
    
    cudaEvent_t start, stop;
    CUDA_CHECK(cudaEventCreate(&start));
    CUDA_CHECK(cudaEventCreate(&stop));
    
    for (int i = 0; i < WARMUP_ITERATIONS; ++i) {
        spiral_dive_trajectory_kernel<<<grid, block>>>(d_params, d_output);
    }
    CUDA_CHECK(cudaDeviceSynchronize());
    
    stats.latencies_ms.reserve(BENCHMARK_ITERATIONS);
    for (int i = 0; i < BENCHMARK_ITERATIONS; ++i) {
        CUDA_CHECK(cudaEventRecord(start));
        spiral_dive_trajectory_kernel<<<grid, block>>>(d_params, d_output);
        CUDA_CHECK(cudaEventRecord(stop));
        CUDA_CHECK(cudaEventSynchronize(stop));
        
        float ms = 0.0f;
        CUDA_CHECK(cudaEventElapsedTime(&ms, start, stop));
        stats.add_latency(ms);
    }
    
    CUDA_CHECK(cudaEventDestroy(start));
    CUDA_CHECK(cudaEventDestroy(stop));
    cudaFree(d_params);
    cudaFree(d_output);
}

void benchmark_sine_dive(KernelStats& stats) {
    SineDiveParams params = {
        .start_x = 0.0f, .start_y = 0.0f, .start_z = 100.0f,
        .amplitude = 20.0f, .frequency = 0.5f,
        .descent_rate = 15.0f, .duration = 10.0f,
        .num_points = TEST_NUM_POINTS
    };
    
    SineDiveParams* d_params;
    TrajectoryPoint* d_output;
    CUDA_CHECK(cudaMalloc(&d_params, sizeof(SineDiveParams)));
    CUDA_CHECK(cudaMalloc(&d_output, (TEST_NUM_POINTS + 1) * sizeof(TrajectoryPoint)));
    CUDA_CHECK(cudaMemcpy(d_params, &params, sizeof(SineDiveParams), cudaMemcpyHostToDevice));
    
    dim3 block(256);
    dim3 grid((TEST_NUM_POINTS + 1 + 255) / 256);
    
    cudaEvent_t start, stop;
    CUDA_CHECK(cudaEventCreate(&start));
    CUDA_CHECK(cudaEventCreate(&stop));
    
    for (int i = 0; i < WARMUP_ITERATIONS; ++i) {
        sine_dive_trajectory_kernel<<<grid, block>>>(d_params, d_output);
    }
    CUDA_CHECK(cudaDeviceSynchronize());
    
    stats.latencies_ms.reserve(BENCHMARK_ITERATIONS);
    for (int i = 0; i < BENCHMARK_ITERATIONS; ++i) {
        CUDA_CHECK(cudaEventRecord(start));
        sine_dive_trajectory_kernel<<<grid, block>>>(d_params, d_output);
        CUDA_CHECK(cudaEventRecord(stop));
        CUDA_CHECK(cudaEventSynchronize(stop));
        
        float ms = 0.0f;
        CUDA_CHECK(cudaEventElapsedTime(&ms, start, stop));
        stats.add_latency(ms);
    }
    
    CUDA_CHECK(cudaEventDestroy(start));
    CUDA_CHECK(cudaEventDestroy(stop));
    cudaFree(d_params);
    cudaFree(d_output);
}

void benchmark_jink_trajectory(KernelStats& stats) {
    JinkParams params = {
        .start_x = 0.0f, .start_y = 0.0f, .start_z = 100.0f,
        .speed = 20.0f, .descent_rate = 10.0f,
        .duration = 10.0f, .num_segments = TEST_NUM_SEGMENTS,
        .seed = 0xDEADBEEF
    };
    
    JinkParams* d_params;
    TrajectoryPoint* d_output;
    unsigned int* d_seed_state;
    CUDA_CHECK(cudaMalloc(&d_params, sizeof(JinkParams)));
    CUDA_CHECK(cudaMalloc(&d_output, (TEST_NUM_SEGMENTS + 1) * sizeof(TrajectoryPoint)));
    CUDA_CHECK(cudaMalloc(&d_seed_state, sizeof(unsigned int)));
    CUDA_CHECK(cudaMemcpy(d_params, &params, sizeof(JinkParams), cudaMemcpyHostToDevice));
    CUDA_CHECK(cudaMemcpy(d_seed_state, &params.seed, sizeof(unsigned int), cudaMemcpyHostToDevice));
    
    dim3 block(256);
    dim3 grid((TEST_NUM_SEGMENTS + 1 + 255) / 256);
    
    cudaEvent_t start, stop;
    CUDA_CHECK(cudaEventCreate(&start));
    CUDA_CHECK(cudaEventCreate(&stop));
    
    for (int i = 0; i < WARMUP_ITERATIONS; ++i) {
        random_jink_trajectory_kernel<<<grid, block>>>(d_params, d_output, d_seed_state);
    }
    CUDA_CHECK(cudaDeviceSynchronize());
    
    stats.latencies_ms.reserve(BENCHMARK_ITERATIONS);
    for (int i = 0; i < BENCHMARK_ITERATIONS; ++i) {
        CUDA_CHECK(cudaEventRecord(start));
        random_jink_trajectory_kernel<<<grid, block>>>(d_params, d_output, d_seed_state);
        CUDA_CHECK(cudaEventRecord(stop));
        CUDA_CHECK(cudaEventSynchronize(stop));
        
        float ms = 0.0f;
        CUDA_CHECK(cudaEventElapsedTime(&ms, start, stop));
        stats.add_latency(ms);
    }
    
    CUDA_CHECK(cudaEventDestroy(start));
    CUDA_CHECK(cudaEventDestroy(stop));
    cudaFree(d_params);
    cudaFree(d_output);
    cudaFree(d_seed_state);
}

void benchmark_lut_interpolate(KernelStats& stats) {
    const int cache_points = 100;
    const int output_points = 50;
    
    // Create cache on host
    TrajectoryPoint* h_cache = new TrajectoryPoint[cache_points];
    for (int i = 0; i < cache_points; ++i) {
        float t = static_cast<float>(i) / (cache_points - 1);
        h_cache[i] = {10.0f * t, 5.0f * t, 100.0f - 50.0f * t, 
                      10.0f, 5.0f, -50.0f, 10.0f * t};
    }
    
    TrajectoryPoint* d_cache_points;
    TrajectoryPoint* d_output;
    CUDA_CHECK(cudaMalloc(&d_cache_points, cache_points * sizeof(TrajectoryPoint)));
    CUDA_CHECK(cudaMalloc(&d_output, output_points * sizeof(TrajectoryPoint)));
    CUDA_CHECK(cudaMemcpy(d_cache_points, h_cache, cache_points * sizeof(TrajectoryPoint), cudaMemcpyHostToDevice));
    
    CachedTrajectory d_cache;
    d_cache.num_points = cache_points;
    d_cache.points = d_cache_points;
    
    dim3 block(256);
    dim3 grid((output_points + 255) / 256);
    
    cudaEvent_t start, stop;
    CUDA_CHECK(cudaEventCreate(&start));
    CUDA_CHECK(cudaEventCreate(&stop));
    
    for (int i = 0; i < WARMUP_ITERATIONS; ++i) {
        lut_interpolate_kernel<<<grid, block>>>(&d_cache, 2.0f, 0.5f, d_output, output_points);
    }
    CUDA_CHECK(cudaDeviceSynchronize());
    
    stats.latencies_ms.reserve(BENCHMARK_ITERATIONS);
    for (int i = 0; i < BENCHMARK_ITERATIONS; ++i) {
        CUDA_CHECK(cudaEventRecord(start));
        lut_interpolate_kernel<<<grid, block>>>(&d_cache, 2.0f, 0.5f, d_output, output_points);
        CUDA_CHECK(cudaEventRecord(stop));
        CUDA_CHECK(cudaEventSynchronize(stop));
        
        float ms = 0.0f;
        CUDA_CHECK(cudaEventElapsedTime(&ms, start, stop));
        stats.add_latency(ms);
    }
    
    CUDA_CHECK(cudaEventDestroy(start));
    CUDA_CHECK(cudaEventDestroy(stop));
    cudaFree(d_cache_points);
    cudaFree(d_output);
    delete[] h_cache;
}

// =============================================================================
// End-to-End Benchmark (All kernels in sequence)
// =============================================================================

void benchmark_end_to_end(KernelStats& stats) {
    // Pre-allocate all buffers
    DiveTrajectoryParams dive_params = {0, 0, 100, 50, 45, 25, 30, 60, TEST_NUM_POINTS};
    SpiralDiveParams spiral_params = {0, 0, 100, 50, 3, 10, 10, TEST_NUM_POINTS};
    SineDiveParams sine_params = {0, 0, 100, 20, 0.5, 15, 10, TEST_NUM_POINTS};
    JinkParams jink_params = {0, 0, 100, 20, 10, 10, TEST_NUM_SEGMENTS, 0xDEADBEEF};
    
    DiveTrajectoryParams* d_dive_params;
    SpiralDiveParams* d_spiral_params;
    SineDiveParams* d_sine_params;
    JinkParams* d_jink_params;
    TrajectoryPoint* d_dive_out;
    TrajectoryPoint* d_spiral_out;
    TrajectoryPoint* d_sine_out;
    TrajectoryPoint* d_jink_out;
    unsigned int* d_seed_state;
    
    CUDA_CHECK(cudaMalloc(&d_dive_params, sizeof(DiveTrajectoryParams)));
    CUDA_CHECK(cudaMalloc(&d_spiral_params, sizeof(SpiralDiveParams)));
    CUDA_CHECK(cudaMalloc(&d_sine_params, sizeof(SineDiveParams)));
    CUDA_CHECK(cudaMalloc(&d_jink_params, sizeof(JinkParams)));
    CUDA_CHECK(cudaMalloc(&d_dive_out, (TEST_NUM_POINTS + 1) * sizeof(TrajectoryPoint)));
    CUDA_CHECK(cudaMalloc(&d_spiral_out, (TEST_NUM_POINTS + 1) * sizeof(TrajectoryPoint)));
    CUDA_CHECK(cudaMalloc(&d_sine_out, (TEST_NUM_POINTS + 1) * sizeof(TrajectoryPoint)));
    CUDA_CHECK(cudaMalloc(&d_jink_out, (TEST_NUM_SEGMENTS + 1) * sizeof(TrajectoryPoint)));
    CUDA_CHECK(cudaMalloc(&d_seed_state, sizeof(unsigned int)));
    
    CUDA_CHECK(cudaMemcpy(d_dive_params, &dive_params, sizeof(DiveTrajectoryParams), cudaMemcpyHostToDevice));
    CUDA_CHECK(cudaMemcpy(d_spiral_params, &spiral_params, sizeof(SpiralDiveParams), cudaMemcpyHostToDevice));
    CUDA_CHECK(cudaMemcpy(d_sine_params, &sine_params, sizeof(SineDiveParams), cudaMemcpyHostToDevice));
    CUDA_CHECK(cudaMemcpy(d_jink_params, &jink_params, sizeof(JinkParams), cudaMemcpyHostToDevice));
    CUDA_CHECK(cudaMemcpy(d_seed_state, &jink_params.seed, sizeof(unsigned int), cudaMemcpyHostToDevice));
    
    dim3 block(256);
    dim3 grid_dive((TEST_NUM_POINTS + 1 + 255) / 256);
    dim3 grid_spiral((TEST_NUM_POINTS + 1 + 255) / 256);
    dim3 grid_sine((TEST_NUM_POINTS + 1 + 255) / 256);
    dim3 grid_jink((TEST_NUM_SEGMENTS + 1 + 255) / 256);
    
    cudaEvent_t start, stop;
    CUDA_CHECK(cudaEventCreate(&start));
    CUDA_CHECK(cudaEventCreate(&stop));
    
    // Warmup
    for (int i = 0; i < WARMUP_ITERATIONS; ++i) {
        geometric_dive_trajectory_kernel<<<grid_dive, block>>>(d_dive_params, d_dive_out);
        spiral_dive_trajectory_kernel<<<grid_spiral, block>>>(d_spiral_params, d_spiral_out);
        sine_dive_trajectory_kernel<<<grid_sine, block>>>(d_sine_params, d_sine_out);
        random_jink_trajectory_kernel<<<grid_jink, block>>>(d_jink_params, d_jink_out, d_seed_state);
    }
    CUDA_CHECK(cudaDeviceSynchronize());
    
    stats.latencies_ms.reserve(BENCHMARK_ITERATIONS);
    for (int i = 0; i < BENCHMARK_ITERATIONS; ++i) {
        CUDA_CHECK(cudaEventRecord(start));
        
        geometric_dive_trajectory_kernel<<<grid_dive, block>>>(d_dive_params, d_dive_out);
        spiral_dive_trajectory_kernel<<<grid_spiral, block>>>(d_spiral_params, d_spiral_out);
        sine_dive_trajectory_kernel<<<grid_sine, block>>>(d_sine_params, d_sine_out);
        random_jink_trajectory_kernel<<<grid_jink, block>>>(d_jink_params, d_jink_out, d_seed_state);
        
        CUDA_CHECK(cudaEventRecord(stop));
        CUDA_CHECK(cudaEventSynchronize(stop));
        
        float ms = 0.0f;
        CUDA_CHECK(cudaEventElapsedTime(&ms, start, stop));
        stats.add_latency(ms);
    }
    
    CUDA_CHECK(cudaEventDestroy(start));
    CUDA_CHECK(cudaEventDestroy(stop));
    
    cudaFree(d_dive_params); cudaFree(d_dive_out);
    cudaFree(d_spiral_params); cudaFree(d_spiral_out);
    cudaFree(d_sine_params); cudaFree(d_sine_out);
    cudaFree(d_jink_params); cudaFree(d_jink_out);
    cudaFree(d_seed_state);
}

// =============================================================================
// Main
// =============================================================================

int main(int argc, char** argv) {
    printf("================================================================================\n");
    printf("Q250-V3-Opti CUDA Kernel Performance Benchmark\n");
    printf("Warmup: %d iterations, Benchmark: %d iterations\n", WARMUP_ITERATIONS, BENCHMARK_ITERATIONS);
    printf("Test parameters: num_points=%d, num_segments=%d\n", TEST_NUM_POINTS, TEST_NUM_SEGMENTS);
    printf("================================================================================\n\n");
    
    // Check CUDA device
    int device_count = 0;
    CUDA_CHECK(cudaGetDeviceCount(&device_count));
    if (device_count == 0) {
        fprintf(stderr, "No CUDA devices found!\n");
        return 1;
    }
    
    cudaDeviceProp prop;
    CUDA_CHECK(cudaGetDeviceProperties(&prop, 0));
    printf("GPU: %s (CC %d.%d, %d SMs, %.1f GB)\n\n", 
           prop.name, prop.major, prop.minor, prop.multiProcessorCount,
           prop.totalGlobalMem / 1024.0 / 1024.0 / 1024.0);
    
    // Run benchmarks
    KernelStats geometric{"geometric_dive", {}};
    KernelStats spiral{"spiral_dive", {}};
    KernelStats sine{"sine_dive", {}};
    KernelStats jink{"jink_trajectory", {}};
    KernelStats lut{"lut_interpolate", {}};
    KernelStats e2e{"end_to_end", {}};
    
    printf("Running benchmarks...\n\n");
    
    printf("[1/6] Geometric Dive... ");
    fflush(stdout);
    benchmark_geometric_dive(geometric);
    geometric.sort_latencies();
    geometric.print();
    
    printf("[2/6] Spiral Dive... ");
    fflush(stdout);
    benchmark_spiral_dive(spiral);
    spiral.sort_latencies();
    spiral.print();
    
    printf("[3/6] Sine Dive... ");
    fflush(stdout);
    benchmark_sine_dive(sine);
    sine.sort_latencies();
    sine.print();
    
    printf("[4/6] Jink Trajectory... ");
    fflush(stdout);
    benchmark_jink_trajectory(jink);
    jink.sort_latencies();
    jink.print();
    
    printf("[5/6] LUT Interpolate... ");
    fflush(stdout);
    benchmark_lut_interpolate(lut);
    lut.sort_latencies();
    lut.print();
    
    printf("[6/6] End-to-End (all kernels)... ");
    fflush(stdout);
    benchmark_end_to_end(e2e);
    e2e.sort_latencies();
    e2e.print();
    
    printf("\n================================================================================\n");
    printf("SUMMARY: p99 Latency Check (<0.1 ms per kernel, <2 ms end-to-end)\n");
    printf("================================================================================\n");
    
    bool all_pass = true;
    KernelStats* kernels[] = {&geometric, &spiral, &sine, &jink, &lut, &e2e};
    float p99_thresholds[] = {0.1f, 0.1f, 0.1f, 0.1f, 0.1f, 2.0f};
    
    for (int i = 0; i < 6; ++i) {
        float p99 = kernels[i]->percentile(0.99f);
        bool pass = p99 < p99_thresholds[i];
        all_pass = all_pass && pass;
        printf("%-30s: p99=%.4f ms  [%s]\n", 
               kernels[i]->name, p99, pass ? "PASS" : "FAIL");
    }
    
    printf("\nOverall: %s\n", all_pass ? "ALL TESTS PASSED" : "SOME TESTS FAILED");
    
    // Write CSV
    const char* csv_path = "benchmark_results.csv";
    FILE* f = fopen(csv_path, "w");
    if (f) {
        fprintf(f, "kernel,p50_ms,p99_ms,mean_ms,stddev_ms,min_ms,max_ms,samples\n");
        geometric.write_csv_row(f);
        spiral.write_csv_row(f);
        sine.write_csv_row(f);
        jink.write_csv_row(f);
        lut.write_csv_row(f);
        e2e.write_csv_row(f);
        fclose(f);
        printf("\nCSV written to: %s\n", csv_path);
    } else {
        fprintf(stderr, "Failed to write CSV!\n");
    }
    
    return all_pass ? 0 : 1;
}
