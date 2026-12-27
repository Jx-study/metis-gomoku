#include <string.h>

#include "vcf.h"
#include "boardstate.h"
#include "zobrist.h"

// VCF：連續衝四的強制勝搜索
// 守方的應手唯一（擋成五點），樹極窄，少量節點就能搜得很深
// 只算衝四與活四，不含應手不唯一的活三；寧可漏殺，不可誤判必勝

#define ROOT_MAX_NODES 10000      // 根節點算殺的節點預算
#define MATE_MAX_FOURS 12         // 攻方衝四次數上限
#define NO_MATE_SIZE (1 << 16)

enum { MATE_UNKNOWN = -1, MATE_NONE = 0 };   // 沒有搜完、證明無解

static long long vcfNodes = 0;    // 最近一次根節點算殺

// 已證明無解的局面，跨手沿用；衝四換順序走到同一盤面時不重算
static unsigned long long noMateKeys[NO_MATE_SIZE];

void clearVcfTable(void) { memset(noMateKeys, 0, sizeof(noMateKeys)); }

static int mateSearch(int board[BOARD_MAX][BOARD_MAX], int attacker, int fours, int only, int *budget, int *first);

/* 攻方剛衝四後的結果：必勝時為含這一手的手數，否則為 MATE_NONE 或 MATE_UNKNOWN */
static int mateAfterFour(int board[BOARD_MAX][BOARD_MAX], int attacker, int fours, int *budget) {
    int defender = 3 - attacker;
    int fives = fastBoard.counts.setCount[attacker - 1][FB_FIVE];
    // 沒有成五威脅，或守方能搶先成五
    if (fives == 0 || fastBoard.counts.setCount[defender - 1][FB_FIVE] > 0) return MATE_NONE;
    if (fives >= 2) return 3;
    int block = fbFirstCell(&fastBoard, attacker - 1, FB_FIVE);
    if (fbJudge(&fastBoard, block, defender) < 1) return 3;   // 黑棋擋在禁手點

    // 唯一的成五點被擋住，攻方這時沒有成五點
    FbVcfUndo u;
    playStoneVcf(board, block, defender, &u);
    int counter = fastBoard.counts.setCount[defender - 1][FB_FIVE];
    int mate = MATE_NONE;
    if (counter <= 1) {
        // 守方反四時，攻方下一手只能擋在那一格
        int only = counter == 1 ? fbFirstCell(&fastBoard, defender - 1, FB_FIVE) : -1;
        int next;
        mate = mateSearch(board, attacker, fours - 1, only, budget, &next);
        if (mate > 0) mate += 2;
    }
    takeBackVcf(board, block, defender, &u);
    return mate;
}

// only 不是 -1 時攻方只能下在該格；回傳值同 mateAfterFour
static int mateSearch(int board[BOARD_MAX][BOARD_MAX], int attacker, int fours, int only, int *budget, int *first) {
    unsigned long long key = positionKey(attacker);
    if (noMateKeys[key & (NO_MATE_SIZE - 1)] == key) return MATE_NONE;
    if (fours <= 0) return MATE_UNKNOWN;
    if (*budget <= 0) {
        *budget = -1;   // 標記還需要節點，與剛好用完區分
        return MATE_UNKNOWN;
    }
    (*budget)--;

    uint8_t cells[FB_CELLS];
    int n = fbListFours(&fastBoard, attacker, cells);
    bool complete = true;
    for (int i = 0; i < n; i++) {
        int c = cells[i];
        if (only >= 0 && c != only) continue;
        if (fbJudge(&fastBoard, c, attacker) < 1) continue;
        FbVcfUndo u;
        playStoneVcf(board, c, attacker, &u);
        int mate = mateAfterFour(board, attacker, fours, budget);
        takeBackVcf(board, c, attacker, &u);
        if (mate > 0) {
            *first = c;
            return mate;
        }
        if (mate == MATE_UNKNOWN) complete = false;
    }
    if (!complete) return MATE_UNKNOWN;
    noMateKeys[key & (NO_MATE_SIZE - 1)] = key;
    return MATE_NONE;
}

// 先看計數，沒有棋型碼的四才為白棋掃描長連型
static bool hasFourMove(int attacker) {
    for (int k = FB_LIVE_FOUR; k <= FB_FOUR; k++) {
        if (fastBoard.counts.setCount[attacker - 1][k] > 0) return true;
    }
    if (attacker == 1 || !fbMayHaveOverlineFour(&fastBoard)) return false;
    FbSet overline = fbOverlineFours(&fastBoard);
    return (overline.w[0] | overline.w[1] | overline.w[2] | overline.w[3]) != 0;
}

static int findMate(int board[BOARD_MAX][BOARD_MAX], int attacker, int budget, int *first, int *used) {
    *used = 0;
    if (!hasFourMove(attacker)) return 0;
    int left = budget;
    int mate = mateSearch(board, attacker, MATE_MAX_FOURS, -1, &left, first);
    *used = budget - left;
    return mate > 0 ? mate : 0;
}

int vcfRootMate(int board[BOARD_MAX][BOARD_MAX], int attacker, int *first) {
    int used;
    int mate = findMate(board, attacker, ROOT_MAX_NODES, first, &used);
    vcfNodes = used > ROOT_MAX_NODES ? ROOT_MAX_NODES : used;
    return mate;
}

int vcfLeafMate(int board[BOARD_MAX][BOARD_MAX], int attacker, int budget, int *used) {
    int first;
    return findMate(board, attacker, budget, &first, used);
}

void resetVcfNodes(void) { vcfNodes = 0; }
long long getVcfNodes(void) { return vcfNodes; }
