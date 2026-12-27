#include <string.h>

#include "fastboard.h"
#include "pattern.h"
#include "eval_weights.h"

// acc 的低 32 位元為分數，高位每 4 位元一欄，記四個方向中該類棋型的個數
// 欄位由高到低依威脅類別的優先序排列，直接比大小即可分類
#define F_FIVE    (1ULL << 60)   // 成五，白棋含長連
#define F_LIVE4   (1ULL << 56)   // 活四
#define F_FOUR    (1ULL << 52)   // 衝四、跳活四、跳四
#define F_THREE   (1ULL << 48)   // 能推進成活四的三
#define F_TWIN4   (1ULL << 44)   // 同一條線上有兩個四
#define F_OVER    (1ULL << 40)   // 黑棋長連
#define F_BLOCK3  (1ULL << 36)   // 只能推進成衝四的三
#define FIELD(a, f) ((int)(((a) / (f)) & 7))
#define HAS(a, f)   (((a) & ((f) * 15)) != 0)

// 線上每格 4 位元存棋型碼；碼 1 未使用，借來表示同線雙四的跳活四
#define TWIN_NIBBLE 1
#define JUMP_LIVE_FOUR 10

// 方向順序與 checkLine 相同：水平、主對角線、垂直、副對角線
static const int STEP[4] = {1, BOARD_MAX + 1, BOARD_MAX, BOARD_MAX - 1};
static const int DIR_X[4] = {1, 1, 0, -1};
static const int DIR_Y[4] = {0, 1, 1, 1};

static uint8_t codeOf[16];                        // 線上的 4 位元 -> 棋型碼
static uint64_t accWeight[2][16];                 // [方][線上的 4 位元] -> acc 的增量
static uint64_t segTable[1 << (BOARD_MAX + 1)];   // [1 << 長度 | 己方棋子] -> 整段各格的棋型
static struct { int start, len, step; } lineInfo[FB_LINES];
static uint8_t cellLine[FB_CELLS][4];             // [格][方向] -> 線編號
static uint8_t cellPos[FB_CELLS][4];              // [格][方向] -> 線上位置
static uint8_t cellRow[FB_CELLS];                 // 格 -> occ 的列
static uint16_t cellOccBit[FB_CELLS];             // 格 -> occ 的位元
static int16_t cellWeight[2][1 << 16][2];         // [方][四個方向的棋型碼][行棋方] -> 空格分數

// 窗口內四的個數，數到 2 為止
// 以四子集合去重，規則同 lines.c 的 countFours
static int countFourGroups(int cells[11]) {
    unsigned int seen = 0;
    int n = 0;
    for (int pos = 0; pos < 11 && n < 2; pos++) {
        if (cells[pos] != CELL_EMPTY) continue;
        cells[pos] = CELL_SELF;
        for (int s = 1; s <= 5; s++) {
            if (pos < s || pos > s + 4) continue;
            bool five = true;
            for (int k = 0; k < 5; k++) {
                if (cells[s + k] != CELL_SELF) five = false;
            }
            // 恰好五：兩側外一格不得是己方子
            if (!five || cells[s - 1] == CELL_SELF) continue;
            if (s + 5 < 11 && cells[s + 5] == CELL_SELF) continue;
            unsigned int mask = (31u << s) & ~(1u << pos);
            if (n == 0 || mask != seen) {
                seen = mask;
                n++;
            }
            break;
        }
        cells[pos] = CELL_EMPTY;
    }
    return n;
}

// encodeWindow 的反向
static void decodeWindow(int idx, int cells[11]) {
    cells[5] = CELL_SELF;
    for (int i = 10; i >= 0; i--) {
        if (i == 5) continue;
        cells[i] = idx % 3;
        idx /= 3;
    }
}

// 線段兩端是牆或對手棋子，外側的棋子不影響段內棋型
static uint64_t classifySegment(int len, int self, const uint8_t *nibbles) {
    uint64_t word = 0;
    for (int i = 0; i < len; i++) {
        int idx = 0;
        for (int off = -5; off <= 5; off++) {
            if (off == 0) continue;
            int j = i + off;
            int cell = CELL_EMPTY;
            if (j < 0 || j >= len) cell = CELL_OPP;
            else if (self >> j & 1) cell = CELL_SELF;
            idx = idx * 3 + cell;
        }
        word |= (uint64_t)nibbles[idx] << (4 * i);
    }
    return word;
}

