#ifndef SEARCH_H
#define SEARCH_H
#include "types.h"

// 對外入口：找最佳落子，只在這裡開關 idxValid，保證有效期不跨越回 Python 的邊界
// 沒有合法手時座標為 -1
void findBestMove(int board[BOARD_MAX][BOARD_MAX], int player, int *bestX, int *bestY);

// 對外入口：清掉跨手保留的搜索狀態，包含置換表、無解局面表與歷史分數
// 由 Python 端在啟動與重新開始時呼叫，之後的走法不受前一局影響
void initTranspositionTable(void);

// 每次 findBestMove 的搜索節點上限，程序內持續有效，不隨置換表重設
// 0 表示不限，改以 MAX_DEPTH 限制深度
void setNodeLimit(long long limit);
long long getNodeLimit(void);

// 最近一次 findBestMove 的節點數：miniMax 加葉節點算殺，不含根節點算殺
// 恰為上限加一表示搜索中途停止，否則不超過上限
long long getSearchNodes(void);

// 最近一次 findBestMove 完整搜完的深度
// 0 表示沒有用到主搜索，或第一層就中止
int getSearchDepth(void);

// 最近一次 findBestMove 所選手的分數，以行棋方視角計
// 供驗證與除錯使用
// 只能擋成五時為 0；中途停止時可能來自沒搜完的一層
int getSearchScore(void);

#endif
