#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <sys/resource.h>
#include "tinyasr.h"

static double now_s(void) {
    struct timespec ts; clock_gettime(CLOCK_MONOTONIC, &ts);
    return ts.tv_sec + ts.tv_nsec / 1e9;
}

/* usage: tinyasr-cli <model.tzf> <silero_vad.onnx> <audio.f32> <lang> [threads] [beam] [para.tpar]
 * Prints {"chunks":[{text,start,end},...]} to stdout and timing/metrics to stderr. */
int main(int argc, char **argv) {
    if (argc < 5) {
        fprintf(stderr, "usage: %s model.tzf silero_vad.onnx audio.f32 lang [threads] [beam] [para.tpar]\n", argv[0]);
        return 2;
    }
    const char *model = argv[1], *vad = argv[2], *audio = argv[3], *lang = argv[4];
    int threads = argc > 5 ? atoi(argv[5]) : 0;
    int beam = argc > 6 ? atoi(argv[6]) : 4;
    const char *para = argc > 7 ? argv[7] : NULL;

    double t0 = now_s();
    char err[512] = {0};
    tinyasr_models *m = tinyasr_load_file(model, vad, err, sizeof err);
    if (!m) { fprintf(stderr, "load failed: %s\n", err); return 1; }
    double t_load = now_s() - t0;
    if (threads > 1) tinyasr_set_threads(m, (uint32_t)threads);
    if (para) tinyasr_set_para_file(m, para, err, sizeof err);

    FILE *f = fopen(audio, "rb");
    if (!f) { perror("audio"); tinyasr_free(m); return 1; }
    fseek(f, 0, SEEK_END); long sz = ftell(f); fseek(f, 0, SEEK_SET);
    if (sz <= 0) { fclose(f); tinyasr_free(m); return 3; }
    size_t n = (size_t)sz / sizeof(float);
    float *pcm = malloc((size_t)sz);
    if (!pcm || fread(pcm, 1, (size_t)sz, f) != (size_t)sz) {
        perror("read"); fclose(f); free(pcm); tinyasr_free(m); return 1;
    }
    fclose(f);
    double audio_s = (double)n / 16000.0;

    double t1 = now_s();
    tinyasr_file *file = tinyasr_file_new(m, lang, (uint32_t)beam, err, sizeof err);
    if (!file) { fprintf(stderr, "file_new failed: %s\n", err); free(pcm); tinyasr_free(m); return 1; }
    tinyasr_file_push(file, pcm, n);
    tinyasr_file_finish(file);
    printf("{\"chunks\":[");
    int first = 1;
    const char *j;
    while ((j = tinyasr_file_next(file)) != NULL) {
        char *tmp = strdup(j);
        char *p = tmp;
        while (*p == '[' || *p == ' ' || *p == 10 || *p == 13) p++;
        char *e = p + strlen(p);
        while (e > p && (e[-1] == ']' || e[-1] == 10 || e[-1] == 13 || e[-1] == ' ')) *--e = 0;
        if (strlen(p) > 0) { if (!first) printf(","); printf("%s", p); first = 0; }
        free(tmp);
    }
    printf("]}\n");
    double t_run = now_s() - t1;
    struct rusage ru; getrusage(RUSAGE_SELF, &ru);
    fprintf(stderr, "load=%.2fs run=%.3fs audio=%.2fs rtf=%.3fx speed=%.1fx maxrss=%.0fMB threads=%d beam=%d\n",
            t_load, t_run, audio_s, t_run / audio_s, audio_s / t_run, ru.ru_maxrss / 1024.0, threads, beam);
    tinyasr_file_free(file);
    free(pcm);
    tinyasr_free(m);
    return 0;
}