static void initSegTable(void) {
    static uint8_t nibbles[PATTERN_TABLE_SIZE];
    for (int i = 0; i < PATTERN_TABLE_SIZE; i++) {
        nibbles[i] = patternTable[i];
        // 同線雙四必有兩個成五點且不是四連，只會是跳活四
        if (patternTable[i] != JUMP_LIVE_FOUR) continue;
        int cells[11];
        decodeWindow(i, cells);
        if (countFourGroups(cells) >= 2) nibbles[i] = TWIN_NIBBLE;
    }
    for (int len = 0; len <= BOARD_MAX; len++) {
        for (int self = 0; self < (1 << len); self++) {
            segTable[(1 << len) + self] = classifySegment(len, self, nibbles);
        }
    }
}

// 分數與 quickEvaluate 的權重相同，改一處必須同時改另一處
static void initAccWeight(void) {
    static const int value[16] = {0, 0, 50, 8000, 100000, 1000000, 10, 500,
                                  10000, 4000, 20000, 4000, 7000, 4000, 700, 0};
    for (int k = 0; k < 16; k++) {
        int code = (k == TWIN_NIBBLE) ? JUMP_LIVE_FOUR : k;
        uint64_t a = (uint64_t)value[code];
        if (code == 5) a += F_FIVE;
        else if (code == 4) a += F_LIVE4;
        else if (isFourCode(code)) a += F_FOUR;
        else if (isThreeCode(code)) a += F_THREE;
        else if (code == 7 || code == 14) a += F_BLOCK3;
        if (k == TWIN_NIBBLE) a += F_TWIN4;
        codeOf[k] = (uint8_t)code;
        accWeight[0][k] = a + (code == 15 ? F_OVER : 0);
        accWeight[1][k] = a + (code == 15 ? F_FIVE : 0);
    }
}

// 為每條線編號，記下每格在四個方向屬於哪條線的第幾格
static void initLines(void) {
    int lines = 0;
    for (int d = 0; d < 4; d++) {
        for (int c = 0; c < FB_CELLS; c++) {
            int x = c % BOARD_MAX, y = c / BOARD_MAX;
            int px = x - DIR_X[d], py = y - DIR_Y[d];
            if (px >= 0 && px < BOARD_MAX && py >= 0) continue;   // 不是線的起點
            int n = 0;
            while (x >= 0 && x < BOARD_MAX && y < BOARD_MAX) {
                cellLine[y * BOARD_MAX + x][d] = (uint8_t)lines;
                cellPos[y * BOARD_MAX + x][d] = (uint8_t)n;
                n++;
                x += DIR_X[d];
                y += DIR_Y[d];
            }
            lineInfo[lines].start = c;
            lineInfo[lines].len = n;
            lineInfo[lines].step = STEP[d];
            lines++;
        }
    }
    for (int c = 0; c < FB_CELLS; c++) {
        cellRow[c] = (uint8_t)(c / BOARD_MAX + 2);
        cellOccBit[c] = (uint16_t)(1u << (c % BOARD_MAX));
    }
}

// 權重只列遞增排列的棋型碼，展開成四個方向的所有順序
static void initCellWeight(void) {
    for (size_t i = 0; i < sizeof(cellPattern) / sizeof(cellPattern[0]); i++) {
        const uint8_t *code = cellPattern[i].code;
        for (int order = 0; order < 256; order++) {
            int used = 0, key = 0;
            for (int d = 0; d < 4; d++) {
                int j = order >> (2 * d) & 3;
                used |= 1 << j;
                key |= code[j] << (4 * d);
            }
            if (used != 15) continue;   // 不是排列
            for (int p = 0; p < 2; p++) {
                for (int side = 0; side < 2; side++) cellWeight[p][key][side] = cellPattern[i].weight[p][side];
            }
        }
    }
}

static void ensureTables(void) {
    static bool ready = false;
    if (ready) return;
    ensurePatternTable();
    initSegTable();
    initAccWeight();
    initLines();
    initCellWeight();
    ready = true;
}

// 沒有四也沒有兩個以上的三最常見，先排除
static inline int classOf(uint64_t a) {
    if (a < 2 * F_THREE) return FB_NONE;
    if (a >= F_FIVE) return FB_FIVE;
    if (a >= F_LIVE4) return FB_LIVE_FOUR;
    if (a >= F_FOUR) return FIELD(a, F_FOUR) + FIELD(a, F_THREE) >= 2 ? FB_DOUBLE_FOUR : FB_FOUR;
    return FB_DOUBLE_THREE;
}

