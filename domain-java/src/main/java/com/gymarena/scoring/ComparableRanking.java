package com.gymarena.scoring;

import java.util.ArrayList;
import java.util.Comparator;
import java.util.List;
import java.util.Map;
import java.util.Objects;
import java.util.TreeMap;
import java.util.stream.Collectors;

/**
 * Control class for "Show comparable rankings and manager summaries" (US-32 / GYM-44,
 * FR-16.2 to FR-16.4). Published ranking rule: within one exercise and level, members are ordered
 * by the points of their counted attempts, highest first; equal points share a position
 * (1, 1, 3) and are listed by member id.
 */
public class ComparableRanking {

    private final IApprovedResultReader results;
    private final LeaderboardManager leaderboard;

    public ComparableRanking(IApprovedResultReader results, LeaderboardManager leaderboard) {
        this.results = Objects.requireNonNull(results);
        this.leaderboard = Objects.requireNonNull(leaderboard);
    }

    /** AC-32.1, AC-32.2: standings for one exercise and level from counted attempts only. */
    public List<RankingRow> rank(String exercise, int level) {
        Objects.requireNonNull(exercise, "exercise");
        Map<String, Integer> totals = results.findResults().stream()
                .filter(ApprovedResult::countsForRanking)
                .filter(r -> r.exercise().equals(exercise) && r.level() == level)
                .collect(Collectors.groupingBy(ApprovedResult::memberId, TreeMap::new,
                        Collectors.summingInt(ApprovedResult::points)));
        List<Map.Entry<String, Integer>> ordered = totals.entrySet().stream()
                .sorted(Map.Entry.<String, Integer>comparingByValue(Comparator.reverseOrder())
                        .thenComparing(Map.Entry.comparingByKey()))
                .toList();
        List<RankingRow> rows = new ArrayList<>();
        for (int i = 0; i < ordered.size(); i++) {
            Map.Entry<String, Integer> e = ordered.get(i);
            int position = i > 0 && ordered.get(i - 1).getValue().equals(e.getValue())
                    ? rows.get(i - 1).position() : i + 1;
            rows.add(new RankingRow(position, e.getKey(), e.getValue()));
        }
        return rows;
    }

    /** AC-32.3: only an authorized manager sees the participation overview. */
    public ParticipationSummary participation(boolean managerAuthorized) {
        if (!managerAuthorized) {
            throw new IllegalStateException("The participation overview needs authorized manager access");
        }
        Map<String, List<ApprovedResult>> byMember = results.findResults().stream()
                .filter(ApprovedResult::countsForRanking)
                .collect(Collectors.groupingBy(ApprovedResult::memberId, TreeMap::new, Collectors.toList()));
        List<ParticipationSummary.MemberParticipation> members = byMember.entrySet().stream()
                .map(e -> new ParticipationSummary.MemberParticipation(e.getKey(), e.getValue().size(),
                        e.getValue().stream().mapToInt(ApprovedResult::points).sum()))
                .toList();
        return new ParticipationSummary(members, leaderboard.standings());
    }
}
