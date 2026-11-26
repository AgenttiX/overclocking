// Radeon VII (gfx906) benchmark and stability test: HBM2 bandwidth, FP32/FP64/FP16 FMA throughput and a VRAM
// pattern test. Built and run by rvii.py inside a ROCm container (hipcc --offload-arch=gfx906).
//
// Usage: rvii_bench <test> [seconds]
//   read, copy        HBM2 bandwidth (GB/s), 1 GiB buffers
//   fp32, fp64, fp16  FMA throughput (GFLOPS) of the chaotic map x -> c - x*x; the result is deterministic, so its
//                     checksum must be the same in every repetition, run and clock (a different one = an error)
//   vram              fills most of the free VRAM with a pattern and checks it (errors = HBM2 errors)
//   stress [s] [what] loops fp32, fp16, fp64 and vram for s seconds (default 600) and counts all errors;
//                     what = all (default), core (only the FMA tests) or vram (only the VRAM test, 5 patterns per
//                     allocation: the HBM2 is otherwise at full clock only ~10 % of the time)
// Prints one JSON object per line on stdout; the exit code is 1 if any error was found.

#include <hip/hip_fp16.h>
#include <hip/hip_runtime.h>

#include <algorithm>
#include <chrono>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <string>
#include <vector>

#define CHECK(x)                                                                              \
    do {                                                                                      \
        hipError_t e_ = (x);                                                                  \
        if (e_ != hipSuccess) {                                                               \
            fprintf(stderr, "%s:%d: %s\n", __FILE__, __LINE__, hipGetErrorString(e_));        \
            printf("{\"test\": \"error\", \"message\": \"%s\"}\n", hipGetErrorString(e_));    \
            exit(2);                                                                          \
        }                                                                                     \
    } while (0)

constexpr int THREADS = 256;
constexpr int CHAINS = 8;   // independent FMA chains per thread
constexpr int UNROLL = 16;  // iterations per loop step

static int g_blocks_fma = 0;  // set from the number of CUs

// ---------------------------------------------------------------- bandwidth

__global__ void read_kernel(const float4* __restrict__ a, size_t n, float* __restrict__ out) {
    float s0 = 0, s1 = 0;
    size_t stride = (size_t)gridDim.x * blockDim.x;
    for (size_t i = (size_t)blockIdx.x * blockDim.x + threadIdx.x; i < n; i += stride) {
        float4 v = a[i];
        s0 += v.x + v.y;
        s1 += v.z + v.w;
    }
    out[blockIdx.x * blockDim.x + threadIdx.x] = s0 + s1;
}

__global__ void copy_kernel(const float4* __restrict__ a, float4* __restrict__ b, size_t n) {
    size_t stride = (size_t)gridDim.x * blockDim.x;
    for (size_t i = (size_t)blockIdx.x * blockDim.x + threadIdx.x; i < n; i += stride) b[i] = a[i];
}

__global__ void init_kernel(float4* a, size_t n) {
    size_t stride = (size_t)gridDim.x * blockDim.x;
    for (size_t i = (size_t)blockIdx.x * blockDim.x + threadIdx.x; i < n; i += stride)
        a[i] = make_float4(1.0f, 2.0f, 3.0f, 4.0f);
}

// ---------------------------------------------------------------- FMA

template <typename T>
__global__ void fma_kernel(T* out, int steps, T c) {
    int t = blockIdx.x * blockDim.x + threadIdx.x;
    T x[CHAINS];
#pragma unroll
    for (int k = 0; k < CHAINS; k++) x[k] = T(0.5) + T((t * CHAINS + k) % 1000) * T(1e-4);
    for (int i = 0; i < steps; i++) {
#pragma unroll
        for (int u = 0; u < UNROLL; u++) {
#pragma unroll
            for (int k = 0; k < CHAINS; k++) x[k] = fma(-x[k], x[k], c);
        }
    }
    T s = 0;
#pragma unroll
    for (int k = 0; k < CHAINS; k++) s += x[k];
    out[t] = s;
}

// Packed FP16 (v_pk_fma_f16): 2 FMAs per instruction.
__global__ void fma_half2_kernel(float* out, int steps, float c) {
    int t = blockIdx.x * blockDim.x + threadIdx.x;
    __half2 x[CHAINS];
    __half2 cc = __floats2half2_rn(c, c);
#pragma unroll
    for (int k = 0; k < CHAINS; k++) {
        float v = 0.5f + (float)((t * CHAINS + k) % 1000) * 1e-4f;
        x[k] = __floats2half2_rn(v, v + 0.01f);
    }
    for (int i = 0; i < steps; i++) {
#pragma unroll
        for (int u = 0; u < UNROLL; u++) {
#pragma unroll
            for (int k = 0; k < CHAINS; k++) x[k] = __hfma2(__hneg2(x[k]), x[k], cc);
        }
    }
    float s = 0;
#pragma unroll
    for (int k = 0; k < CHAINS; k++) s += __low2float(x[k]) + __high2float(x[k]);
    out[t] = s;
}