// 換類別並搬動集合，不動計數
static inline void moveClass(FastBoard *b, int c, int p, int old, int cls) {
    uint64_t bit = 1ULL << (c & 63);
    if (old != FB_NONE) b->set[p][old].w[c >> 6] ^= bit;
    if (cls != FB_NONE) b->set[p][cls].w[c >> 6] ^= bit;
    b->cls[c][p] = (uint8_t)cls;
}

static inline void setClass(FastBoard *b, int c, int p, int cls) {
    int old = b->cls[c][p];
    if (old == cls) return;
    moveClass(b, c, p, old, cls);
    b->counts.setCount[p][old]--;
    b->counts.setCount[p][cls]++;
}

// 不到四子的線不可能有長連型的四
static inline bool hasFourStones(int stones) {
    stones &= stones - 1;
    stones &= stones - 1;
    return (stones & (stones - 1)) != 0;
}

// 白子剛落在線 l
static inline void markWhiteFourLine(FastBoard *b, int l) {
    if (lineInfo[l].len >= 6 && hasFourStones(b->mask[l][1])) b->whiteFourLines[l >> 6] |= 1ULL << (l & 63);
}

static inline void countLine(FastBoard *b, int p, int code, int delta) {
    b->counts.lineCount[p][code] += delta;
    b->counts.evalSum[0] += delta * countWeight[0][p][code];
    b->counts.evalSum[1] += delta * countWeight[1][p][code];
}

// 加上或扣掉一個空格的組合分數
static inline void countCell(FastBoard *b, int p, int key, int delta) {
    b->counts.cellSum[0] += delta * cellWeight[p][key][0];
    b->counts.cellSum[1] += delta * cellWeight[p][key][1];
}

// 每 4 位元一格的差異壓成每格 1 位元
static inline uint64_t changedCells(uint64_t x) {
    x = (x | x >> 1 | x >> 2 | x >> 3) & 0x1111111111111111ULL;
    x = (x | x >> 3) & 0x0303030303030303ULL;
    x = (x | x >> 6) & 0x000F000F000F000FULL;
    x = (x | x >> 12) & 0x000000FF000000FFULL;
    return (x | x >> 24) & 0xFFFF;
}

// 查出 [lo, hi) 這一段的棋型，移到線上的位置
static inline uint64_t segment(int self, int lo, int hi) {
    int len = hi - lo;
    int stones = (self >> lo) & ((1 << len) - 1);
    return segTable[(1 << len) + stones] << (4 * lo);
}

// 位置 i 剛改變，重查方 p 在這條線上受影響的線段
// blocked 表示 i 上是對手棋子
static inline uint64_t lineWord(const FastBoard *b, int l, int p, int i, bool blocked) {
    int self = b->mask[l][p];
    int opp = b->mask[l][1 - p] & ~(1 << i);
    // 線段範圍 [lo, hi)：兩側最近的對手棋子或牆之間
    int below = opp & ((1 << i) - 1);
    int lo = below ? 32 - __builtin_clz((unsigned)below) : 0;
    int hi = i + __builtin_ctz((unsigned)(opp >> i | 1 << (lineInfo[l].len - i)));

    uint64_t range = ((1ULL << (4 * (hi - lo))) - 1) << (4 * lo);
    uint64_t part = blocked ? segment(self, lo, i) | segment(self, i + 1, hi)
                            : segment(self, lo, hi);
    return (b->line[l][p] & ~range) | part;
}

// 通過同一格的四條線，更新前後的棋型
typedef struct {
    uint64_t before[4], after[4];
    int start[4];
} LineDiff;

// 線上一個改變的位置：格號、方向、更新前後的 4 位元
typedef struct { int cell, dir, old, now; } LineChange;

// 重查方 p 通過格 c 的四條線，回傳改變的位置
// 每個方向 16 位元，不含格 c 本身，由呼叫端處理
static inline uint64_t refreshLines(FastBoard *b, int c, int p, bool blocked, LineDiff *diff) {
    uint64_t changed = 0;
    for (int d = 0; d < 4; d++) {
        int l = cellLine[c][d], i = cellPos[c][d];
        diff->before[d] = b->line[l][p];
        diff->after[d] = lineWord(b, l, p, i, blocked);
        b->line[l][p] = diff->after[d];
        diff->start[d] = lineInfo[l].start;
        uint64_t others = ~(15ULL << (4 * i));
        changed |= changedCells((diff->before[d] ^ diff->after[d]) & others) << (16 * d);
    }
    return changed;
}

// 取出 changed 最低位元對應的改變
static inline LineChange firstChange(const LineDiff *diff, uint64_t changed) {
    int bit = __builtin_ctzll(changed);
    int d = bit >> 4, i = bit & 15;
    return (LineChange){diff->start[d] + i * STEP[d], d,
                        (int)(diff->before[d] >> (4 * i) & 15), (int)(diff->after[d] >> (4 * i) & 15)};
}

