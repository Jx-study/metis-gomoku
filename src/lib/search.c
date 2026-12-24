#include <limits.h>
#include <string.h>
#include <stdbool.h>

#include "search.h"
#include "movegen.h"
#include "eval.h"
#include "zobrist.h"
#include "boardstate.h"
#include "vcf.h"
#include "lines.h"

#define ASPIRATION_WINDOW 2000        // 根節點窄窗的半寬
#define DECIDED_SCORE 9000000         // 絕對值不低於此值視為勝負已定，不是靜態評估
#define FUTILITY_BONUS 1000           // 深度 1 時，假設走子方再下一手至少增加的分數
#define LEAF_VCF_NODES 50             // 單次葉節點算殺的節點預算
#define VCF_WIN_SCORE DECIDED_SCORE   // 算殺必勝，低於實際連五的分數

static long long nodeLimit = 0;       // 0 表示不限
static long long searchNodes = 0;
static bool searchStopped = false;    // 設起後整棵搜索逐層退出，不再寫置換表
static int searchDepth = 0;

// 每層最近造成剪枝的兩個非強制手，新的在前；以距根節點的層數索引，-1 表示無記錄
static int killers[MAX_DEPTH + 2][2][2];
static int rootDepth = 0;             // 本輪迭代的根節點深度

void setNodeLimit(long long limit) { nodeLimit = limit > 0 ? limit : 0; }
long long getNodeLimit(void) { return nodeLimit; }
long long getSearchNodes(void) { return searchNodes; }
int getSearchDepth(void) { return searchDepth; }

// 把 killer 移到置換表手與強制手之後，只調整 moves[0..count) 的順序
static void promoteKillers(Move *moves, int count, int ply, int ttMoveX, int ttMoveY) {
    int pos = (moves[0].x == ttMoveX && moves[0].y == ttMoveY) ? 1 : 0;
    while (pos < count && moves[pos].score >= FORCING_SCORE) pos++;
    for (int k = 0; k < 2; k++) {
        for (int i = pos; i < count; i++) {
            if (moves[i].x != killers[ply][k][0] || moves[i].y != killers[ply][k][1]) continue;
            Move m = moves[i];
            memmove(&moves[pos + 1], &moves[pos], (i - pos) * sizeof(Move));
            moves[pos++] = m;
            break;
        }
    }
}

static void recordKiller(const Move *m, int ply) {
    if (m->score >= FORCING_SCORE) return;  // 強制手本來就排在前面
    if (killers[ply][0][0] == m->x && killers[ply][0][1] == m->y) return;
    memcpy(killers[ply][1], killers[ply][0], sizeof(killers[ply][0]));
    killers[ply][0][0] = m->x;
    killers[ply][0][1] = m->y;
}

// 行棋方是否有連續衝四強制勝，用掉的節點計入節點上限
static bool leafVcf(int board[BOARD_MAX][BOARD_MAX], int player, int minX, int maxX, int minY, int maxY, int *wx, int *wy) {
    // 沒有三或四就無從起算
    int now[16] = {0};
    checkNow(board, minX, maxX, minY, maxY, player, now);
    if (now[3] + now[4] + now[7] + now[8] + now[9] + now[10] + now[11] + now[12] + now[13] + now[14] == 0) return false;

    int budget = LEAF_VCF_NODES;
    if (nodeLimit > 0 && nodeLimit - searchNodes < budget) budget = (int)(nodeLimit - searchNodes);
    int used;
    bool found = vcfLeafWin(board, player, budget, minX, maxX, minY, maxY, wx, wy, &used);
    searchNodes += used;
    if (nodeLimit > 0 && searchNodes > nodeLimit) searchStopped = true;
    return found;
}

