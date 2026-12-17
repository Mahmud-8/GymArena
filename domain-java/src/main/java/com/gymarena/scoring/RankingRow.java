package com.gymarena.scoring;

/** One line of a comparable leaderboard: position (ties share it), member and summed points. */
public record RankingRow(int position, String memberId, int points) {
}
