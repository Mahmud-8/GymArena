package com.gymarena.scoring;

import java.util.Comparator;
import java.util.List;
import java.util.Objects;

/** Control class for the shared leaderboard (FR-16.5, FR-16.6). */
public class LeaderboardManager {

    private final IScoringStore store;

    public LeaderboardManager(IScoringStore store) {
        this.store = Objects.requireNonNull(store);
    }

    /** A newly registered kiosk member gets exactly one entry with zero points (FR-16.5). */
    public LeaderboardEntry onMemberRegistered(String memberId) {
        return store.findEntry(memberId).orElseGet(() -> {
            LeaderboardEntry entry = LeaderboardEntry.initial(memberId);
            store.saveEntry(entry);
            return entry;
        });
    }

    /** Entries ordered by points from highest to lowest, ties by member id (FR-16.6). */
    public List<LeaderboardEntry> standings() {
        return store.findAllEntries().stream()
                .sorted(Comparator.comparingInt(LeaderboardEntry::getPoints).reversed()
                        .thenComparing(LeaderboardEntry::getMemberId))
                .toList();
    }
}
