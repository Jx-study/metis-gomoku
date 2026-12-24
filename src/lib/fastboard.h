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
    // 碼 0 可能超過 255 而繞回，沒有程式讀取它
    // 其他碼假設不到 256，實際對局不會達到
    uint8_t lineCount[2][16];            // [方][棋型碼]：已落子的棋型計數
    uint8_t setCount[2][FB_CLASSES];     // [方][類別]：空格數
    uint8_t stones[2];
} FbCounts;

// 一格在一個方向的棋型改變前的內容
typedef struct {
    uint64_t acc;
    uint8_t cell, dir, side, code, cls;
} FbChange;

// 一次落子的還原紀錄
typedef struct {
    uint64_t line[4][2];
    FbCounts counts;
    int cell, n;
    uint8_t cls[2];
    FbChange change[80];                 // 10 個鄰格 x 4 方向 x 2 方
} FbUndo;

typedef struct {
    uint64_t line[FB_LINES][2];          // [線][方]：各格的棋型，對手棋子處為 0
    uint16_t mask[FB_LINES][2];          // [線][方]：棋子位元
    uint64_t acc[FB_CELLS][2];           // [格][方]：四個方向的累加值，欄位見 fastboard.c
    uint8_t code[FB_CELLS][4][2];        // [格][方向][方]：棋型碼，對手棋子處無意義
    uint8_t cls[FB_CELLS][2];            // [格][方]：威脅類別，有子時為 FB_NONE
    uint8_t cell[FB_CELLS];              // 0 空、1 黑、2 白
    uint16_t occ[BOARD_MAX + 4];         // 各列有子的位元，前後各留兩列空白
    FbSet set[2][FB_CLASSES];            // [方][類別]：空格集合，FB_NONE 不維護
    FbCounts counts;
    int depth;                           // undo 的筆數
    FbUndo undo[FB_CELLS];
} FastBoard;

// 依盤面全部重算
void fbInit(FastBoard *b, int board[BOARD_MAX][BOARD_MAX]);

// 落子與撤銷；撤銷最後一手時走紀錄還原，其他順序重查四條線
void fbPlace(FastBoard *b, int c, int player);
void fbRemove(FastBoard *b, int c);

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

// 列出 5x5 內有子、合法且分數不為 0 的空格，回傳候選數
int fbGenMoves(FastBoard *b, int player, Move *moves);

#endif
