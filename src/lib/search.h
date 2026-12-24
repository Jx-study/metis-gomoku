#ifndef SEARCH_H
#define SEARCH_H
#include "types.h"

// 對外入口：找最佳落子，只在這裡開關 idxValid，保證有效期不跨越回 Python 的邊界
void findBestMove(int board[BOARD_MAX][BOARD_MAX], int *bestX, int *bestY, int ai, int minX, int maxX, int minY, int maxY, int roundCounter);

// 每次 findBestMove 的搜索節點上限，0 表示不限；程序內持續有效，不隨置換表重設
void setNodeLimit(long long limit);
long long getNodeLimit(void);

// 最近一次 findBestMove 的節點數：miniMax 加葉節點算殺，不含根節點算殺
long long getSearchNodes(void);

// 最近一次 findBestMove 採用哪一層的結果；0 表示沒有用到主搜索
int getSearchDepth(void);

#endif
