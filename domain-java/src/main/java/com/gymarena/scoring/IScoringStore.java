package com.gymarena.scoring;

import java.util.List;
import java.util.Optional;

/** Persistence port realized by SqlScoringStore (processed_sessions, score_entries, member_scores). */
public interface IScoringStore {
    Optional<ScoreReceipt> findReceipt(String sessionId);

    Optional<LeaderboardEntry> findEntry(String memberId);

    void saveEntry(LeaderboardEntry entry);

    void saveReceipt(ScoreReceipt receipt, List<LeaderboardEntry> changedEntries);

    List<LeaderboardEntry> findAllEntries();
}
