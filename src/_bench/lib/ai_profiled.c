/* 效能量測版：不複製 ai.c，改用生成的中間檔 + wrapper 記錄呼叫次數與耗時。
   ai.c 一改就跟著改，不會像舊版那樣落後主線而沒有任何提示。

   編譯與量測（在 src/_bench/ 執行）：
       python bench.py hotspots     // 生成 -> 編譯 -> 量測 -> 刪掉生成物

   注意不能用 `#define evaluate prof_real_evaluate` 這種改名法：那會把 ai.c 內部的
   呼叫一起改掉，內部呼叫直接跳過 wrapper，所有計數器恆為 0。生成器只改定義處。
   計數器與 getXxxSeconds() 皆為非 static，供 ctypes 讀取。 */

#include <stdint.h>

/* 生成檔：函數定義已改名為 prof_real_*，呼叫處維持原名，連結時綁到下方 wrapper。
   ai.c 內部彼此的呼叫也會經過 wrapper，這是刻意的：例如 fbJudge 的
   耗時包含它被主搜索、算殺與候選列舉各處呼叫的部分。 */
#include "ai_profiled_core.generated.c"

/* 高解析度計時：clock() 在 Windows 上只有 ~15ms 粒度，量 fbPlace 這種
   單次數十奈秒的函數會整片讀成 0。改用 QueryPerformanceCounter。 */
#if defined(_WIN32)
  #include <windows.h>
  static double profFreq = 0.0;
  static inline double profNow(void) {
      LARGE_INTEGER t;
      if (profFreq == 0.0) {
          LARGE_INTEGER f;
          QueryPerformanceFrequency(&f);
          profFreq = (double)f.QuadPart;
      }
      QueryPerformanceCounter(&t);
      return (double)t.QuadPart / profFreq;
  }
#else
  #include <time.h>
  static inline double profNow(void) {
      struct timespec ts;
      clock_gettime(CLOCK_MONOTONIC, &ts);
      return ts.tv_sec + ts.tv_nsec * 1e-9;
  }
#endif

long long g_miniMaxCalls = 0;
long long g_vcfRootMateCalls = 0;
long long g_vcfLeafMateCalls = 0;
long long g_fbListLegalStarCalls = 0;
long long g_fbListFoursCalls = 0;
long long g_fbListFoulMakersCalls = 0;
long long g_fbEvaluateCalls = 0;
long long g_fbScoreCalls = 0;
long long g_fbJudgeCalls = 0;
long long g_fbPlaceCalls = 0;
long long g_fbRemoveCalls = 0;
long long g_fbPlaceVcfCalls = 0;
long long g_fbRemoveVcfCalls = 0;

static double g_vcfRootMateSec = 0.0;
static double g_vcfLeafMateSec = 0.0;
static double g_fbListLegalStarSec = 0.0;
static double g_fbListFoursSec = 0.0;
static double g_fbListFoulMakersSec = 0.0;
static double g_fbEvaluateSec = 0.0;
static double g_fbScoreSec = 0.0;
static double g_fbJudgeSec = 0.0;
static double g_fbPlaceSec = 0.0;
static double g_fbRemoveSec = 0.0;
static double g_fbPlaceVcfSec = 0.0;
static double g_fbRemoveVcfSec = 0.0;

void resetProfileCounters(void) {
    g_miniMaxCalls = 0;
    g_vcfRootMateCalls = 0;
    g_vcfRootMateSec = 0.0;
    g_vcfLeafMateCalls = 0;
    g_vcfLeafMateSec = 0.0;
    g_fbListLegalStarCalls = 0;
    g_fbListLegalStarSec = 0.0;
    g_fbListFoursCalls = 0;
    g_fbListFoursSec = 0.0;
    g_fbListFoulMakersCalls = 0;
    g_fbListFoulMakersSec = 0.0;
    g_fbEvaluateCalls = 0;
    g_fbEvaluateSec = 0.0;
    g_fbScoreCalls = 0;
    g_fbScoreSec = 0.0;
    g_fbJudgeCalls = 0;
    g_fbJudgeSec = 0.0;
    g_fbPlaceCalls = 0;
    g_fbPlaceSec = 0.0;
    g_fbRemoveCalls = 0;
    g_fbRemoveSec = 0.0;
    g_fbPlaceVcfCalls = 0;
    g_fbPlaceVcfSec = 0.0;
    g_fbRemoveVcfCalls = 0;
    g_fbRemoveVcfSec = 0.0;
}