// 更新方 p 在通過格 c 的四條線上有改變的棋型
// u 為 NULL 時不留紀錄
static inline void updateLines(FastBoard *b, int c, int p, bool blocked, FbUndo *u) {
    LineDiff diff;
    uint64_t changed = refreshLines(b, c, p, blocked, &diff);
    int top = b->changeTop;
    for (; changed; changed &= changed - 1) {
        LineChange h = firstChange(&diff, changed);
        int k = h.cell, oldCode = codeOf[h.old], nowCode = codeOf[h.now];
        uint64_t a = b->acc[k][p];
        int oldKey = b->key[k][p];
        int key = oldKey ^ (oldCode ^ nowCode) << (4 * h.dir);
        if (u) {
            b->changeAcc[top] = a;
            b->changeKey[top] = (uint16_t)oldKey;
            b->changeCell[top] = (uint8_t)k;
            b->changeSideCls[top] = (uint8_t)(p << 3 | b->cls[k][p]);
            top++;
        }
        b->key[k][p] = (uint16_t)key;
        a += accWeight[p][h.now] - accWeight[p][h.old];
        b->acc[k][p] = a;
        if (b->cell[k] == 0) {
            setClass(b, k, p, classOf(a));
            countCell(b, p, oldKey, -1);
            countCell(b, p, key, 1);
        } else {
            // 對手棋子處恆為 0，不會改變，這裡必為己方棋子
            countLine(b, p, oldCode, -1);
            countLine(b, p, nowCode, 1);
        }
    }
    if (u) {
        u->n += top - b->changeTop;
        b->changeTop = top;
    }
}

void fbPlace(FastBoard *b, int c, int player) {
    int p = player - 1;
    FbUndo *u = &b->undo[b->depth++];
    u->cell = c;
    u->changeStart = b->changeTop;
    u->n = 0;
    u->counts = b->counts;
    u->whiteFourLines[0] = b->whiteFourLines[0];
    u->whiteFourLines[1] = b->whiteFourLines[1];
    u->cls[0] = b->cls[c][0];
    u->cls[1] = b->cls[c][1];

    countCell(b, 0, b->key[c][0], -1);
    countCell(b, 1, b->key[c][1], -1);
    setClass(b, c, 0, FB_NONE);
    setClass(b, c, 1, FB_NONE);
    b->cell[c] = (uint8_t)player;
    b->occ[cellRow[c]] |= cellOccBit[c];
    b->counts.stones[p]++;
    for (int d = 0; d < 4; d++) {
        int l = cellLine[c][d];
        countLine(b, p, fbGetCode(b, c, d, p), 1);
        u->line[d][0] = b->line[l][0];
        u->line[d][1] = b->line[l][1];
        b->mask[l][p] |= (uint16_t)(1u << cellPos[c][d]);
        if (p == 1) markWhiteFourLine(b, l);
    }
    updateLines(b, c, p, false, u);
    updateLines(b, c, 1 - p, true, u);
}

// 以紀錄還原最後一次落子
static void undoLast(FastBoard *b) {
    const FbUndo *u = &b->undo[--b->depth];
    int c = u->cell, p = b->cell[c] - 1;
    b->counts = u->counts;
    b->whiteFourLines[0] = u->whiteFourLines[0];
    b->whiteFourLines[1] = u->whiteFourLines[1];
    b->occ[cellRow[c]] &= (uint16_t)~cellOccBit[c];
    b->cell[c] = 0;
    for (int d = 0; d < 4; d++) {
        int l = cellLine[c][d];
        b->line[l][0] = u->line[d][0];
        b->line[l][1] = u->line[d][1];
        b->mask[l][p] &= (uint16_t)~(1u << cellPos[c][d]);
    }
    // 每格每方最多一筆，還原順序不影響結果
    for (int i = u->changeStart; i < u->changeStart + u->n; i++) {
        int k = b->changeCell[i], q = b->changeSideCls[i] >> 3;
        int old = b->changeSideCls[i] & 7, now = b->cls[k][q];
        b->key[k][q] = b->changeKey[i];
        b->acc[k][q] = b->changeAcc[i];
        if (now != old) moveClass(b, k, q, now, old);
    }
    b->changeTop = u->changeStart;
    for (int q = 0; q < 2; q++) {
        if (u->cls[q] != FB_NONE) moveClass(b, c, q, FB_NONE, u->cls[q]);
    }
}

