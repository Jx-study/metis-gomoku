#include <stdlib.h>
#include <string.h>
#include <stdio.h>

#include "movegen.h"
#include "lines.h"
#include "eval.h"
#include "boardstate.h"

// 檢查5*5周圍是否有棋子
bool hasAdjacentPiece(int board[BOARD_MAX][BOARD_MAX], int x, int y) {
    int range = 2;
    for (int dx = -range; dx <= range; dx++) {
        for (int dy = -range; dy <= range; dy++) {
            if (dx == 0 && dy == 0) continue;
            int nx = x + dx, ny = y + dy;
            if (nx >= 0 && nx < BOARD_MAX && ny >= 0 && ny < BOARD_MAX && board[ny][nx] != 0) {
                return true;
            }
        }
    }
    return false;
}

// 保底走法的合法性判斷：非空位、有鄰子、黑棋不犯禁手
static inline bool isCandidateLegal(int board[BOARD_MAX][BOARD_MAX], int x, int y, int player) {
    if (board[y][x] != 0 || !hasAdjacentPiece(board, x, y)) return false;
    if (player == 1 && checkUnValid(board, x, y, player) != 1) return false;
    return true;
}

// 分數大到小排序
// 同分依座標排序：qsort 不穩定，交給 libc 決定的話各平台走法不同
int Big_Small(const void* a, const void* b) {
    Move *moveA = (Move *)a;
    Move *moveB = (Move *)b;
    if (moveB->score != moveA->score) return moveB->score - moveA->score;
    if (moveA->y != moveB->y) return moveA->y - moveB->y;
    return moveA->x - moveB->x;
}

// 快速處理勝局/敗局：自己有成五點就下，否則擋對手的成五點
// 只能在 fastBoard 有效時呼叫
// 同一方有多個時取 x 較小者，再取 y 較小者
int endGame(int board[BOARD_MAX][BOARD_MAX], int *bestX, int *bestY, int currentPlayer) {
    uint8_t cells[FB_CELLS];
    for (int counter = 0; counter < 2; counter++) {
        int player = (counter == 0) ? currentPlayer : 3 - currentPlayer;
        int n = fbListCells(&fastBoard, player - 1, FB_FIVE, FB_FIVE, cells);
        bool found = false;
        for (int i = 0; i < n; i++) {
            int x = cells[i] % BOARD_MAX, y = cells[i] / BOARD_MAX;
            if (found && (x > *bestX || (x == *bestX && y > *bestY))) continue;
            // 實際落子的是 currentPlayer，黑棋禁手點不能下
            if (currentPlayer == 1 && judgeMove(board, x, y, 1) < 1) continue;
            *bestX = x;
            *bestY = y;
            found = true;
        }
        if (found) return 1;
    }
    return 0;
}