struct FmaResult {
    double seconds;
    double checksum;
};

// Runs one FMA kernel and returns its time and the checksum of its outputs (summed in a fixed order on the host).
static FmaResult run_fma(const std::string& kind, int steps) {
    int n = g_blocks_fma * THREADS;
    void* d = nullptr;
    CHECK(hipMalloc(&d, (size_t)n * 8));
    hipEvent_t e0, e1;
    CHECK(hipEventCreate(&e0));
    CHECK(hipEventCreate(&e1));
    CHECK(hipEventRecord(e0));
    if (kind == "fp32")
        fma_kernel<float><<<g_blocks_fma, THREADS>>>((float*)d, steps, 1.9f);
    else if (kind == "fp64")
        fma_kernel<double><<<g_blocks_fma, THREADS>>>((double*)d, steps, 1.9);
    else
        fma_half2_kernel<<<g_blocks_fma, THREADS>>>((float*)d, steps, 1.9f);
    CHECK(hipGetLastError());
    CHECK(hipEventRecord(e1));
    CHECK(hipEventSynchronize(e1));
    float ms = 0;
    CHECK(hipEventElapsedTime(&ms, e0, e1));
    double sum = 0;
    if (kind == "fp64") {
        std::vector<double> h(n);
        CHECK(hipMemcpy(h.data(), d, (size_t)n * 8, hipMemcpyDeviceToHost));
        for (double v : h) sum += v;
    } else {
        std::vector<float> h(n);
        CHECK(hipMemcpy(h.data(), d, (size_t)n * 4, hipMemcpyDeviceToHost));
        for (float v : h) sum += v;
    }
    CHECK(hipFree(d));
    CHECK(hipEventDestroy(e0));
    CHECK(hipEventDestroy(e1));
    return {ms / 1e3, sum};
}

static double fma_flops(const std::string& kind, int steps) {
    double per_op = kind == "fp16" ? 4.0 : 2.0;  // a packed FMA is 2 FMAs
    return (double)g_blocks_fma * THREADS * CHAINS * UNROLL * steps * per_op;
}

// Fixed steps (~0.5 s per kernel at the stock clocks), so that the checksums are the same in every run and at every
// clock: a checksum that differs from that of a stock run is an error.
static int fixed_steps(const std::string& kind) {
    if (kind == "fp64") return 24000;
    return 90000;
}

struct FmaStats {
    double gflops_median, gflops_max;
    int mismatches;
    double checksum;
};

static FmaStats bench_fma(const std::string& kind, int steps, int reps, double reference, bool have_reference) {
    std::vector<double> gflops;
    int mismatches = 0;
    double first = 0;
    for (int i = 0; i < reps; i++) {
        FmaResult r = run_fma(kind, steps);
        gflops.push_back(fma_flops(kind, steps) / r.seconds / 1e9);
        if (i == 0 && !have_reference) first = r.checksum;
        double ref = have_reference ? reference : first;
        if (memcmp(&r.checksum, &ref, sizeof(double)) != 0) mismatches++;
        if (i == 0) first = r.checksum;
    }
    std::sort(gflops.begin(), gflops.end());
    return {gflops[gflops.size() / 2], gflops.back(), mismatches, first};
}

// ---------------------------------------------------------------- VRAM pattern test

__device__ __forceinline__ uint32_t pattern(uint64_t i, uint32_t seed) {
    uint64_t z = (i + 1) * 0x9E3779B97F4A7C15ull + seed;
    z ^= z >> 31;
    z *= 0xBF58476D1CE4E5B9ull;
    z ^= z >> 29;
    return (uint32_t)z ^ (uint32_t)(z >> 32);
}

__global__ void vram_fill(uint32_t* a, size_t n, uint32_t seed) {
    size_t stride = (size_t)gridDim.x * blockDim.x;
    for (size_t i = (size_t)blockIdx.x * blockDim.x + threadIdx.x; i < n; i += stride) a[i] = pattern(i, seed);
}