double getVcfRootMateSeconds(void) { return g_vcfRootMateSec; }
double getVcfLeafMateSeconds(void) { return g_vcfLeafMateSec; }
double getFbListLegalStarSeconds(void) { return g_fbListLegalStarSec; }
double getFbListFoursSeconds(void) { return g_fbListFoursSec; }
double getFbListFoulMakersSeconds(void) { return g_fbListFoulMakersSec; }
double getFbEvaluateSeconds(void) { return g_fbEvaluateSec; }
double getFbScoreSeconds(void) { return g_fbScoreSec; }
double getFbJudgeSeconds(void) { return g_fbJudgeSec; }
double getFbPlaceSeconds(void) { return g_fbPlaceSec; }
double getFbRemoveSeconds(void) { return g_fbRemoveSec; }
double getFbPlaceVcfSeconds(void) { return g_fbPlaceVcfSec; }
double getFbRemoveVcfSeconds(void) { return g_fbRemoveVcfSec; }

/* 巢狀耗時的處理：fbJudge 由主搜索、算殺與候選列舉呼叫，
   各自的秒數會重疊，不能直接相加當「總計 100%」。每個數字都是
   「該函數的 inclusive 總耗時佔單手 aiRound 的比例」，分開讀。
   miniMax 是遞迴的，只計次不計時（inclusive 時間等於整次搜索，無資訊）。

   呼叫次數極高的函數（fbPlace、fbRemove 一手可達數十萬次）的佔比含 profNow()
   自身的開銷。這類函數的秒數不能用，只讀呼叫數，工作量改用 bench.py budget。 */

int miniMax(int board[BOARD_MAX][BOARD_MAX], int player, int depth, int alpha, int beta, int ply,
            bool cutNode) {
    g_miniMaxCalls++;
    return prof_real_miniMax(board, player, depth, alpha, beta, ply, cutNode);
}

int vcfRootMate(int board[BOARD_MAX][BOARD_MAX], int attacker, int *first) {
    g_vcfRootMateCalls++;
    double t0 = profNow();
    int r = prof_real_vcfRootMate(board, attacker, first);
    g_vcfRootMateSec += profNow() - t0;
    return r;
}

int vcfLeafMate(int board[BOARD_MAX][BOARD_MAX], int attacker, int budget, int *used) {
    g_vcfLeafMateCalls++;
    double t0 = profNow();
    int r = prof_real_vcfLeafMate(board, attacker, budget, used);
    g_vcfLeafMateSec += profNow() - t0;
    return r;
}

int fbListLegalStar(FastBoard *b, int player, uint8_t cells[FB_CELLS]) {
    g_fbListLegalStarCalls++;
    double t0 = profNow();
    int r = prof_real_fbListLegalStar(b, player, cells);
    g_fbListLegalStarSec += profNow() - t0;
    return r;
}

int fbListFours(const FastBoard *b, int player, uint8_t cells[FB_CELLS]) {
    g_fbListFoursCalls++;
    double t0 = profNow();
    int r = prof_real_fbListFours(b, player, cells);
    g_fbListFoursSec += profNow() - t0;
    return r;
}

int fbListFoulMakers(FastBoard *b, int c, uint8_t cells[FB_CELLS]) {
    g_fbListFoulMakersCalls++;
    double t0 = profNow();
    int r = prof_real_fbListFoulMakers(b, c, cells);
    g_fbListFoulMakersSec += profNow() - t0;
    return r;
}

int fbEvaluate(const FastBoard *b, int player) {
    g_fbEvaluateCalls++;
    double t0 = profNow();
    int r = prof_real_fbEvaluate(b, player);
    g_fbEvaluateSec += profNow() - t0;
    return r;
}

int fbScore(const FastBoard *b, int c, int player) {
    g_fbScoreCalls++;
    double t0 = profNow();
    int r = prof_real_fbScore(b, c, player);
    g_fbScoreSec += profNow() - t0;
    return r;
}

int fbJudge(FastBoard *b, int c, int player) {
    g_fbJudgeCalls++;
    double t0 = profNow();
    int r = prof_real_fbJudge(b, c, player);
    g_fbJudgeSec += profNow() - t0;
    return r;
}

void fbPlace(FastBoard *b, int c, int player) {
    g_fbPlaceCalls++;
    double t0 = profNow();
    prof_real_fbPlace(b, c, player);
    g_fbPlaceSec += profNow() - t0;
}

void fbRemove(FastBoard *b, int c) {
    g_fbRemoveCalls++;
    double t0 = profNow();
    prof_real_fbRemove(b, c);
    g_fbRemoveSec += profNow() - t0;
}

void fbPlaceVcf(FastBoard *b, int c, int player, FbVcfUndo *u) {
    g_fbPlaceVcfCalls++;
    double t0 = profNow();
    prof_real_fbPlaceVcf(b, c, player, u);
    g_fbPlaceVcfSec += profNow() - t0;
}

void fbRemoveVcf(FastBoard *b, int c, int player, const FbVcfUndo *u) {
    g_fbRemoveVcfCalls++;
    double t0 = profNow();
    prof_real_fbRemoveVcf(b, c, player, u);
    g_fbRemoveVcfSec += profNow() - t0;
}
