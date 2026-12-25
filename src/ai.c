#include <stdlib.h>
#include <time.h>

#include "types.h"
#include "zobrist.h"
#include "pattern.h"
#include "boardstate.h"
#include "lines.h"
#include "eval.h"
#include "movegen.h"
#include "vcf.h"
#include "search.h"

// 回傳這顆 DLL 實際編譯時使用的棋盤大小
// Python 端據此建立 ctypes 陣列與版面尺寸，確保與二進位檔一致
int getBoardMax(void) {
    return BOARD_MAX;
}

// 範圍固定為整盤：依現有棋子縮小會看不到搜索途中下到範圍外的棋子
// 引擎已不使用範圍，只有測試與工具會呼叫
void getBounds(int board[BOARD_MAX][BOARD_MAX], int *minX, int *maxX, int *minY, int *maxY) {
    (void)board;
    *minX = 0;
    *maxX = BOARD_MAX - 1;
    *minY = 0;
    *maxY = BOARD_MAX - 1;
}

// 已有成五點時直接回傳該點，其餘交給根節點算殺；沒有必勝時回傳 -1
static int findProbeMove(int board[BOARD_MAX][BOARD_MAX], int attacker) {
    rebuildBoardState(board);
    int c = fbFirstCell(&fastBoard, attacker - 1, FB_FIVE);
    if (c >= 0) return c;
    currentZobristKey = computeZobristKey(board);
    return vcfRootMate(board, attacker, &c) > 0 ? c : -1;
}

// 測試用入口：只跑算殺，不必隔著 aiRound 驗證；對局不會呼叫
// 會寫入無解局面表，要呼叫 initTranspositionTable 清除
// 否則影響之後的搜索
/* attacker 有連續衝四強制勝時回傳 1 並寫入首手，否則回傳 0 */
int vcfProbe(int board[BOARD_MAX][BOARD_MAX], int attacker, int *wx, int *wy) {
    idxValid = true;
    int c = findProbeMove(board, attacker);
    idxValid = false;
    if (c < 0) return 0;
    *wx = c % BOARD_MAX;
    *wy = c / BOARD_MAX;
    return 1;
}

// AI回合
/* 無合法走法時回傳 bestx = besty = -1，呼叫端應視為和局而非非法落子 */
void aiRound(int board[BOARD_MAX][BOARD_MAX], int ai, int roundCounter,int* bestx, int* besty) {
    int x = -1, y = -1;   // 哨兵值：各分支都找不到合法點時原樣回傳
    if(ai == 1){ // 黑棋
        // 開局
        if (roundCounter == 1) { 
            x = MIDPOINT_X;
            y = MIDPOINT_Y;
        } 
        
        // 第二步：優先取中心左上斜角，被佔則依序換其他斜角
        // 依序掃描四個斜角，取第一個空點。舊版用 if/else-if 串接，但
        // else-if 的守衛檢查的是中心正上方、與該分支要下的斜角無關，
        // 且改用右上角後從未再檢查該點是否已被佔據。
        else if(roundCounter == 3){
            const int diag[4][2] = {
                {MIDPOINT_X - 1, MIDPOINT_Y - 1},
                {MIDPOINT_X + 1, MIDPOINT_Y - 1},
                {MIDPOINT_X - 1, MIDPOINT_Y + 1},
                {MIDPOINT_X + 1, MIDPOINT_Y + 1}
            };
            x = -1;
            y = -1;
            for(int i = 0; i < 4; i++){
                if(board[diag[i][1]][diag[i][0]] == 0){
                    x = diag[i][0];
                    y = diag[i][1];
                    break;
                }
            }
            // 四個斜角都被佔（正常對局不會發生，僅在悔棋等異常狀態下可能）
            // 時退回一般搜索，確保不會回傳已有棋子的座標。
            if(x < 0) findBestMove(board, ai, &x, &y);
        }
        // 第三手開始
        else{
            findBestMove(board, ai, &x, &y); // 找到最佳位置
        }
    }
    // 白棋
    else{
        if (roundCounter == 2){
            srand(time(NULL));  // 初始化隨機數生成器
            x = MIDPOINT_X - 1 + rand() % 3;  // 中心點 ±1 範圍內的隨機整數
            y = MIDPOINT_Y - 1 + rand() % 3;
            // 隨機點已被佔據（正常對局只有黑棋第一手在中心，但悔棋等異常
            // 狀態下可能有其他棋子），依序找 3x3 內第一個空點。
            if(board[y][x] != 0){
                int found = 0;
                for(int j = MIDPOINT_Y - 1; j <= MIDPOINT_Y + 1 && !found; j++){
                    for(int i = MIDPOINT_X - 1; i <= MIDPOINT_X + 1 && !found; i++){
                        if(board[j][i] == 0){
                            x = i;
                            y = j;
                            found = 1;
                        }
                    }
                }
                if(!found) findBestMove(board, ai, &x, &y);
            }
        }
        else{
            findBestMove(board, ai, &x, &y); // 找到最佳位置
        }
    }

    *bestx = x;
    *besty = y;
}