__global__ void vram_check(const uint32_t* a, size_t n, uint32_t seed, unsigned long long* errors) {
    size_t stride = (size_t)gridDim.x * blockDim.x;
    unsigned long long count = 0;
    for (size_t i = (size_t)blockIdx.x * blockDim.x + threadIdx.x; i < n; i += stride)
        count += __popc(a[i] ^ pattern(i, seed));  // wrong bits
    if (count) atomicAdd(errors, count);
}

struct VramResult {
    double gib;
    unsigned long long bit_errors;
    double fill_gbs, check_gbs;
};

static VramResult vram_pass(uint32_t* buf, size_t n, uint32_t seed, unsigned long long* d_err, int blocks) {
    CHECK(hipMemset(d_err, 0, sizeof(unsigned long long)));
    hipEvent_t e0, e1, e2;
    CHECK(hipEventCreate(&e0));
    CHECK(hipEventCreate(&e1));
    CHECK(hipEventCreate(&e2));
    CHECK(hipEventRecord(e0));
    vram_fill<<<blocks, THREADS>>>(buf, n, seed);
    CHECK(hipEventRecord(e1));
    vram_check<<<blocks, THREADS>>>(buf, n, seed, d_err);
    CHECK(hipEventRecord(e2));
    CHECK(hipEventSynchronize(e2));
    float ms_fill = 0, ms_check = 0;
    CHECK(hipEventElapsedTime(&ms_fill, e0, e1));
    CHECK(hipEventElapsedTime(&ms_check, e1, e2));
    unsigned long long errors = 0;
    CHECK(hipMemcpy(&errors, d_err, sizeof(errors), hipMemcpyDeviceToHost));
    CHECK(hipEventDestroy(e0));
    CHECK(hipEventDestroy(e1));
    CHECK(hipEventDestroy(e2));
    double bytes = (double)n * 4;
    return {bytes / (1ull << 30), errors, bytes / (ms_fill / 1e3) / 1e9, bytes / (ms_check / 1e3) / 1e9};
}

// Allocates all but ~768 MiB of the free VRAM (the rest for the other tests and the driver).
static uint32_t* vram_alloc(size_t* n) {
    size_t free_b = 0, total_b = 0;
    CHECK(hipMemGetInfo(&free_b, &total_b));
    size_t bytes = free_b > (768ull << 20) ? free_b - (768ull << 20) : free_b / 2;
    bytes &= ~((64ull << 20) - 1);
    void* p = nullptr;
    while (hipMalloc(&p, bytes) != hipSuccess && bytes > (1ull << 30)) bytes -= 256ull << 20;
    (void)hipGetLastError();
    *n = bytes / 4;
    return (uint32_t*)p;
}

// ---------------------------------------------------------------- main

static double now() {
    return std::chrono::duration<double>(std::chrono::steady_clock::now().time_since_epoch()).count();
}

static void bandwidth(const std::string& test) {
    size_t n = (1ull << 30) / sizeof(float4);  // 1 GiB
    float4 *a = nullptr, *b = nullptr;
    float* out = nullptr;
    int blocks = g_blocks_fma;
    CHECK(hipMalloc(&a, n * sizeof(float4)));
    CHECK(hipMalloc(&b, n * sizeof(float4)));
    CHECK(hipMalloc(&out, (size_t)blocks * THREADS * sizeof(float)));
    init_kernel<<<blocks, THREADS>>>(a, n);
    CHECK(hipDeviceSynchronize());
    hipEvent_t e0, e1;
    CHECK(hipEventCreate(&e0));
    CHECK(hipEventCreate(&e1));
    std::vector<double> gbs;
    for (int i = 0; i < 23; i++) {
        CHECK(hipEventRecord(e0));
        if (test == "read")
            read_kernel<<<blocks, THREADS>>>(a, n, out);
        else
            copy_kernel<<<blocks, THREADS>>>(a, b, n);
        CHECK(hipEventRecord(e1));
        CHECK(hipEventSynchronize(e1));
        float ms = 0;
        CHECK(hipEventElapsedTime(&ms, e0, e1));
        double bytes = (double)n * sizeof(float4) * (test == "read" ? 1 : 2);
        if (i >= 3) gbs.push_back(bytes / (ms / 1e3) / 1e9);  // the first 3 are warm-up
    }
    std::sort(gbs.begin(), gbs.end());
    printf("{\"test\": \"%s\", \"gbs_median\": %.1f, \"gbs_max\": %.1f}\n", test.c_str(), gbs[gbs.size() / 2],
           gbs.back());
    CHECK(hipFree(a));
    CHECK(hipFree(b));
    CHECK(hipFree(out));
}