// Alpha Beta --> minimax函數
static int miniMax(int board[BOARD_MAX][BOARD_MAX], int depth, bool isMaximizing, int currentPlayer, int ai, int alpha, int beta, int minX, int maxX, int minY, int maxY) {
    // 超過上限就停止；中止路徑的回傳值不會被採用
    if (++searchNodes > nodeLimit && nodeLimit > 0) searchStopped = true;
    if (searchStopped) return 0;

    // 檢查是否達到搜索深度或遊戲結束
    int result = checkWin(board, minX, maxX, minY, maxY, currentPlayer);

    // 如果遊戲結束，添加深度獎勵（越早勝利分數越高）
    if (result != 0) {
        if (result == ai) {
            // AI 勝利：基礎分 + 深度獎勵（depth 越大表示越早勝利）
            return 10000000 + depth * 10000;
        } else {
            // AI 失敗：基礎懲罰 - 深度懲罰（depth 越大表示越晚失敗，懲罰較小）
            return -10000000 - depth * 10000;
        }
    }

    // 到達搜索深度限制，返回靜態評估分數
    if (depth == 0) {
        int score = evaluate(board, minX, maxX, minY, maxY, ai);
        // 算殺只會讓行棋方更好，靜態分已能剪枝就不必算
        int wx, wy;
        if ((isMaximizing ? score < beta : score > alpha) &&
            leafVcf(board, currentPlayer, minX, maxX, minY, maxY, &wx, &wy)) {
            return isMaximizing ? VCF_WIN_SCORE : -VCF_WIN_SCORE;
        }
        return score;
    }

    // 在置換表中查找當前棋盤狀態
    HashEntry* entry = lookupHashEntry(currentZobristKey);

    // 先複製 bestMove 到區域變數：遞迴的 always-replace 寫入
    // 可能覆蓋同一個 bucket，迴圈中不能再讀 entry 指標本身
    // (0,0) 是合法座標，判定用 >= 0 而非 > 0
    int ttMoveX = -1, ttMoveY = -1;
    if (entry != NULL && entry->bestX >= 0) {
        ttMoveX = entry->bestX;
        ttMoveY = entry->bestY;
    }

    // 如果在置換表中找到了當前狀態，並且存儲的深度大於等於當前深度
    if (entry != NULL && entry->depth >= depth) {
        if (entry->flag == 'E') {
            return entry->score;
        } else if (entry->flag == 'L' && entry->score > alpha) {
            // 如果是下界，更新 alpha 值
            alpha = entry->score;
        } else if (entry->flag == 'U' && entry->score < beta) {
            // 如果是上界，更新 beta 值
            beta = entry->score;
        }

        // Alpha-Beta 剪枝
        if (alpha >= beta) {
            return entry->score;
        }
    }

    // flag 必須對照實際搜索用的視窗：TT 命中會收窄 alpha/beta
    // 用收窄前的邊界會把上界誤存成 'E'，覆蓋更深的正確 entry
    int alphaOrig = alpha, betaOrig = beta;

    // Reverse futility：靜態評估加上一手的增益已越過邊界，不必生成候選
    if (depth == 1) {
        int staticScore = evaluate(board, minX, maxX, minY, maxY, ai);
        if (staticScore > -DECIDED_SCORE && staticScore < DECIDED_SCORE) {
            if (isMaximizing && beta != INT_MAX && staticScore + FUTILITY_BONUS >= beta) return staticScore + FUTILITY_BONUS;
            if (!isMaximizing && alpha != INT_MIN && staticScore - FUTILITY_BONUS <= alpha) return staticScore - FUTILITY_BONUS;
        }

        // 深度 0 的行棋方固定是同一色，這一層也算才涵蓋另一色
        int wx, wy;
        bool won = leafVcf(board, currentPlayer, minX, maxX, minY, maxY, &wx, &wy);
        if (searchStopped) return 0;
        if (won) {
            int score = VCF_WIN_SCORE + depth * 10000;  // 越早必勝分數越高
            if (!isMaximizing) score = -score;
            storeHashEntry(currentZobristKey, depth, score, 'E', wx, wy);
            return score;
        }
    }

    int bestScore = isMaximizing ? INT_MIN : INT_MAX;
    int moveCount = 0;
    Move moves[BOARD_MAX * BOARD_MAX];
    genMoves(board, moves, &moveCount, minX, maxX, minY, maxY, currentPlayer);
    if (moveCount == 0) return isMaximizing ? INT_MIN : INT_MAX;
    // PV-Move ordering：置換表的 bestMove 不受 depth 限制，優先搜索
    int count = selectTopMoves(moves, moveCount, 10, ttMoveX, ttMoveY);
    int ply = rootDepth - depth;
    promoteKillers(moves, count, ply, ttMoveX, ttMoveY);
    int bestMx = moves[0].x, bestMy = moves[0].y;
    for (int i = 0; i <count; i++) {
        int x = moves[i].x, y = moves[i].y;
        placeStone(board, x, y, currentPlayer);
        updateZobristKey(x, y, currentPlayer);// 更新雜湊值
        // 遞迴呼叫 miniMax，切換到對手回合
        // PVS：首個候選用完整視窗，其餘先以 null window 探測，落在視窗內才重搜
        int score;
        bool needFull = (i == 0);
        if (!needFull) {
            // 上一輪沒剪枝代表 alpha < beta，alpha+1 與 beta-1 不會溢位
            int lo = isMaximizing ? alpha : beta - 1;
            score = miniMax(board, depth - 1, !isMaximizing, 3 - currentPlayer, ai, lo, lo + 1, minX, maxX, minY, maxY);
            needFull = score > alpha && score < beta && !searchStopped;
        }
        if (needFull) score = miniMax(board, depth - 1, !isMaximizing, 3 - currentPlayer, ai, alpha, beta, minX, maxX, minY, maxY);
        if (isMaximizing) {
            if (score > bestScore) { bestScore = score; bestMx = x; bestMy = y; }
            // 更新 Alpha 值
            alpha = (bestScore > alpha) ? bestScore : alpha;
        }else {
            if (score < bestScore) { bestScore = score; bestMx = x; bestMy = y; }
            // 更新 Beta 值
            beta = (bestScore < beta) ? bestScore : beta;
        }
        // 撤銷移動
        removeStone(board, x, y);
        updateZobristKey(x, y, currentPlayer); // 還原雜湊值

        // 盤面與 key 已還原；子樹不完整，不可寫入置換表
        if (searchStopped) return 0;

        // Alpha-Beta 剪枝
        if (alpha >= beta) {
            recordKiller(&moves[i], ply);
            break;
        }
    }

    // 在返回分數之前，將結果存儲到置換表中
    char flag;
    if (bestScore <= alphaOrig) {
        flag = 'U';  // 上界 (fail-low)
    } else if (bestScore >= betaOrig) {
        flag = 'L';  // 下界 (fail-high)
    } else {
        flag = 'E';  // 精確值
    }
    storeHashEntry(currentZobristKey, depth, bestScore, flag, bestMx, bestMy);

    return bestScore;
}

