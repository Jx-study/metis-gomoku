#ifndef BOARDSTATE_H
#define BOARDSTATE_H
#include <stdbool.h>

#include "types.h"
#include "fastboard.h"

// 搜索用的增量盤面，搜索期間以它為準
extern FastBoard fastBoard;

// fastBoard 是否可信
// 只在主搜索、vcfProbe、sortMoves 執行期間為真
// 其他入口如 checkUnValid 靠它改為直接讀盤面
extern bool idxValid;

// 依盤面重算 fastBoard，掛在搜索入口，不依賴逐手同步
void rebuildBoardState(int board[BOARD_MAX][BOARD_MAX]);

// 落子/撤銷單一入口，同步修正 fastBoard，不動 Zobrist key
void placeStone(int board[BOARD_MAX][BOARD_MAX], int x, int y, int player);
void removeStone(int board[BOARD_MAX][BOARD_MAX], int x, int y);

// 主搜索用，以格號落子/撤銷，一併更新 currentZobristKey
// board 維持搜索前的內容，搜索期間不可讀取；只有 BOARD_STATE_CHECK 會同步它供比對
void playStone(int board[BOARD_MAX][BOARD_MAX], int c, int player);
void takeBack(int board[BOARD_MAX][BOARD_MAX], int c, int player);

// 算殺用，限制見 fbPlaceVcf
void playStoneVcf(int board[BOARD_MAX][BOARD_MAX], int c, int player, FbVcfUndo *u);
void takeBackVcf(int board[BOARD_MAX][BOARD_MAX], int c, int player, const FbVcfUndo *u);

#endif
