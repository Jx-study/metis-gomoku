#ifndef VCF_H
#define VCF_H
#include "types.h"

// 連續衝四算殺，攻方沒有成五點時才能呼叫
// fastBoard 與 currentZobristKey 要對應目前盤面
// 結束後兩者還原
// 回傳必勝的總手數，雙方都計，0 表示沒找到
// 根節點版寫入首手的格號 *first
// 葉節點版最多展開 budget 個節點
// *used 寫入用掉的節點數，預算不足時為 budget + 1
int vcfRootMate(int board[BOARD_MAX][BOARD_MAX], int attacker, int *first);
int vcfLeafMate(int board[BOARD_MAX][BOARD_MAX], int attacker, int budget, int *used);

// 清掉兩者共用的無解局面表
void clearVcfTable(void);

// 最近一次根節點算殺的節點數，不含葉節點算殺；沒有算殺的那一手由搜索入口歸零
long long getVcfNodes(void);
void resetVcfNodes(void);

#endif
