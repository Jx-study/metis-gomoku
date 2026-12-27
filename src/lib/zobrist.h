#ifndef ZOBRIST_H
#define ZOBRIST_H
#include "types.h"

extern HashEntry transpositionTable[TABLE_SIZE];
extern unsigned long long zobristTable[BOARD_MAX][BOARD_MAX][2];
extern unsigned long long currentZobristKey;

// 對外入口：由 Python 端在遊戲啟動時呼叫，不是 C 內部呼叫
void initZobristTable(void);

// 只清置換表
// 對外的 initTranspositionTable 在 search.c
// 會連同其他搜索狀態一起清
void clearHashTable(void);

unsigned long long computeZobristKey(int board[BOARD_MAX][BOARD_MAX]);
void updateZobristKey(int x, int y, int player);
void updateZobristKeyCell(int c, int player);   // 以格號指定位置

// currentZobristKey 只含棋子，再加上行棋方才能當局面的 key
unsigned long long positionKey(int player);

/* 找不到時回傳 NULL */
HashEntry* lookupHashEntry(unsigned long long key);
void storeHashEntry(unsigned long long key, int depth, int score, int flag, int move);

#endif