void fbRemove(FastBoard *b, int c) {
    if (b->depth > 0 && b->undo[b->depth - 1].cell == c) {
        undoLast(b);
        return;
    }
    // 不是最後一手，既有紀錄全部作廢
    b->depth = 0;
    b->changeTop = 0;
    int p = b->cell[c] - 1;
    b->counts.stones[p]--;
    b->occ[cellRow[c]] &= (uint16_t)~cellOccBit[c];
    b->cell[c] = 0;
    for (int d = 0; d < 4; d++) {
        int l = cellLine[c][d];
        countLine(b, p, fbGetCode(b, c, d, p), -1);
        b->mask[l][p] &= (uint16_t)~(1u << cellPos[c][d]);
        if (p == 1 && !hasFourStones(b->mask[l][1])) b->whiteFourLines[l >> 6] &= ~(1ULL << (l & 63));
    }
    updateLines(b, c, p, false, NULL);
    updateLines(b, c, 1 - p, false, NULL);

    // 格 c 重新成為空格，雙方的棋型從線上讀回
    for (int q = 0; q < 2; q++) {
        uint64_t a = 0;
        int key = 0;
        for (int d = 0; d < 4; d++) {
            int k = (int)(b->line[cellLine[c][d]][q] >> (4 * cellPos[c][d]) & 15);
            key |= codeOf[k] << (4 * d);
            a += accWeight[q][k];
        }
        b->acc[c][q] = a;
        b->key[c][q] = (uint16_t)key;
        countCell(b, q, key, 1);
        setClass(b, c, q, classOf(a));
    }
}

// 算殺版的 updateLines，不更新評估用的欄位
static void updateLinesVcf(FastBoard *b, int c, int p, bool blocked, FbVcfUndo *u) {
    LineDiff diff;
    uint64_t changed = refreshLines(b, c, p, blocked, &diff);
    int n = u->n;
    for (; changed; changed &= changed - 1) {
        LineChange h = firstChange(&diff, changed);
        int k = h.cell;
        uint64_t a = b->acc[k][p];
        u->acc[n] = a;
        u->cell[n] = (uint8_t)k;
        u->sideCls[n] = (uint8_t)(p << 3 | b->cls[k][p]);
        n++;
        a += accWeight[p][h.now] - accWeight[p][h.old];
        b->acc[k][p] = a;
        if (b->cell[k] == 0) setClass(b, k, p, classOf(a));
    }
    u->n = n;
}

void fbPlaceVcf(FastBoard *b, int c, int player, FbVcfUndo *u) {
    int p = player - 1;
    u->n = 0;
    for (int q = 0; q < 2; q++) {
        for (int k = 0; k < FB_CLASSES; k++) u->setCount[q][k] = b->counts.setCount[q][k];
        u->stones[q] = b->counts.stones[q];
        u->cls[q] = b->cls[c][q];
        u->whiteFourLines[q] = b->whiteFourLines[q];
    }

    setClass(b, c, 0, FB_NONE);
    setClass(b, c, 1, FB_NONE);
    b->cell[c] = (uint8_t)player;
    b->counts.stones[p]++;
    for (int d = 0; d < 4; d++) {
        int l = cellLine[c][d];
        u->line[d][0] = b->line[l][0];
        u->line[d][1] = b->line[l][1];
        b->mask[l][p] |= (uint16_t)(1u << cellPos[c][d]);
        if (p == 1) markWhiteFourLine(b, l);
    }
    updateLinesVcf(b, c, p, false, u);
    updateLinesVcf(b, c, 1 - p, true, u);
}

void fbRemoveVcf(FastBoard *b, int c, int player, const FbVcfUndo *u) {
    int p = player - 1;
    for (int q = 0; q < 2; q++) {
        for (int k = 0; k < FB_CLASSES; k++) b->counts.setCount[q][k] = u->setCount[q][k];
        b->counts.stones[q] = u->stones[q];
        b->whiteFourLines[q] = u->whiteFourLines[q];
    }
    b->cell[c] = 0;
    for (int d = 0; d < 4; d++) {
        int l = cellLine[c][d];
        b->line[l][0] = u->line[d][0];
        b->line[l][1] = u->line[d][1];
        b->mask[l][p] &= (uint16_t)~(1u << cellPos[c][d]);
    }
    for (int i = 0; i < u->n; i++) {
        int k = u->cell[i], q = u->sideCls[i] >> 3;
        int old = u->sideCls[i] & 7, now = b->cls[k][q];
        b->acc[k][q] = u->acc[i];
        if (now != old) moveClass(b, k, q, now, old);
    }
    for (int q = 0; q < 2; q++) {
        if (u->cls[q] != FB_NONE) moveClass(b, c, q, FB_NONE, u->cls[q]);
    }
}

