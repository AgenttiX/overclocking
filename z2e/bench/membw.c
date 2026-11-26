// STREAM-style memory bandwidth benchmark (read, copy, triad) with OpenMP.
// Build: gcc -O3 -march=native -fopenmp membw.c -o membw (bench.py does this)
// Run:   OMP_PROC_BIND=spread OMP_PLACES=cores ./membw [GiB per array, default 2]
#include <omp.h>
#include <stdio.h>
#include <stdlib.h>

static double now(void) { return omp_get_wtime(); }

int main(int argc, char **argv) {
    double gib = argc > 1 ? atof(argv[1]) : 2.0;
    size_t n = (size_t)(gib * (1ULL << 30) / sizeof(double));
    double *a = aligned_alloc(64, n * sizeof(double));
    double *b = aligned_alloc(64, n * sizeof(double));
    double *c = aligned_alloc(64, n * sizeof(double));
    if (!a || !b || !c) { fprintf(stderr, "allocation failed\n"); return 1; }

    // First touch in parallel so that the pages are spread like the work.
    #pragma omp parallel for schedule(static)
    for (size_t i = 0; i < n; i++) { a[i] = 1.0; b[i] = 2.0; c[i] = 0.0; }

    const int reps = 10;
    double best_read = 1e30, best_copy = 1e30, best_triad = 1e30, sink = 0.0;
    for (int r = 0; r < reps; r++) {
        double t = now(), s = 0.0;
        #pragma omp parallel for simd schedule(static) reduction(+ : s)
        for (size_t i = 0; i < n; i++) s += a[i];
        t = now() - t; sink += s; if (t < best_read) best_read = t;

        t = now();
        #pragma omp parallel for schedule(static)
        for (size_t i = 0; i < n; i++) c[i] = a[i];
        t = now() - t; if (t < best_copy) best_copy = t;

        t = now();
        #pragma omp parallel for schedule(static)
        for (size_t i = 0; i < n; i++) a[i] = b[i] + 3.0 * c[i];
        t = now() - t; if (t < best_triad) best_triad = t;
    }
    double bytes = (double)n * sizeof(double);
    printf("threads %d, %.1f GiB per array, best of %d\n", omp_get_max_threads(), gib, reps);
    printf("read   %8.1f GB/s\n", 1 * bytes / best_read / 1e9);
    printf("copy   %8.1f GB/s (counted as 2 transfers, excluding write-allocate)\n", 2 * bytes / best_copy / 1e9);
    printf("triad  %8.1f GB/s (counted as 3 transfers, excluding write-allocate)\n", 3 * bytes / best_triad / 1e9);
    if (sink == 42.0) printf(" ");
    free(a); free(b); free(c);
    return 0;
}
