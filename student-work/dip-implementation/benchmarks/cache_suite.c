
#include <stdint.h>
#include <stdio.h>

#define CACHE_LINE_BYTES 64
#define CACHE_SIZE_BYTES (256 * 1024)
#define THRASH_SIZE_BYTES (320 * 1024)
#define STREAM_SIZE_BYTES (512 * 1024)
#define L2_CTRL_BASE      0x2010000UL
#define L2_HITS_ADDR      (L2_CTRL_BASE + 0x40UL)
#define L2_MISSES_ADDR    (L2_CTRL_BASE + 0x48UL)

#ifndef NUM_ITERATIONS
#define NUM_ITERATIONS 20
#endif
#define WORDS_PER_LINE (CACHE_LINE_BYTES / sizeof(uint64_t))

#define THRASH_LINES (THRASH_SIZE_BYTES / CACHE_LINE_BYTES)
#define FIT_LINES    (CACHE_SIZE_BYTES / CACHE_LINE_BYTES)
#define STREAM_LINES (STREAM_SIZE_BYTES / CACHE_LINE_BYTES)
#define STREAM_WORDS (STREAM_SIZE_BYTES / sizeof(uint64_t))

/* Place the 512 KB array at a fixed DRAM address (0x88000000) instead of .bss
 * so fesvr does not spend 30+ minutes zero-filling .bss over TSI before main(). */
#define DATA_BASE 0x88000000UL
#define buffer ((volatile uint64_t *)DATA_BASE)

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

/* Sequential streaming workload (strided by cache line) */
static uint64_t run_stream(void)
{
    uint64_t sum = 0;

    for (int iter = 0; iter < NUM_ITERATIONS; iter++) {
        for (uint32_t i = 0; i < STREAM_LINES; i++) {
            sum += buffer[i * WORDS_PER_LINE];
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
    fflush(stdout);
    printf("Benchmark: %s\n", name);
    fflush(stdout);
    printf("====================================\n");
    fflush(stdout);

    printf("Cycles:              ");
    print_uint64(result.cycles);
    printf("\n");
    fflush(stdout);

    printf("Instructions:        ");
    print_uint64(result.instructions);
    printf("\n");
    fflush(stdout);

    printf("Memory accesses:     ");
    print_uint64(accesses);
    printf("\n");
    fflush(stdout);

    printf("IPC (x1000):         ");
    print_uint64(result.cycles ? (result.instructions * 1000 / result.cycles) : 0);
    printf("\n");
    fflush(stdout);

    printf("Cycles/access:       ");
    print_uint64(accesses ? (result.cycles / accesses) : 0);
    printf("\n");
    fflush(stdout);

    printf("Checksum:            ");
    print_uint64(result.checksum);
    printf("\n");
    fflush(stdout);

    printf("L2 hits:             ");
    print_uint64(result.l2_hits);
    printf("\n");
    fflush(stdout);

    printf("L2 misses:           ");
    print_uint64(result.l2_misses);
    printf("\n");
    fflush(stdout);
}

int main(void)
{
    printf("[INIT] Cache Suite benchmark started.\n");
    fflush(stdout);

    printf("\nL2 CACHE INSERTION POLICY BENCHMARK\n");
    fflush(stdout);

    printf("L2 capacity:         %u KB\n",
        CACHE_SIZE_BYTES / 1024);
    fflush(stdout);

    printf("Cache line size:     %u bytes\n",
        CACHE_LINE_BYTES);
    fflush(stdout);

    printf("Iterations:          %u\n",
        NUM_ITERATIONS);
    fflush(stdout);

    initialize_buffer();

    printf("[WORKLOAD] Running THRASH_5WAY...\n");
    fflush(stdout);

    benchmark_result_t thrash =
        measure(run_thrash);

    result_sink ^= thrash.checksum;

    print_result(
        "THRASH_5WAY",
        thrash,
        (uint64_t)THRASH_LINES * NUM_ITERATIONS);

    printf("[WORKLOAD] Running FIT_4WAY...\n");
    fflush(stdout);

    benchmark_result_t fit =
        measure(run_fit);

    result_sink ^= fit.checksum;

    print_result(
        "FIT_4WAY",
        fit,
        (uint64_t)FIT_LINES * NUM_ITERATIONS);

    printf("[WORKLOAD] Running STREAM_512KB...\n");
    fflush(stdout);

    benchmark_result_t stream =
        measure(run_stream);

    result_sink ^= stream.checksum;

    print_result(
        "STREAM_512KB",
        stream,
        (uint64_t)STREAM_LINES * NUM_ITERATIONS);

    printf("\n====================================\n");
    fflush(stdout);
    printf("FINAL CHECKSUM: ");
    print_uint64(result_sink);
    printf("\n");
    fflush(stdout);
    printf("BENCHMARK COMPLETE\n");
    fflush(stdout);
    printf("====================================\n");
    fflush(stdout);

    return 0;
}
