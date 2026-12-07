# CMake toolchain file for cross-compiling to Jetson Orin (ARM64, sm_87)
# From macOS host to Jetson Orin target
# Usage: cmake -DCMAKE_TOOLCHAIN_FILE=cmake/toolchain_jetson_orin.cmake ...

set(CMAKE_SYSTEM_NAME Linux)

# Cross-compiler prefix for Jetson Orin (aarch64-linux-gnu)
set(CMAKE_C_COMPILER aarch64-linux-gnu-gcc)
set(CMAKE_CXX_COMPILER aarch64-linux-gnu-g++)
set(CMAKE_ASM_COMPILER aarch64-linux-gnu-gcc)

# Jetson Orin specific CUDA architecture (sm_87)
set(CMAKE_CUDA_ARCHITECTURES "87;8.7")

# Search paths for cross-compiler (common locations)
set(CMAKE_FIND_ROOT_PATH /usr/aarch64-linux-gnu /usr/local/aarch64-linux-gnu /opt/aarch64-linux-gnu)

# CMake should not run any tools designed for the host
set(CMAKE_SYSTEM_PROCESSOR aarch64)

# CUDA NVCC flags for sm_87
set(CMAKE_CUDA_COMPILER_LOCKING TRUE)
set(CMAKE_CUDA_ARK 87)

# CUDA compilation flags
set(CMAKE_CUDA_FLAGS "-O3 -use_fast_math -Xptxas -O3 -maxrregcount=64")
set(CMAKE_CUDA_PROPAGATE_COMPILE_FLAGS TRUE)

# Make CMake prefer cross-compiler over host compiler
set(CMAKE_C_COMPILER_WORKS TRUE)
set(CMAKE_CXX_COMPILER_WORKS TRUE)

# Disable linking against host libraries
set(CMAKE_SKIP_RPATH FALSE)
set(CMAKE_INSTALL_RPATH_USE_LINK_PATH TRUE)

# Search for libraries in the target root
set(CMAKE_FIND_ROOT_PATH_MODE_PROGRAM NEVER)
set(CMAKE_FIND_ROOT_PATH_MODE_LIBRARY ONLY)
set(CMAKE_FIND_ROOT_PATH_MODE_INCLUDE ONLY)
set(CMAKE_FIND_ROOT_PATH_MODE_MESA FALSE)

# C++ standard
set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_C_STANDARD 17)
set(CMAKE_C_STANDARD_REQUIRED ON)

# CUDA standard
set(CMAKE_CUDA_STANDARD 17)
set(CMAKE_CUDA_STANDARD_REQUIRED ON)

# Library path for Jetson Orin
set(CMAKE_LIBRARY_PATH /usr/aarch64-linux-gnu/lib /usr/aarch64-linux-gnu/lib64)
set(CMAKE_INCLUDE_PATH /usr/aarch64-linux-gnu/include)
set(CMAKE_PREFIX_PATH /usr/aarch64-linux-gnu/lib/cmake)

# Mark as toolchain file
mark_as_advanced(
    CMAKE_C_COMPILER
    CMAKE_CXX_COMPILER
    CMAKE_SYSTEM_NAME
    CMAKE_SYSTEM_PROCESSOR
    CMAKE_CUDA_ARCHITECTURES
    CMAKE_CUDA_FLAGS
)