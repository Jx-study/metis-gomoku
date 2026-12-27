#ifndef FASTBOARD_H
#define FASTBOARD_H
#include <stdbool.h>
#include <stdint.h>

#include "types.h"

// 每條線以 64 位元存放，每格 4 位元；FbSet 只有 256 格
_Static_assert(BOARD_MAX <= 15, "fastboard 只支援 15 路以下的棋盤");

// 增量盤面：落子與撤銷只更新棋型改變的格子，評估與威脅可直接讀取
// 格號為 y * BOARD_MAX + x
// 方 p 為 0 黑、1 白，等於玩家編號減一
#define FB_CELLS (BOARD_MAX * BOARD_MAX)
#define FB_LINES (BOARD_MAX * 6 - 2)   // 橫直各 BOARD_MAX，斜線各 2 * BOARD_MAX - 1

// 空格的威脅類別，每格每方只取最高的一種；類別 k 對應威脅旗標的位元 k - 1
enum {
    FB_NONE,
    FB_FIVE,           // 成五，白棋長連也算
    FB_LIVE_FOUR,      // 活四
    FB_DOUBLE_FOUR,    // 有四，且四與三合計至少兩個
    FB_FOUR,           // 只有一個四
    FB_DOUBLE_THREE,   // 沒有四，有兩個以上的三
    FB_CLASSES
};

typedef struct { uint64_t w[4]; } FbSet;   // 格號的集合

// 落子前整份複製，撤銷時直接寫回
typedef struct {
    int evalSum[2];                      // [行棋方]：棋型計數的加權和
    int cellSum[2];                      // [行棋方]：空格組合分數的總和
    // 碼 0 可能超過 255 而繞回，沒有程式讀取它
    // 其他碼假設不到 256，實際對局不會達到
    uint8_t lineCount[2][16];            // [方][棋型碼]：已落子的棋型計數
    uint8_t setCount[2][FB_CLASSES];     // [方][類別]：空格數
    uint8_t stones[2];
} FbCounts;

#define FB_MAX_CHANGES 80   // 一次落子最多改變的棋型：10 個鄰格 x 4 方向 x 2 方

// 一次落子的還原紀錄，各格改變前的內容另存在 FastBoard 的 change 陣列
typedef struct {
    uint64_t line[4][2];
    uint64_t whiteFourLines[2];
    FbCounts counts;
    int cell, changeStart, n;
    uint8_t cls[2];
} FbUndo;

// 算殺落子的還原紀錄，由呼叫端持有
typedef struct {
    uint64_t line[4][2];
    uint64_t whiteFourLines[2];
    uint64_t acc[FB_MAX_CHANGES];
    uint8_t cell[FB_MAX_CHANGES];
    uint8_t sideCls[FB_MAX_CHANGES];     // 方 << 3 | 威脅類別
    uint8_t setCount[2][FB_CLASSES];
    uint8_t stones[2];
    uint8_t cls[2];
    int n;
} FbVcfUndo;

typedef struct {
    uint64_t line[FB_LINES][2];          // [線][方]：各格的棋型，對手棋子處為 0
    uint16_t mask[FB_LINES][2];          // [線][方]：棋子位元
    uint64_t acc[FB_CELLS][2];           // [格][方]：四個方向的累加值，欄位見 fastboard.c
    uint16_t key[FB_CELLS][2];           // [格][方]：四個方向的棋型碼，每方向 4 位元，對手棋子處無意義
    uint8_t cls[FB_CELLS][2];            // [格][方]：威脅類別，有子時為 FB_NONE
    uint8_t cell[FB_CELLS];              // 0 空、1 黑、2 白
    uint16_t occ[BOARD_MAX + 4];         // 各列有子的位元，前後各留兩列空白
    FbSet set[2][FB_CLASSES];            // [方][類別]：空格集合，FB_NONE 不維護
    FbCounts counts;
    uint64_t whiteFourLines[2];          // 線的集合：長度六以上且至少有四顆白子
    int depth;                           // undo 的筆數
    int changeTop;                       // change 陣列已使用的筆數
    uint64_t changeAcc[FB_CELLS * FB_MAX_CHANGES];
    uint16_t changeKey[FB_CELLS * FB_MAX_CHANGES];
    uint8_t changeCell[FB_CELLS * FB_MAX_CHANGES];
    uint8_t changeSideCls[FB_CELLS * FB_MAX_CHANGES];   // 方 << 3 | 威脅類別
    FbUndo undo[FB_CELLS];
} FastBoard;