int main(int argc, char** argv) {
    if (argc < 2) {
        fprintf(stderr, "usage: %s read|copy|fp32|fp64|fp16|vram|stress [seconds]\n", argv[0]);
        return 2;
    }
    std::string test = argv[1];
    hipDeviceProp_t prop;
    CHECK(hipGetDeviceProperties(&prop, 0));
    g_blocks_fma = prop.multiProcessorCount * 16;
    fprintf(stderr, "%s (%s), %d CUs\n", prop.name, prop.gcnArchName, prop.multiProcessorCount);

    if (test == "read" || test == "copy") {
        bandwidth(test);
        return 0;
    }
    if (test == "fp32" || test == "fp64" || test == "fp16") {
        run_fma(test, 256);  // warm-up (clocks, code loading)
        int steps = fixed_steps(test);
        FmaStats s = bench_fma(test, steps, 7, 0, false);
        printf("{\"test\": \"%s\", \"gflops_median\": %.1f, \"gflops_max\": %.1f, \"steps\": %d, "
               "\"checksum\": %.17g, \"mismatches\": %d}\n",
               test.c_str(), s.gflops_median, s.gflops_max, steps, s.checksum, s.mismatches);
        return s.mismatches ? 1 : 0;
    }
    if (test == "vram") {
        size_t n = 0;
        uint32_t* buf = vram_alloc(&n);
        unsigned long long* d_err = nullptr;
        CHECK(hipMalloc(&d_err, sizeof(unsigned long long)));
        unsigned long long errors = 0;
        VramResult r{};
        for (uint32_t seed = 1; seed <= 3; seed++) {
            r = vram_pass(buf, n, seed * 0x01000193u, d_err, prop.multiProcessorCount * 32);
            errors += r.bit_errors;
        }
        printf("{\"test\": \"vram\", \"gib\": %.2f, \"passes\": 3, \"bit_errors\": %llu, \"fill_gbs\": %.1f, "
               "\"check_gbs\": %.1f}\n",
               r.gib, errors, r.fill_gbs, r.check_gbs);
        CHECK(hipFree(buf));
        CHECK(hipFree(d_err));
        return errors ? 1 : 0;
    }
    if (test == "stress") {
        double seconds = argc > 2 ? atof(argv[2]) : 600;
        std::string what = argc > 3 ? argv[3] : "all";
        bool do_core = what != "vram", do_vram = what != "core";
        const char* kinds[] = {"fp32", "fp16", "fp64"};
        int steps[3];
        double reference[3];
        for (int k = 0; k < 3; k++) {
            steps[k] = fixed_steps(kinds[k]);
            reference[k] = run_fma(kinds[k], steps[k]).checksum;
        }
        size_t n = 0;
        uint32_t* buf = nullptr;
        unsigned long long* d_err = nullptr;
        CHECK(hipMalloc(&d_err, sizeof(unsigned long long)));
        double t0 = now();
        long long loops = 0, fma_runs = 0, fma_mismatches = 0;
        unsigned long long bit_errors = 0;
        while (now() - t0 < seconds) {
            for (int k = 0; k < 3 && do_core; k++) {
                FmaStats s = bench_fma(kinds[k], steps[k], 3, reference[k], true);
                fma_runs += 3;
                fma_mismatches += s.mismatches;
            }
            // The VRAM buffer is allocated for each pass, as the FMA tests need a little memory too.
            VramResult r{};
            if (do_vram) {
                buf = vram_alloc(&n);
                for (int pass = 0; pass < (do_core ? 1 : 5); pass++) {
                    r = vram_pass(buf, n, (uint32_t)(loops * 5 + pass + 1) * 0x01000193u, d_err,
                                  prop.multiProcessorCount * 32);
                    bit_errors += r.bit_errors;
                }
                CHECK(hipFree(buf));
            }
            loops++;
            fprintf(stderr, "loop %lld, %.0f s: FMA mismatches %lld of %lld, VRAM bit errors %llu (%.1f GiB)\n",
                    loops, now() - t0, fma_mismatches, fma_runs, bit_errors, r.gib);
        }
        printf("{\"test\": \"stress\", \"what\": \"%s\", \"seconds\": %.0f, \"loops\": %lld, \"fma_runs\": %lld, "
               "\"fma_mismatches\": %lld, \"vram_bit_errors\": %llu}\n",
               what.c_str(), now() - t0, loops, fma_runs, fma_mismatches, bit_errors);
        CHECK(hipFree(d_err));
        return fma_mismatches || bit_errors ? 1 : 0;
    }
    fprintf(stderr, "unknown test %s\n", test.c_str());
    return 2;
}
