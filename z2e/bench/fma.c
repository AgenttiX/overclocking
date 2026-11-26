// Peak FP64 throughput: AVX2 FMA on registers (no memory traffic), 1 thread per core.
// A Zen 2 core does 2 x 256-bit FMA per cycle = 16 FP64 FLOP/cycle, so GFLOPS / 16 / cores
// is the effective all-core clock. This is the worst case for power and temperature
// (like Prime95 small FFT / Linpack), so it shows the PPT/TDC/EDC limits directly.
// Build: gcc -O3 -march=native -fopenmp fma.c -o fma
// Run:   OMP_NUM_THREADS=32 OMP_PROC_BIND=spread OMP_PLACES=cores ./fma [seconds, default 20]
#include <immintrin.h>
#include <omp.h>
#include <stdio.h>
#include <stdlib.h>

#define ACC 10  // independent FMA chains: 5-cycle latency x 2 pipes

int main(int argc, char **argv) {
    double seconds = argc > 1 ? atof(argv[1]) : 20.0;
    const long iters = 10 * 1000 * 1000;  // per check of the clock
    double total_flop = 0.0, sink = 0.0;
    double t0 = omp_get_wtime();
    #pragma omp parallel reduction(+ : total_flop, sink)
    {
        __m256d acc[ACC];
        // The chaotic map x -> c - x*x (one FNMADD) keeps the operands random, so that the
        // switching activity and the power are those of real data (constant operands draw ~40 % less).
        int id = omp_get_thread_num();
        for (int k = 0; k < ACC; k++)
            acc[k] = _mm256_set_pd(0.1 + 0.013 * k + 0.0007 * id, 0.2 + 0.011 * k, 0.3 + 0.017 * k, 0.4 + 0.019 * k);
        const __m256d c = _mm256_set1_pd(1.99);
        while (omp_get_wtime() - t0 < seconds) {
            for (long i = 0; i < iters; i++) {
                #pragma GCC unroll 10
                for (int k = 0; k < ACC; k++) acc[k] = _mm256_fnmadd_pd(acc[k], acc[k], c);
            }
            total_flop += (double)iters * ACC * 4 * 2;
        }
        for (int k = 0; k < ACC; k++) sink += acc[k][0];
    }
    double t = omp_get_wtime() - t0;
    int threads = omp_get_max_threads();
    double gflops = total_flop / t / 1e9;
    printf("fma %.1f GFLOPS, %d threads, effective %.0f MHz per thread (%.1f)\n", gflops, threads,
           gflops / threads / 16 * 1000, sink);
    return 0;
}
