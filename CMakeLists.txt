cmake_minimum_required(VERSION 3.18)
project(trajectory_kernels LANGUAGES CUDA CXX)

# CUDA 아키텍처 설정 (g5.xlarge A10G = sm_86, Jetson Orin = sm_87)
set(CMAKE_CUDA_ARCHITECTURES "86;87" CACHE STRING "CUDA architectures")

# C++ 표준
set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)

# CUDA 표준
set(CMAKE_CUDA_STANDARD 17)
set(CMAKE_CUDA_STANDARD_REQUIRED ON)

# 출력 디렉토리
set(CMAKE_LIBRARY_OUTPUT_DIRECTORY ${CMAKE_BINARY_DIR})
set(CMAKE_RUNTIME_OUTPUT_DIRECTORY ${CMAKE_BINARY_DIR})

# 공유 라이브러리 생성
add_library(trajectory_kernels SHARED
    src/cuda/trajectory_kernels.cu
)

# 포함 디렉토리
target_include_directories(trajectory_kernels PUBLIC
    ${CMAKE_CURRENT_SOURCE_DIR}/src/cuda
)

# CUDA 컴파일 옵션
target_compile_options(trajectory_kernels PRIVATE
    $<$<COMPILE_LANGUAGE:CUDA>:
        -O3
        -use_fast_math
        -Xptxas -O3
        -maxrregcount=64
        -lineinfo
    >
)

# 링크 라이브러리
target_link_libraries(trajectory_kernels PUBLIC
    ${CUDA_LIBRARIES}
    cudart
)

# 설치 설정
install(TARGETS trajectory_kernels
    LIBRARY DESTINATION lib
)

# Python 바인딩 설치를 위한 커스텀 타겟
add_custom_target(install_python_bindings
    COMMAND ${CMAKE_COMMAND} -E copy_if_different
        ${CMAKE_CURRENT_SOURCE_DIR}/src/cuda/trajectory_bindings.py
        ${CMAKE_CURRENT_BINARY_DIR}/trajectory_bindings.py
    COMMAND ${CMAKE_COMMAND} -E copy_if_different
        ${CMAKE_CURRENT_SOURCE_DIR}/src/cuda/trajectory_kernels.cuh
        ${CMAKE_CURRENT_BINARY_DIR}/trajectory_kernels.cuh
    COMMENT "Installing Python bindings"
)

# 테스트 실행 파일 (선택사항 - 테스트 소스가 있을 때만)
if(BUILD_TESTING AND EXISTS "${CMAKE_CURRENT_SOURCE_DIR}/src/cuda/test_trajectory_kernels.cu")
    enable_testing()
    add_executable(test_trajectory_kernels
        src/cuda/test_trajectory_kernels.cu
    )
    target_link_libraries(test_trajectory_kernels PRIVATE trajectory_kernels)

    # 12 개별 ctest 테스트 (각각 하나의 CUDA 커널 테스트 함수 실행, 종료 코드 0/1)
    set(TRAJECTORY_KERNEL_TESTS
        geometric_dive_basic
        geometric_dive_speed_clamping
        geometric_dive_angle_clamping
        spiral_dive_basic
        spiral_dive_velocity
        sine_dive_basic
        jink_trajectory_basic
        lut_interpolate_basic
        lut_interpolate_identity
        edge_case_single_point
        edge_case_zero_points
        large_num_points_stress
    )
    foreach(test_name ${TRAJECTORY_KERNEL_TESTS})
        add_test(NAME trajectory_kernels.${test_name}
                 COMMAND test_trajectory_kernels ${test_name})
        set_tests_properties(trajectory_kernels.${test_name} PROPERTIES
            WORKING_DIRECTORY ${CMAKE_BINARY_DIR}
        )
    endforeach()

    # 편의 집계: 12 개 테스트를 한 번에 실행
    add_test(NAME trajectory_kernels_all COMMAND test_trajectory_kernels)
    set_tests_properties(trajectory_kernels_all PROPERTIES
        WORKING_DIRECTORY ${CMAKE_BINARY_DIR}
    )
endif()

# 벤치마크 실행 파일
add_executable(benchmark_kernels
    src/cuda/benchmark_kernels.cu
)
target_link_libraries(benchmark_kernels PRIVATE trajectory_kernels)
target_compile_options(benchmark_kernels PRIVATE
    $<$<COMPILE_LANGUAGE:CUDA>:
        -O3
        -use_fast_math
        -Xptxas -O3
        -maxrregcount=64
        -lineinfo
    >
)

# 패키지 설정
set(CPACK_PACKAGE_NAME "q250-trajectory-kernels")
set(CPACK_PACKAGE_VERSION "1.0.0")
set(CPACK_PACKAGE_DESCRIPTION "Q250-V3-Opti Trajectory CUDA Kernels")
include(CPack)