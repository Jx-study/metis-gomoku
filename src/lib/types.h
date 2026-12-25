#ifndef TYPES_H
#define TYPES_H
#include <stdint.h>

// 棋盤大小的唯一定義處。Python 端透過 getBoardMax() 讀取此值
#define BOARD_MAX 15
#define MIDPOINT_X (BOARD_MAX / 2)
#define MIDPOINT_Y (BOARD_MAX / 2)
#define MAX_DEPTH 9 // 不限節點數時迭代加深的層數，黑棋再加 1；有節點上限時不使用
// 強制著法門檻：分數不低於此值的候選不受 top-N 截斷
// 主搜索也以此決定根節點是否減深，以及排序是否加分
// 代理指標而非精確判定：攻防相加，普通點也可能湊到門檻以上
// 改權重時要一併重算此值
#define FORCING_SCORE 8000
#define TABLE_SIZE (1 << 20)   // 1,048,576 個 entry，共 16MB
#define TABLE_MASK (TABLE_SIZE - 1)

// 置換表分數的意義
enum { HASH_NONE, HASH_LOWER, HASH_UPPER, HASH_EXACT };   // 未寫入、下界、上界、精確值

#define NO_HASH_MOVE 255   // 格號最大為 224

typedef struct {
    unsigned long long key;   // 含行棋方的局面 key，見 positionKey
    int score;                // 行棋方視角的分數
    signed char depth;        // 剩餘搜索深度，未寫入時為 -1
    unsigned char flag;       // HASH_*
    unsigned char move;       // 最佳走法的格號 y * BOARD_MAX + x，或 NO_HASH_MOVE
} HashEntry;
_Static_assert(sizeof(HashEntry) == 16, "HashEntry 應為 16 bytes");

typedef struct {
    int x, y, score;
} Move;

#endif