// 找最佳落子（迭代加深：從深度 1 逐層加深，每層用上一層的最佳走法改善排序）
static void findBestMoveImpl(int board[BOARD_MAX][BOARD_MAX], int *bestX, int *bestY, int ai, int minX, int maxX, int minY, int maxY, int roundCounter) {
    static bool ttInitialized = false;
    if (!ttInitialized) {
        initTranspositionTable();
        ttInitialized = true;
    }
    // 每次搜索前以實際盤面重算，key 為絕對值，不依賴外部呼叫方逐手同步
    currentZobristKey = computeZobristKey(board);
    rebuildWindowIndex(board);
    rebuildNeighborCount(board);
    rebuildStoneList(board);
    int moveCount = 0;

    int maxDepth = MAX_DEPTH + (ai == 1 ? 1 : 0);
    if (roundCounter <=8 && maxDepth>6) maxDepth -=2;
    Move moves[BOARD_MAX * BOARD_MAX];
    genMoves(board, moves, &moveCount, minX, maxX, minY, maxY, ai);
    int count = selectTopMoves(moves, moveCount, 12, -1, -1);
    if (count == 0) return;
    *bestX = moves[0].x;
    *bestY = moves[0].y;

    // 算殺：找到強制勝就直接走，不必進主搜索
    // 擺在 genMoves 之後，成五/擋五已由 endGame 快速路徑處理
    int vx, vy;
    if (vcfFindWin(board, ai, minX, maxX, minY, maxY, &vx, &vy)) {
        *bestX = vx;
        *bestY = vy;
        return;
    }

    // 最後一個與 maxDepth 同奇偶的完成層：葉節點輪到誰下不同，分數不能互換
    int parityX = -1, parityY = -1, parityDepth = 0;
    int scores[MAX_DEPTH + 2];  // 各完成層的分數
    for (int d = 1; d <= maxDepth; d++) {
        rootDepth = d;
        // Aspiration：以同奇偶的前一層分數為中心開窄窗，勝負已定的分數不開
        int lo = INT_MIN, hi = INT_MAX;
        if (d > 2 && scores[d - 2] > -DECIDED_SCORE && scores[d - 2] < DECIDED_SCORE) {
            lo = scores[d - 2] - ASPIRATION_WINDOW;
            hi = scores[d - 2] + ASPIRATION_WINDOW;
        }
        int bestScore, bestIdx;
        while (true) {
            bestScore = INT_MIN;
            bestIdx = 0;
            int alpha = lo;
            for (int i = 0; i < count; i++) {
                int x = moves[i].x, y = moves[i].y;
                placeStone(board, x, y, ai);
                updateZobristKey(x,y,ai);
                // PVS：同 miniMax；子節點無合法走法時 alpha 會到 INT_MAX，此時不可再加 1
                int score;
                bool needFull = (i == 0 || alpha == INT_MAX);
                if (!needFull) {
                    score = miniMax(board, d-1, false, 3 - ai, ai, alpha, alpha + 1, minX, maxX, minY, maxY);
                    needFull = score > alpha && score < hi && !searchStopped;
                }
                if (needFull) score = miniMax(board, d-1, false, 3 - ai, ai, alpha, hi, minX, maxX, minY, maxY);
                updateZobristKey(x,y,ai);
                removeStone(board, x, y);
                if (searchStopped) break;

                //printf("d=%d %d(x:%d,y:%d)--->%d\n",d,score,x,y,moves[i].score);
                if (score > bestScore) {
                    bestScore = score;
                    bestIdx = i;
                }
                if (bestScore > alpha) alpha = bestScore;
                if (hi != INT_MAX && bestScore >= hi) break;
            }
            if (searchStopped) break;
            // 分數落在窗外只是界，放寬失敗的一側重搜
            if (lo != INT_MIN && bestScore <= lo) lo = INT_MIN;
            else if (hi != INT_MAX && bestScore >= hi) hi = INT_MAX;
            else break;
        }
        // 未完成的層整層丟棄
        if (searchStopped) break;
        scores[d] = bestScore;
        // 把本層最佳走法移到候選首位（其餘保持相對順序），供下一層優先搜索
        Move best = moves[bestIdx];
        memmove(&moves[1], &moves[0], bestIdx * sizeof(Move));
        moves[0] = best;
        *bestX = best.x;
        *bestY = best.y;
        searchDepth = d;
        if ((maxDepth - d) % 2 == 0) {
            parityX = best.x;
            parityY = best.y;
            parityDepth = d;
        }
        // 已找到必勝走法（含葉節點算殺），不需要再加深
        if (bestScore >= DECIDED_SCORE) break;
    }
    if (searchStopped && parityDepth > 0) {
        *bestX = parityX;
        *bestY = parityY;
        searchDepth = parityDepth;
    }
}

// 對外入口：只在這裡開關 idxValid，保證有效期不跨越回 Python 的邊界
// 用包裝函式而非在 Impl 每個 return 前設偽，改動內部提前返回時不會漏設
void findBestMove(int board[BOARD_MAX][BOARD_MAX], int *bestX, int *bestY, int ai, int minX, int maxX, int minY, int maxY, int roundCounter) {
    // 先寫哨兵，Impl 的提前返回路徑就不必各自負責寫回
    *bestX = -1;
    *bestY = -1;
    searchNodes = 0;
    searchStopped = false;
    searchDepth = 0;
    memset(killers, -1, sizeof(killers));
    idxValid = true;
    findBestMoveImpl(board, bestX, bestY, ai, minX, maxX, minY, maxY, roundCounter);
    idxValid = false;
}
