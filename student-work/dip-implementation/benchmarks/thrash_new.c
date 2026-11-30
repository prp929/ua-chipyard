
#include <stdint.h>
#include <stdio.h>

#define CACHE_LINE_BYTES 64
#define CACHE_SIZE_BYTES (256 * 1024)
#define THRASH_SIZE_BYTES (320 * 1024)
#define STREAM_SIZE_BYTES (512 * 1024)
#define L2_CTRL_BASE      0x2010000UL
#define L2_HITS_ADDR      (L2_CTRL_BASE + 0x40UL)
#define L2_MISSES_ADDR    (L2_CTRL_BASE + 0x48UL)

#ifndef THRASH_NEW_NUM_ITERATIONS
#define THRASH_NEW_NUM_ITERATIONS 20
#endif
#define NUM_ITERATIONS THRASH_NEW_NUM_ITERATIONS
#define WORDS_PER_LINE (CACHE_LINE_BYTES / sizeof(uint64_t))

#define THRASH_LINES (THRASH_SIZE_BYTES / CACHE_LINE_BYTES)
#define FIT_LINES    (CACHE_SIZE_BYTES / CACHE_LINE_BYTES)
#define STREAM_WORDS (STREAM_SIZE_BYTES / sizeof(uint64_t))

static volatile uint64_t buffer[STREAM_WORDS]
    __attribute__((aligned(64)));

static volatile uint64_t result_sink = 0;

/* Read RISC-V cycle counter */
static inline uint64_t read_cycles(void)
{
    uint64_t value;
    asm volatile("rdcycle %0" : "=r"(value));
    return value;
}

/* Read retired instruction counter */
static inline uint64_t read_instret(void)
{
    uint64_t value;
    asm volatile("rdinstret %0" : "=r"(value));
    return value;
}

/* Benchmark measurement structure */
typedef struct {
    uint64_t cycles;
    uint64_t instructions;
    uint64_t checksum;
    uint64_t l2_hits;
    uint64_t l2_misses;
} benchmark_result_t;

static inline uint64_t read_l2_counter(uintptr_t addr)
{
    return *(volatile uint64_t *)addr;
}

/* Initialize memory outside the measured region */
static void initialize_buffer(void)
{
    for (uint32_t i = 0; i < STREAM_WORDS; i += WORDS_PER_LINE) {
        buffer[i] = (uint64_t)i + 0x12345678ULL;
    }
}

/* Five lines per set: intended cache-thrashing workload */
static uint64_t run_thrash(void)
{
    uint64_t sum = 0;

    for (int iter = 0; iter < NUM_ITERATIONS; iter++) {
        for (uint32_t i = 0; i < THRASH_LINES; i++) {
            sum += buffer[i * WORDS_PER_LINE];
        }
    }

    return sum;
}

/* Four lines per set: cache-capacity control workload */
static uint64_t run_fit(void)
{
    uint64_t sum = 0;

    for (int iter = 0; iter < NUM_ITERATIONS; iter++) {
        for (uint32_t i = 0; i < FIT_LINES; i++) {
            sum += buffer[i * WORDS_PER_LINE];
        }
    }

    return sum;
}

/* Sequential streaming workload */
static uint64_t run_stream(void)
{
    uint64_t sum = 0;

    for (int iter = 0; iter < NUM_ITERATIONS; iter++) {
        for (uint32_t i = 0; i < STREAM_WORDS; i++) {
            sum += buffer[i];
        }
    }

    return sum;
}

/* Execute and measure one workload */
static benchmark_result_t measure(uint64_t (*workload)(void))
{
    benchmark_result_t result;

    /* Warm-up pass */
    result.checksum = workload();

    uint64_t start_cycles;
    uint64_t end_cycles;
    uint64_t start_inst;
    uint64_t end_inst;
    uint64_t start_l2_hits;
    uint64_t end_l2_hits;
    uint64_t start_l2_misses;
    uint64_t end_l2_misses;


    start_cycles = read_cycles();
    start_inst = read_instret();
    start_l2_hits = read_l2_counter(L2_HITS_ADDR);
    start_l2_misses = read_l2_counter(L2_MISSES_ADDR);

    result.checksum = workload();

    end_cycles = read_cycles();
    end_inst = read_instret();
    end_l2_hits = read_l2_counter(L2_HITS_ADDR);
    end_l2_misses = read_l2_counter(L2_MISSES_ADDR);


    result.cycles = end_cycles - start_cycles;
    result.instructions = end_inst - start_inst;
    result.l2_hits = end_l2_hits - start_l2_hits;
    result.l2_misses = end_l2_misses - start_l2_misses;

    return result;
}

static void print_uint64(uint64_t val)
{
    char buf[32];
    int i = 0;
    if (val == 0) {
        printf("0");
        return;
    }
    while (val > 0) {
        buf[i++] = '0' + (val % 10);
        val /= 10;
    }
    while (i > 0) {
        putchar(buf[--i]);
    }
}

static void print_result(
    const char *name,
    benchmark_result_t result,
    uint64_t accesses)
{
    printf("\n====================================\n");
    printf("Benchmark: %s\n", name);
    printf("====================================\n");

    printf("Cycles:              ");
    print_uint64(result.cycles);
    printf("\n");

    printf("Instructions:        ");
    print_uint64(result.instructions);
    printf("\n");

    printf("Memory accesses:     ");
    print_uint64(accesses);
    printf("\n");

    printf("IPC (x1000):         ");
    print_uint64(result.cycles ? (result.instructions * 1000 / result.cycles) : 0);
    printf("\n");

    printf("Cycles/access:       ");
    print_uint64(accesses ? (result.cycles / accesses) : 0);
    printf("\n");

    printf("Checksum:            ");
    print_uint64(result.checksum);
    printf("\n");

    printf("L2 hits:             ");
    print_uint64(result.l2_hits);
    printf("\n");

    printf("L2 misses:           ");
    print_uint64(result.l2_misses);
    printf("\n");
}

int main(void)
{
    printf("\nL2 CACHE INSERTION POLICY BENCHMARK\n");

    printf("L2 capacity:         %u KB\n",
        CACHE_SIZE_BYTES / 1024);

    printf("Cache line size:     %u bytes\n",
        CACHE_LINE_BYTES);

    printf("Iterations:          %u\n",
        NUM_ITERATIONS);

    initialize_buffer();

    printf("\nRunning 5-way thrashing workload...\n");

    benchmark_result_t thrash =
        measure(run_thrash);

    result_sink ^= thrash.checksum;

    print_result(
        "THRASH_5WAY",
        thrash,
        (uint64_t)THRASH_LINES * NUM_ITERATIONS);

    printf("\nRunning 4-way fitting workload...\n");

    benchmark_result_t fit =
        measure(run_fit);

    result_sink ^= fit.checksum;

    print_result(
        "FIT_4WAY",
        fit,
        (uint64_t)FIT_LINES * NUM_ITERATIONS);

    printf("\nRunning sequential streaming workload...\n");

    benchmark_result_t stream =
        measure(run_stream);

    result_sink ^= stream.checksum;

    print_result(
        "STREAM_512KB",
        stream,
        (uint64_t)STREAM_WORDS * NUM_ITERATIONS);

    printf("\n====================================\n");
    printf("FINAL CHECKSUM: ");
    print_uint64(result_sink);
    printf("\n");
    printf("BENCHMARK COMPLETE\n");
    printf("====================================\n");

    return 0;
}