// 依盤面全部重算
void fbInit(FastBoard *b, int board[BOARD_MAX][BOARD_MAX]);

// 落子與撤銷；撤銷最後一手時走紀錄還原，其他順序重查四條線
void fbPlace(FastBoard *b, int c, int player);
void fbRemove(FastBoard *b, int c);

// 算殺用的落子與撤銷，必須後進先出
// 只更新 line、mask、acc、cls、cell、set、setCount、stones 與 whiteFourLines
// 其餘欄位維持算殺前的內容，撤銷前不可評估或列候選
void fbPlaceVcf(FastBoard *b, int c, int player, FbVcfUndo *u);
void fbRemoveVcf(FastBoard *b, int c, int player, const FbVcfUndo *u);

// 格 c 在方向 d 的棋型碼，算殺期間不可使用
static inline int fbGetCode(const FastBoard *b, int c, int d, int p) {
    return b->key[c][p] >> (4 * d) & 15;
}

// 方 p 在所有空格上的威脅旗標
int fbThreatFlags(const FastBoard *b, int p);

// 盤上已有成五，白棋含長連
bool fbWon(const FastBoard *b, int player);

/* 落子判定，回傳值與 judgeMove 相同 */
int fbJudge(FastBoard *b, int c, int player);

// 單一空格的攻防分數，與 quickEvaluate 相同
int fbScore(const FastBoard *b, int c, int player);

// 列出方 p 威脅類別在 first 到 last 之間的空格，回傳格數
int fbListCells(const FastBoard *b, int p, int first, int last, uint8_t cells[FB_CELLS]);

// 方 p 的某個威脅類別中格號最小的空格，沒有時回傳 -1
int fbFirstCell(const FastBoard *b, int p, int cls);

// 落子後同時有兩個以上的成五點；FB_DOUBLE_FOUR 含四三，要靠它區分
bool fbMakesTwoFives(const FastBoard *b, int c, int player);

// 落子後形成能推進成活四的三
bool fbMakesThree(const FastBoard *b, int c, int player);

// 一格落子後成四的各條線上，列出該格兩側五格內的空格，回傳格數
#define FB_FOUR_LINE_CELLS 40
int fbListFourLines(const FastBoard *b, int c, int player, uint8_t cells[FB_FOUR_LINE_CELLS]);

// 白棋落子後只差一子成長連的空格，白棋沒有成五點時才能呼叫
// 棋型碼只認恰好五，威脅類別看不到這種四
FbSet fbOverlineFours(const FastBoard *b);

// 為 false 時沒有長連型的四，不必掃描
static inline bool fbMayHaveOverlineFour(const FastBoard *b) {
    return (b->whiteFourLines[0] | b->whiteFourLines[1]) != 0;
}

static inline bool fbInSet(const FbSet *s, int c) { return s->w[c >> 6] >> (c & 63) & 1; }

// 該方沒有成五點時才能呼叫
// 列出 player 落子後會有成五點的空格，活四與雙四在前，回傳格數
int fbListFours(const FastBoard *b, int player, uint8_t cells[FB_CELLS]);

// 黑棋能下在格 c 時，列出白棋落子後使 c 變成禁手的空格，回傳格數
int fbListFoulMakers(FastBoard *b, int c, uint8_t cells[FB_CELLS]);

// 行棋方視角的靜態評估；行棋方由呼叫端指定，不看子數
int fbEvaluate(const FastBoard *b, int player);

// 列出 5x5 內有子且合法的空格，回傳格數
int fbListLegal(FastBoard *b, int player, uint8_t cells[FB_CELLS]);

// 同上，範圍縮小為 3x3 內，或八個方向上距離 2 的格有子
int fbListLegalStar(FastBoard *b, int player, uint8_t cells[FB_CELLS]);

// fbListLegal 之中分數不為 0 的格，回傳候選數
int fbGenMoves(FastBoard *b, int player, Move *moves);

#endif