// 禁手判定試下的還原紀錄，只含黑棋的 line 與 acc
typedef struct {
    LineDiff diff;
    uint64_t acc[FB_MAX_CHANGES / 2];
    uint8_t cell[FB_MAX_CHANGES / 2];
    int n;
} JudgeUndo;

// 禁手判定用的試下，只更新 cell、mask 與黑棋的 line、acc
// 撤銷前只能呼叫 fbJudge 判定黑棋
static void placeJudge(FastBoard *b, int c, int player, JudgeUndo *u) {
    b->cell[c] = (uint8_t)player;
    for (int d = 0; d < 4; d++) b->mask[cellLine[c][d]][player - 1] |= (uint16_t)(1u << cellPos[c][d]);
    uint64_t changed = refreshLines(b, c, 0, player == 2, &u->diff);
    int n = 0;
    for (; changed; changed &= changed - 1) {
        LineChange h = firstChange(&u->diff, changed);
        uint64_t a = b->acc[h.cell][0];
        u->acc[n] = a;
        u->cell[n] = (uint8_t)h.cell;
        n++;
        b->acc[h.cell][0] = a + accWeight[0][h.now] - accWeight[0][h.old];
    }
    u->n = n;
}

static void removeJudge(FastBoard *b, int c, int player, const JudgeUndo *u) {
    b->cell[c] = 0;
    for (int d = 0; d < 4; d++) {
        int l = cellLine[c][d];
        b->line[l][0] = u->diff.before[d];
        b->mask[l][player - 1] &= (uint16_t)~(1u << cellPos[c][d]);
    }
    for (int i = 0; i < u->n; i++) b->acc[u->cell[i]][0] = u->acc[i];
}

void fbInit(FastBoard *b, int board[BOARD_MAX][BOARD_MAX]) {
    ensureTables();
    memset(b, 0, sizeof(*b));   // 空盤各格的棋型都是 0
    b->counts.setCount[0][FB_NONE] = FB_CELLS;
    b->counts.setCount[1][FB_NONE] = FB_CELLS;
    for (int c = 0; c < FB_CELLS; c++) {
        int player = board[c / BOARD_MAX][c % BOARD_MAX];
        if (player != 0) fbPlace(b, c, player);
    }
    b->depth = 0;
    b->changeTop = 0;
}

// 5x5 內有子的空格，每列一組位元
static void nearRows(const FastBoard *b, uint16_t rows[BOARD_MAX]) {
    for (int y = 0; y < BOARD_MAX; y++) {
        unsigned int r = b->occ[y] | b->occ[y + 1] | b->occ[y + 2] | b->occ[y + 3] | b->occ[y + 4];
        r |= r << 1 | r << 2 | r >> 1 | r >> 2;
        rows[y] = (uint16_t)(r & ~b->occ[y + 2] & ((1u << BOARD_MAX) - 1));
    }
}

// 3x3 內有子，或八個方向上距離 2 有子的空格
static void starRows(const FastBoard *b, uint16_t rows[BOARD_MAX]) {
    for (int y = 0; y < BOARD_MAX; y++) {
        unsigned int same = b->occ[y + 2];
        unsigned int next = b->occ[y + 1] | b->occ[y + 3];   // 相鄰兩列
        unsigned int far = b->occ[y] | b->occ[y + 4];        // 相隔一列
        unsigned int r = same << 1 | same >> 1 | same << 2 | same >> 2;
        r |= next | next << 1 | next >> 1;
        r |= far | far << 2 | far >> 2;
        rows[y] = (uint16_t)(r & ~same & ((1u << BOARD_MAX) - 1));
    }
}

int fbListCells(const FastBoard *b, int p, int first, int last, uint8_t cells[FB_CELLS]) {
    int n = 0;
    for (int k = first; k <= last; k++) {
        if (b->counts.setCount[p][k] == 0) continue;
        for (int i = 0; i < 4; i++) {
            for (uint64_t w = b->set[p][k].w[i]; w; w &= w - 1) {
                cells[n++] = (uint8_t)(i * 64 + __builtin_ctzll(w));
            }
        }
    }
    return n;
}

int fbFirstCell(const FastBoard *b, int p, int cls) {
    for (int i = 0; i < 4; i++) {
        uint64_t w = b->set[p][cls].w[i];
        if (w) return i * 64 + __builtin_ctzll(w);
    }
    return -1;
}

