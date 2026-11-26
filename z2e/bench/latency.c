// Memory latency: a dependent pointer chase through a random cyclic permutation.
// Build: gcc -O3 -march=native latency.c -o latency
// Run:   ./latency [MiB, default 1024]
// The buffer uses transparent huge pages where available, so that the result is mostly
// the DRAM latency instead of TLB misses (comparable to AIDA64's memory latency).
#define _GNU_SOURCE
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <sys/mman.h>
#include <time.h>

static double now(void) {
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return ts.tv_sec + ts.tv_nsec * 1e-9;
}

int main(int argc, char **argv) {
    size_t mib = argc > 1 ? strtoul(argv[1], NULL, 10) : 1024;
    size_t bytes = mib << 20, line = 64, n = bytes / line;
    char *buf = aligned_alloc(1 << 21, bytes);
    if (!buf) { fprintf(stderr, "allocation failed\n"); return 1; }
    madvise(buf, bytes, MADV_HUGEPAGE);

    // Random cyclic order of the cache lines (Sattolo's algorithm).
    size_t *order = malloc(n * sizeof(size_t));
    for (size_t i = 0; i < n; i++) order[i] = i;
    uint64_t x = 88172645463325252ULL;
    for (size_t i = n - 1; i > 0; i--) {
        x ^= x << 13; x ^= x >> 7; x ^= x << 17;
        size_t j = x % i, t = order[i]; order[i] = order[j]; order[j] = t;
    }
    for (size_t i = 0; i < n; i++)
        *(void **)(buf + order[i] * line) = buf + order[(i + 1) % n] * line;
    free(order);

    void **p = (void **)buf;
    for (size_t i = 0; i < n; i++) p = *p;  // warm-up: page faults and TLB

    const size_t steps = 50 * 1000 * 1000;
    double best = 1e30;
    for (int r = 0; r < 3; r++) {
        double t = now();
        for (size_t i = 0; i < steps; i++) p = *p;
        t = now() - t;
        if (t < best) best = t;
    }
    printf("latency %.1f ns (%zu MiB, %p)\n", best / steps * 1e9, mib, (void *)p);
    return 0;
}
