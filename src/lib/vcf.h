#ifndef VCF_H
#define VCF_H
#include "types.h"

// 根節點入口：重置節點預算後開跑。attacker 是否有連續衝四強制勝，是則寫入首手 *wx,*wy
int vcfFindWin(int board[BOARD_MAX][BOARD_MAX], int attacker,
               int minX, int maxX, int minY, int maxY, int *wx, int *wy);

// 主搜索葉節點入口：最多展開 budget 個節點，*used 寫入用掉的節點數，預算不足時為 budget + 1
int vcfLeafWin(int board[BOARD_MAX][BOARD_MAX], int attacker, int budget,
               int minX, int maxX, int minY, int maxY, int *wx, int *wy, int *used);

// 最近一次根節點算殺的節點數，不含葉節點算殺
long long getVcfNodes(void);

#endif