bool fbMakesTwoFives(const FastBoard *b, int c, int player) {
    uint64_t a = b->acc[c][player - 1];
    return HAS(a, F_LIVE4) || HAS(a, F_TWIN4) || FIELD(a, F_FOUR) >= 2;
}

bool fbMakesThree(const FastBoard *b, int c, int player) {
    return HAS(b->acc[c][player - 1], F_THREE);
}

int fbListFourLines(const FastBoard *b, int c, int player, uint8_t cells[FB_FOUR_LINE_CELLS]) {
    int n = 0;
    for (int d = 0; d < 4; d++) {
        if (!isFourCode(fbGetCode(b, c, d, player - 1))) continue;
        int pos = cellPos[c][d], len = lineInfo[cellLine[c][d]].len;
        for (int i = pos - 5; i <= pos + 5; i++) {
            if (i == pos || i < 0 || i >= len) continue;
            int k = c + (i - pos) * STEP[d];
            if (b->cell[k] == 0) cells[n++] = (uint8_t)k;
        }
    }
    return n;
}

// 連續六格沒有黑子且恰有四顆白子時，兩個空格互為落子點與成五點
FbSet fbOverlineFours(const FastBoard *b) {
    FbSet found = {{0}};
    for (int i = 0; i < 2; i++) {
        for (uint64_t lines = b->whiteFourLines[i]; lines; lines &= lines - 1) {
            int l = i * 64 + __builtin_ctzll(lines);
            int white = b->mask[l][1];
            // starts 的位元 k 表示從 k 起的六格都沒有黑子
            int open = ~b->mask[l][0] & ((1 << lineInfo[l].len) - 1);
            int pairs = open & open >> 1;
            int starts = pairs & pairs >> 2 & pairs >> 4;
            for (; starts; starts &= starts - 1) {
                int empty = (63 << __builtin_ctz((unsigned)starts)) & ~white;
                int second = empty & (empty - 1);
                if (second == 0 || (second & (second - 1)) != 0) continue;
                for (; empty; empty &= empty - 1) {
                    int c = lineInfo[l].start + __builtin_ctz((unsigned)empty) * lineInfo[l].step;
                    found.w[c >> 6] |= 1ULL << (c & 63);
                }
            }
        }
    }
    return found;
}

int fbListFours(const FastBoard *b, int player, uint8_t cells[FB_CELLS]) {
    int n = fbListCells(b, player - 1, FB_LIVE_FOUR, FB_FOUR, cells);
    if (player == 1 || !fbMayHaveOverlineFour(b)) return n;
    FbSet overline = fbOverlineFours(b);
    for (int i = 0; i < 4; i++) {
        uint64_t w = overline.w[i];
        if (w == 0) continue;
        for (int k = FB_LIVE_FOUR; k <= FB_FOUR; k++) w &= ~b->set[1][k].w[i];
        for (; w; w &= w - 1) cells[n++] = (uint8_t)(i * 64 + __builtin_ctzll(w));
    }
    return n;
}

int fbThreatFlags(const FastBoard *b, int p) {
    int flags = 0;
    for (int k = FB_FIVE; k < FB_CLASSES; k++) {
        if (b->counts.setCount[p][k] > 0) flags |= 1 << (k - 1);
    }
    return flags;
}

int fbEvaluate(const FastBoard *b, int player) {
    int score = threatWeight[player - 1][fbThreatFlags(b, 0)][fbThreatFlags(b, 1)];
    return score + b->counts.evalSum[player - 1] + b->counts.cellSum[player - 1];
}

bool fbWon(const FastBoard *b, int player) {
    if (b->counts.lineCount[player - 1][5] > 0) return true;
    return player == 2 && b->counts.lineCount[1][15] > 0;
}

int fbScore(const FastBoard *b, int c, int player) {
    if (b->cls[c][player - 1] == FB_FIVE) return 2000000;
    uint64_t mine = b->acc[c][player - 1], theirs = b->acc[c][2 - player];
    int attack = (int)(uint32_t)mine, defence = (int)(uint32_t)theirs;
    // 四三解禁策略
    if (player == 1 && (HAS(mine, F_THREE) || HAS(mine, F_BLOCK3)) &&
        (HAS(mine, F_LIVE4) || HAS(mine, F_FOUR))) attack += 500000;
    int score = attack + defence * 4 / 5;
    if (attack <= defence) score += defence / 10;
    return score;
}

