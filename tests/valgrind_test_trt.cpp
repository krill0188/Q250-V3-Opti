#include <iostream>
#include <fstream>
#include <vector>
#include <cuda_runtime.h>
#include <NvInfer.h>

using namespace nvinfer1;

class Logger : public ILogger {
    void log(Severity severity, const char* msg) noexcept override {
        if (severity <= Severity::kWARNING) {
            std::cout << "[TensorRT] " << msg << std::endl;
        }
    }
};

int main(int argc, char* argv[]) {
    std::string engine_path = (argc > 1) ? argv[1] : "tensorrt_models/audio_classifier.engine";

    // Load engine
    std::ifstream engine_file(engine_path, std::ios::binary);
    if (!engine_file) {
        std::cerr << "Failed to open engine file: " << engine_path << std::endl;
        return 1;
    }
    engine_file.seekg(0, std::ios::end);
    size_t engine_size = engine_file.tellg();
    engine_file.seekg(0, std::ios::beg);
    std::vector<char> engine_data(engine_size);
    engine_file.read(engine_data.data(), engine_size);

    Logger logger;
    IRuntime* runtime = createInferRuntime(logger);
    if (!runtime) {
        std::cerr << "Failed to create runtime" << std::endl;
        return 1;
    }

    ICudaEngine* engine = runtime->deserializeCudaEngine(engine_data.data(), engine_size);
    if (!engine) {
        std::cerr << "Failed to deserialize engine" << std::endl;
        return 1;
    }

    IExecutionContext* context = engine->createExecutionContext();
    if (!context) {
        std::cerr << "Failed to create context" << std::endl;
        return 1;
    }

    // Allocate buffers
    int input_binding = engine->getBindingIndex("input");
    int output_binding = engine->getBindingIndex("output");

    Dims input_dims = engine->getBindingDimensions(input_binding);
    Dims output_dims = engine->getBindingDimensions(output_binding);

    size_t input_size = 1;
    for (int i = 0; i < input_dims.nbDims; ++i) input_size *= input_dims.d[i];
    size_t output_size = 1;
    for (int i = 0; i < output_dims.nbDims; ++i) output_size *= output_dims.d[i];

    float* h_input = new float[input_size];
    float* h_output = new float[output_size];
    float *d_input, *d_output;
    cudaMalloc(&d_input, input_size * sizeof(float));
    cudaMalloc(&d_output, output_size * sizeof(float));

    // Fill with test data
    for (size_t i = 0; i < input_size; ++i) h_input[i] = 0.0f;

    // Run inference 1000 times
    for (int iter = 0; iter < 1000; ++iter) {
        cudaMemcpy(d_input, h_input, input_size * sizeof(float), cudaMemcpyHostToDevice);

        void* bindings[] = {d_input, d_output};
        context->executeV2(bindings);
        cudaDeviceSynchronize();

        cudaMemcpy(h_output, d_output, output_size * sizeof(float), cudaMemcpyDeviceToHost);
    }

    delete[] h_input;
    delete[] h_output;
    cudaFree(d_input);
    cudaFree(d_output);
    context->destroy();
    engine->destroy();
    runtime->destroy();

    std::cout << "TensorRT inference tests completed" << std::endl;
    return 0;
}