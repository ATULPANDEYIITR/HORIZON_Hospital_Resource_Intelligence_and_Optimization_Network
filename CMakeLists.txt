cmake_minimum_required(VERSION 3.20)

project(HORIZON_Hospital_Resource_Intelligence_and_Optimization_Network VERSION 1.0.0 LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)

add_executable(horizon_cpp_demo main.cpp)
if(MSVC)
    target_compile_options(horizon_cpp_demo PRIVATE /W4 /permissive-)
else()
    target_compile_options(horizon_cpp_demo PRIVATE -Wall -Wextra -Wpedantic)
endif()

enable_testing()
add_test(NAME horizon_cpp_demo_smoke COMMAND horizon_cpp_demo)