// 黑棋剛下在格 c，方向 d 的三能否推進到合法的活四
static bool canAdvance(FastBoard *b, int c, int d) {
    int l = cellLine[c][d], pos = cellPos[c][d];
    int self = b->mask[l][0], opp = b->mask[l][1];
    int cells[11];
    for (int k = 0; k < 11; k++) {
        int q = pos + k - 5;
        if (q < 0 || q >= lineInfo[l].len || (opp >> q & 1)) cells[k] = CELL_OPP;
        else cells[k] = (self >> q & 1) ? CELL_SELF : CELL_EMPTY;
    }
    // 活四點：補上後同一條線有兩個成五點，一個三最多兩處
    int spots = 0;
    for (int k = 0; k < 11 && spots < 2; k++) {
        if (cells[k] != CELL_EMPTY) continue;
        cells[k] = CELL_SELF;
        int fives = fivePoints(cells);
        cells[k] = CELL_EMPTY;
        if (fives < 2) continue;
        spots++;
        if (fbJudge(b, c + (k - 5) * STEP[d], 1) == 1) return true;
    }
    return false;
}

int fbJudge(FastBoard *b, int c, int player) {
    if (b->cell[c] != 0) return 0;
    uint64_t a = b->acc[c][player - 1];
    if (HAS(a, F_FIVE)) return 2;
    if (player == 2) return 1;
    if (HAS(a, F_OVER)) return -6;
    if (FIELD(a, F_THREE) >= 2) {
        // 三三：至少兩個三能推進到合法活四才是禁手
        int advance = 0;
        JudgeUndo u;
        placeJudge(b, c, 1, &u);
        for (int d = 0; d < 4 && advance < 2; d++) {
            int code = codeOf[b->line[cellLine[c][d]][0] >> (4 * cellPos[c][d]) & 15];
            if (isThreeCode(code) && canAdvance(b, c, d)) advance++;
        }
        removeJudge(b, c, 1, &u);
        if (advance >= 2) return -3;
    }
    // 四四：兩個方向各有四，或同一條線上有兩個四
    if (FIELD(a, F_LIVE4) + FIELD(a, F_FOUR) >= 2 || HAS(a, F_TWIN4)) return -4;
    return 1;
}

// 白子解除推進點的禁手後，原本不算的三會變成真的三
// 四與長連不會因白子增加，所以只有三三可能成立
int fbListFoulMakers(FastBoard *b, int c, uint8_t cells[FB_CELLS]) {
    if (FIELD(b->acc[c][0], F_THREE) < 2) return 0;
    int n = 0;
    for (int k = 0; k < FB_CELLS; k++) {
        if (b->cell[k] != 0 || k == c) continue;
        JudgeUndo u;
        placeJudge(b, k, 2, &u);
        if (fbJudge(b, c, 1) < 1) cells[n++] = (uint8_t)k;
        removeJudge(b, k, 2, &u);
    }
    return n;
}

// 依格號順序列出 rows 中的合法格
static int listLegalRows(FastBoard *b, int player, const uint16_t rows[BOARD_MAX], uint8_t cells[FB_CELLS]) {
    int n = 0;
    for (int y = 0; y < BOARD_MAX; y++) {
        for (unsigned int r = rows[y]; r; r &= r - 1) {
            int c = y * BOARD_MAX + __builtin_ctz(r);
            if (player == 1) {
                // 沒有四與長連，三又少於兩個時不可能是禁手
                uint64_t a = b->acc[c][0];
                bool suspect = HAS(a, F_OVER) || HAS(a, F_LIVE4) || HAS(a, F_FOUR) || FIELD(a, F_THREE) >= 2;
                if (suspect && fbJudge(b, c, 1) < 1) continue;
            }
            cells[n++] = (uint8_t)c;
        }
    }
    return n;
}

int fbListLegal(FastBoard *b, int player, uint8_t cells[FB_CELLS]) {
    uint16_t rows[BOARD_MAX];
    nearRows(b, rows);
    return listLegalRows(b, player, rows, cells);
}

int fbListLegalStar(FastBoard *b, int player, uint8_t cells[FB_CELLS]) {
    uint16_t rows[BOARD_MAX];
    starRows(b, rows);
    return listLegalRows(b, player, rows, cells);
}

int fbGenMoves(FastBoard *b, int player, Move *moves) {
    uint8_t cells[FB_CELLS];
    int legal = fbListLegal(b, player, cells), n = 0;
    for (int i = 0; i < legal; i++) {
        int c = cells[i], score = fbScore(b, c, player);
        if (score != 0) moves[n++] = (Move){c % BOARD_MAX, c / BOARD_MAX, score};
    }
    return n;
}