// 啓發式函數Heuristic Function：快速評估落點，產生未排序的候選
// 只能在 fastBoard 有效時呼叫
void genMoves(int board[BOARD_MAX][BOARD_MAX], Move* moves, int *count, int minX, int maxX, int minY, int maxY, int player) {
    *count = 0;

    // 統計當前AI和玩家的棋形數
    int my_now[16] = {0}, op_now[16] = {0};
    checkNow(board, minX, maxX, minY, maxY, player, my_now);
    checkNow(board, minX, maxX, minY, maxY, 3 - player, op_now);

    // 最高優先級：檢查是否有立即獲勝的棋路
    int bestX = -1, bestY = -1;
    if (endGame(board, &bestX, &bestY, player)) {
        moves[(*count)++] = (Move){bestX, bestY, 9999999};
        return;
    }

    // 策略：條件+分數+檢查對象
    // [0:0, 1:0, 2:活二，3:活三，4:活四，5:五連，6:眠二，7:純衝四眠三，8:衝四，
    //  9:跳活三，10:跳活四，11:偏活跳三，12:跳四，13:偏活三，14:純衝四跳三，15:長連]
    // 優先級：五連>活四>跳活四>衝四=活三>跳四>....
    // 3/9/11/13 都能成活四（RIF 的 Three），威脅同級，防守/進攻觸發條件必須一併涵蓋
    // 曾經漏掉 11：只認 3/9 讓兩端仍開放的跳三（見 loss-analysis-jump-three-gap.md）
    // 從未進入候選列表，AI 因此漏防、輸掉一局
    struct {
        bool condition;
        int score;
        int check_player;
    } strategy_moves[] = {
        // 次優先級：對手已有兩個三連綫/23連綫，且自己沒有活三以上的連綫（防守)
        {
            op_now[2] > 0 && (op_now[3]+op_now[7]+op_now[9]+op_now[11]+op_now[13]+op_now[14])/3 >= 1,
            99999,
            3 - player  // 檢查對手
        },

        // 第三優先級：若自己已經有活三/跳活三/偏活三/偏活跳三必勝了,且對手沒有活三以上的連綫（進攻）
        {
            (my_now[3] > 0 || my_now[9] > 0 || my_now[13] > 0 || my_now[11] > 0) &&
            op_now[4] == 0 && op_now[8] == 0 && op_now[10] == 0,
            100000,
            player  // 檢查自己
        },

        // 第四優先級：對手已有活三/跳活三/偏活三/偏活跳三，且自己沒有活三以上的連綫（防守）
        {
            (op_now[3] > 0 || op_now[9] > 0 || op_now[13] > 0 || op_now[11] > 0) &&
            my_now[3] == 0 && my_now[4] == 0 && my_now[8] == 0 && my_now[10] == 0,
            88888,
            3 - player  // 檢查對手
        },
        // 第五優先級：無腦衝四（純衝四眠三/跳三只能推進到衝四，主動推進不虧）
        {
            my_now[7]>0 || my_now[14]>0,
            66666,
            player      // 檢查自己
        }
    };

    // 遍历每种策略；四種策略都要求該點能成四，只需看成四以上的類別
    uint8_t cells[FB_CELLS];
    for (int strategy = 0; strategy < 4; strategy++) {
        // 跳过不符合条件的策略
        if (!strategy_moves[strategy].condition) continue;

        // 遍历該方的成四点，寻找符合策略的走法
        int checked = strategy_moves[strategy].check_player;
        int n = fbListCells(&fastBoard, checked - 1, FB_FIVE, FB_FOUR, cells);
        for (int i = 0; i < n; i++) {
            int x = cells[i] % BOARD_MAX, y = cells[i] / BOARD_MAX;

            // 检查位置的棋型
            int line[16] = {0};
            checkLine(board, x, y, checked, line);

            bool valid_move = false;
            switch (strategy) {
                // 防御多重威胁线
                case 0:
                    valid_move = (line[3] + line[7] + line[9] + line[11] + line[13] + line[14]) >= 1 &&
                               (line[4] + line[8] + line[10] + line[12]) >= 1;
                    break;
                // 主动创建活四
                case 1:
                    valid_move = line[4] >= 1;
                    break;
                // 防御对手活四
                case 2:
                    valid_move = line[4] >= 1 || line[10] >= 1;
                    break;
                // 主动创建衝四
                case 3:
                    valid_move = line[8] >= 1 || line[10] >= 1 || line[12] >= 1;
                    break;
            }
            if (!valid_move) continue;
            if (player == 1 && judgeMove(board, x, y, player) < 1) continue;
            moves[(*count)++] = (Move){x, y, strategy_moves[strategy].score};
        }
    }
    // 已知限制：策略走法超過 4 個時跳過通用評估，一般著法根本沒生成
    // 截斷延伸只救得回已生成的強制手
    if (*count > 4) return;
    // 若無適用策略：通用走法评估
    *count += fbGenMoves(&fastBoard, player, moves + *count);

    // 保底：0 分孤立點不列入通用候選，仍需回傳合法點
    if (*count == 0) {
        for (int x = minX; x <= maxX && *count == 0; x++) {
            for (int y = minY; y <= maxY; y++) {
                if (!isCandidateLegal(board, x, y, player)) continue;
                moves[(*count)++] = (Move){x, y, 0};
                break;
            }
        }
    }
    // 仍為 0 表示搜索框內真的無合法點，findBestMove 會留下 -1 哨兵
}

// 與 Big_Small 同序的整數鍵，大者在前；單一整數比較比逐欄比較快
static inline long long orderKey(const Move *m) {
    return (long long)m->score * (BOARD_MAX * BOARD_MAX) - (m->y * BOARD_MAX + m->x);
}

/* 返回值：會被搜索的候選數，這些候選已排在 moves 最前面，其餘順序不定 */
int selectTopMoves(Move *moves, int count, int topN, int firstX, int firstY) {
    int n = 0;
    // 指定手不受截斷限制；同一點可能重複出現，取分數最高的那筆
    int first = -1;
    for (int i = 0; i < count; i++) {
        if (moves[i].x != firstX || moves[i].y != firstY) continue;
        if (first < 0 || moves[i].score > moves[first].score) first = i;
    }
    if (first >= 0) {
        Move m = moves[first];
        moves[first] = moves[0];
        moves[0] = m;
        n = 1;
    }
    for (; n < count; n++) {
        int best = n;
        long long bestKey = orderKey(&moves[n]);
        for (int i = n + 1; i < count; i++) {
            long long key = orderKey(&moves[i]);
            if (key > bestKey) {
                bestKey = key;
                best = i;
            }
        }
        // 截斷保險：強制著法（成四/擋四等級）不受 topN 限制
        if (n >= topN && moves[best].score < FORCING_SCORE) break;
        Move m = moves[best];
        moves[best] = moves[n];
        moves[n] = m;
    }
    return n;
}

// 完整排序版，供檢查全部候選，自己重建 fastBoard
// 搜索改用 selectTopMoves
void sortMoves(int board[BOARD_MAX][BOARD_MAX], Move* moves, int *count, int minX, int maxX, int minY, int maxY, int player) {
    rebuildBoardState(board);
    idxValid = true;
    genMoves(board, moves, count, minX, maxX, minY, maxY, player);
    idxValid = false;
    qsort(moves, *count, sizeof(Move), Big_Small);
}
