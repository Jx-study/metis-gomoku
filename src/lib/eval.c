#include "boardstate.h"
#include "pattern.h"
#include "eval.h"
#include "eval_weights.h"
#include "lines.h"

// 快速評估函數
int quickEvaluate(int board[BOARD_MAX][BOARD_MAX], int x, int y, int minX, int maxX, int minY, int maxY,int player) {
    // 根据进攻和防守策略评估位置的函数
    int total_score = 0, attack = 0, defence = 0;
    // [0:0, 1:0, 2:活二，3:活三，4:活四，5:五連，6:眠二，7:純衝四眠三，8:衝四，9:跳活三，10:跳活四，11:偏活跳三，12:跳四，13:偏活三，14:純衝四跳三，15:長連]
    int my_line[16] = {0}, op_line[16] = {0}; // 该位置落子后，自己和对手的连线数

    // 成五直接給最高分，與 judgeMove 共用同一套判定
    // 勝著不必再經棋型分類，也避免這類點被 score != 0 濾掉
    if (judgeMove(board, x, y, player) == 2) return 2000000;

    // 更新
    checkLine(board, x, y, player, my_line);
    checkLine(board, x, y, 3-player, op_line);

    // 進攻策略 - 提升關鍵連線得分，特別是活四、衝四、跳四
    // 偏活三/偏活跳三（13/11）緊急程度與跳活三同級：缺口一旦填上就是
    // 兩端全開的活四，不是弱棋型；純衝四眠三/跳三（7/14）延伸方向已鎖死，
    // 只是預先可防守的單點威脅，權重明顯低於 11/13
    attack   += 1000000 * my_line[5] +  // 五連
                100000  * my_line[4] +  // 活四
                20000   * my_line[10]+  // 跳活四
                10000   * my_line[8] +  // 衝四
                7000    * my_line[12]+  // 跳四
                8000    * my_line[3] +  // 活三
                4000    * my_line[9] +  // 跳活三
                4000    * my_line[13]+  // 偏活三
                4000    * my_line[11]+  // 偏活跳三
                700     * my_line[14]+  // 純衝四跳三
                500     * my_line[7] +  // 純衝四眠三
                50      * my_line[2] +  // 活二
                10      * my_line[6];   // 眠二

    // 四三解禁策略，若當前形成威脅可以加大進攻分數
    if (player == 1 && (my_line[3] > 0 || my_line[7]>0 || my_line[9]>0 || my_line[11]>0 || my_line[13]>0 || my_line[14]>0) && (my_line[4] > 0 ||my_line[8] > 0 ||my_line[10]>0||my_line[12]>0)) {
        attack += 500000;
    }

    // 防守策略 - 防守時同樣拉大連線得分差距，尤其是活四、衝四等關鍵連線
    defence  += 1000000 * op_line[5] +  // 五連
                100000  * op_line[4] +  // 活四
                20000   * op_line[10]+  // 跳活四
                10000   * op_line[8] +  // 衝四
                7000    * op_line[12]+  // 跳四
                8000    * op_line[3] +  // 活三
                4000    * op_line[9] +  // 跳活三
                4000    * op_line[13]+  // 偏活三
                4000    * op_line[11]+  // 偏活跳三
                700     * op_line[14]+  // 純衝四跳三
                500     * op_line[7] +  // 純衝四眠三
                50      * op_line[2] +  // 活二
                10      * op_line[6];   // 眠二

    // 計算（整數運算：避免浮點轉換的精度損耗）
    // 排序用 attack + defence：攻或防有價值的點都該排前面
    // 與 evaluate 判斷局面優劣不同，是刻意的
    total_score += attack + defence * 4 / 5;
    // 增加防守
    if(attack <= defence) total_score += defence / 10;
    return total_score;
}

// 單一空格的威脅類別，每格只取最高的一種；數值即旗標位元
#define THREAT_FIVE        1   // 成五，白棋長連也算
#define THREAT_LIVE_FOUR   2   // 活四
#define THREAT_DOUBLE_FOUR 4   // 有四，且四與三合計至少兩個
#define THREAT_FOUR        8   // 只有一個四
#define THREAT_DOUBLE_THREE 16 // 沒有四，有兩個以上的三

// [視角][四個方向的棋型碼，各佔 4 位元] 對應的威脅類別
static unsigned char threatClass[2][1 << 16];

static void ensureThreatClass(void) {
    static bool threatClassReady = false;
    if (threatClassReady) return;
    for (int p = 0; p < 2; p++) {
        for (int key = 0; key < (1 << 16); key++) {
            int line[16] = {0};
            for (int d = 0; d < 4; d++) line[(key >> (4 * d)) & 15]++;
            int fours = line[8] + line[10] + line[12];
            int threes = line[3] + line[9] + line[11] + line[13];
            int cls = 0;
            if (line[5] > 0 || (p == 1 && line[15] > 0)) cls = THREAT_FIVE;
            else if (line[4] > 0) cls = THREAT_LIVE_FOUR;
            else if (fours > 0) cls = (fours + threes >= 2) ? THREAT_DOUBLE_FOUR : THREAT_FOUR;
            else if (threes >= 2) cls = THREAT_DOUBLE_THREE;
            threatClass[p][key] = (unsigned char)cls;
        }
    }
    threatClassReady = true;
}

// 視角 p 在所有空格上的威脅類別聯集
// 不排除黑棋禁手點：權重依此定義訓練，改定義必須重新訓練
int threatFlags(int board[BOARD_MAX][BOARD_MAX], int p) {
    ensureThreatClass();
    int flags = 0;
    for (int y = 0; y < BOARD_MAX; y++) {
        for (int x = 0; x < BOARD_MAX; x++) {
            if (board[y][x] != 0 || neighborCount[y][x] == 0) continue;
            int key = 0;
            for (int d = 0; d < 4; d++) key |= patternTable[windowIdx[p][y][x][d]] << (4 * d);
            flags |= threatClass[p][key];
        }
    }
    return flags;
}

// 靜態評估：雙方棋型計數加威脅表，回傳 player 視角的分數
// 只能在增量表有效時呼叫；行棋方由子數推導，黑白子數須相等或黑多一顆
int evaluate(int board[BOARD_MAX][BOARD_MAX], int minX, int maxX, int minY, int maxY,int player) {
    int side = (stoneCount[0] == stoneCount[1]) ? 0 : 1;
    int now[2][16] = {{0}};
    checkNow(board, minX, maxX, minY, maxY, 1, now[0]);
    checkNow(board, minX, maxX, minY, maxY, 2, now[1]);

    int score = threatWeight[side][threatFlags(board, 0)][threatFlags(board, 1)];
    for (int p = 0; p < 2; p++) {
        for (int k = 2; k < 16; k++) score += countWeight[side][p][k] * now[p][k];
    }
    return side == player - 1 ? score : -score;
}

// 檢查是否有人勝利
int checkWin(int board[BOARD_MAX][BOARD_MAX], int minX, int maxX, int minY, int maxY, int currentPlayer) {
    int my_now[16] = {0}, op_now[16] = {0}; // 目前自己和对手的连线数
    checkNow(board, minX, maxX, minY,  maxY, currentPlayer, my_now);
    checkNow(board, minX, maxX, minY,  maxY, 3 - currentPlayer, op_now);

    // 若有一方玩家赢了
    if((currentPlayer == 2 && my_now[15]>0) ||my_now[5]>0) return currentPlayer;
    else if((3 - currentPlayer == 2 && op_now[15]>0) || op_now[5]>0) return 3-currentPlayer;
    else return 0; // 没有玩家赢
}
