#include <stddef.h>

#include "zobrist.h"

#define WHITE_TO_MOVE_KEY 0x9D39247E33776D41ULL   // 輪到白棋時併入 key 的固定值

HashEntry transpositionTable[TABLE_SIZE];
unsigned long long zobristTable[BOARD_MAX][BOARD_MAX][2];  // 2 for player 1, player 2
unsigned long long currentZobristKey = 0;

// 64 位元亂數產生器（splitmix64）
// 不能用 rand()：Windows/mingw 的 RAND_MAX 僅 15 位元，key 熵不足會造成 TT 假命中
static unsigned long long splitmix64(unsigned long long *state) {
    unsigned long long z = (*state += 0x9E3779B97F4A7C15ULL);
    z = (z ^ (z >> 30)) * 0xBF58476D1CE4E5B9ULL;
    z = (z ^ (z >> 27)) * 0x94D049BB133111EBULL;
    return z ^ (z >> 31);
}

// 初始化 Zobrist 哈希表
// 種子固定：key 分布不需隨機，固定反而讓 A/B 對照可重現
void initZobristTable() {
    unsigned long long state = 0x243F6A8885A308D3ULL;
    for (int i = 0; i < BOARD_MAX; i++) {
        for (int j = 0; j < BOARD_MAX; j++) {
            for (int k = 0; k < 2; k++) {
                zobristTable[i][j][k] = splitmix64(&state);
            }
        }
    }
}

// 0 是合法格號與深度，未寫入的 entry 要另外標記
void clearHashTable(void) {
    for (int i = 0; i < TABLE_SIZE; i++) {
        transpositionTable[i] = (HashEntry){0, 0, -1, HASH_NONE, NO_HASH_MOVE};
    }
}

// 計算初始哈希值
unsigned long long computeZobristKey(int board[BOARD_MAX][BOARD_MAX]) {
    unsigned long long key = 0;
    for (int i = 0; i < BOARD_MAX; i++) {
        for (int j = 0; j < BOARD_MAX; j++) {
            if (board[i][j] != 0) {
                key ^= zobristTable[i][j][board[i][j] - 1];
            }
        }
    }
    return key;
}

unsigned long long positionKey(int player) {
    return player == 2 ? currentZobristKey ^ WHITE_TO_MOVE_KEY : currentZobristKey;
}

// 尋找現在哈希值是否有在置換表中
HashEntry* lookupHashEntry(unsigned long long key) {
    HashEntry *entry = &transpositionTable[key & TABLE_MASK];
    return entry->key == key ? entry : NULL;
}

// 更新哈希值
// 索引順序必須與 computeZobristKey 的 board[y][x] 一致
// 否則整盤重算與逐手 XOR 對不起來，同一局面在不同手會算出不同的 key
void updateZobristKey(int x, int y, int player) {
    currentZobristKey ^= zobristTable[y][x][player-1];  // 异或操作来更新哈希值
}

void updateZobristKeyCell(int c, int player) {
    // 視為一維陣列，省去換算座標的除法
    currentZobristKey ^= (&zobristTable[0][0][0])[c * 2 + player - 1];
}

// 存取哈希值進哈希表
void storeHashEntry(unsigned long long key, int depth, int score, int flag, int move) {
    // Always-replace: 直接覆蓋，不管舊 entry 是什麼
    transpositionTable[key & TABLE_MASK] = (HashEntry){
        key, score, (signed char)depth, (unsigned char)flag, (unsigned char)move,
    };
}
