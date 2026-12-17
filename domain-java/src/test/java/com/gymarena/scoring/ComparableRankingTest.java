package com.gymarena.scoring;

import static org.junit.jupiter.api.Assertions.*;
import static org.mockito.Mockito.*;

import java.util.List;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;

/** US-32 / GYM-44 "Show comparable rankings and manager summaries": mocks = result reader and scoring store. */
@ExtendWith(MockitoExtension.class)
class ComparableRankingTest {

    @Mock IApprovedResultReader reader;   // :SqlScoringStore (score_entries)
    @Mock IScoringStore store;            // :SqlScoringStore (member_scores)

    ComparableRanking ranking;

    static ApprovedResult result(String session, String member, String exercise, int level, int points,
                                 OutcomeStatus status, boolean ranked) {
        return new ApprovedResult(session, member, exercise, level, points, status, ranked);
    }

    static final List<ApprovedResult> RESULTS = List.of(
            result("SES-1", "MBR-0042", "SQUAT", 2, 10, OutcomeStatus.COMPLETED, true),
            result("SES-2", "MBR-0042", "SQUAT", 2, -3, OutcomeStatus.COMPLETED, true),
            result("SES-3", "MBR-0057", "SQUAT", 2, 7, OutcomeStatus.COMPLETED, true),
            result("SES-4", "MBR-0011", "SQUAT", 2, 7, OutcomeStatus.COMPLETED, true),
            result("SES-5", "MBR-0099", "SQUAT", 2, 4, OutcomeStatus.COMPLETED, true),
            result("SES-6", "MBR-0099", "SQUAT", 3, 50, OutcomeStatus.COMPLETED, true),          // other level
            result("SES-7", "MBR-0099", "JUMPING_JACK", 2, 50, OutcomeStatus.COMPLETED, true),   // other exercise
            result("SES-8", "MBR-0099", "SQUAT", 2, 30, OutcomeStatus.COMPLETED, false),         // practice
            result("SES-9", "MBR-0099", "SQUAT", 2, 30, OutcomeStatus.INCOMPLETE, true),         // incomplete
            result("SES-10", "MBR-0099", "SQUAT", 2, 30, OutcomeStatus.STOPPED, true));          // discomfort stop

    @BeforeEach
    void setUp() {
        ranking = new ComparableRanking(reader, new LeaderboardManager(store));
    }

    @Test
    @DisplayName("TC-SCR-19: AC-32.1 members are ranked within one exercise and level; equal points share a position")
    void TC_SCR_19_rankWithinExerciseAndLevel() {
        when(reader.findResults()).thenReturn(RESULTS);

        assertEquals(List.of(
                new RankingRow(1, "MBR-0011", 7),                       // 7
                new RankingRow(1, "MBR-0042", 7),                       // 10 - 3
                new RankingRow(1, "MBR-0057", 7),                       // 7
                new RankingRow(4, "MBR-0099", 4)), ranking.rank("SQUAT", 2));
        assertEquals(List.of(new RankingRow(1, "MBR-0099", 50)), ranking.rank("SQUAT", 3));
    }

    @Test
    @DisplayName("TC-SCR-20: AC-32.2 practice, incomplete and stopped attempts do not change the standings")
    void TC_SCR_20_uncountedAttemptsIgnored() {
        List<ApprovedResult> counted = RESULTS.subList(0, 7);
        when(reader.findResults()).thenReturn(counted).thenReturn(RESULTS);

        assertEquals(ranking.rank("SQUAT", 2), ranking.rank("SQUAT", 2));
        assertFalse(result("S", "M", "SQUAT", 1, 1, OutcomeStatus.COMPLETED, false).countsForRanking());
        assertTrue(ranking.rank("PLANK", 1).isEmpty());
    }

    @Test
    @DisplayName("TC-SCR-21: AC-32.3 an authorized manager sees approved participation and the current standings")
    void TC_SCR_21_managerSummary() {
        when(reader.findResults()).thenReturn(RESULTS);
        when(store.findAllEntries()).thenReturn(List.of(
                LeaderboardEntry.restore("MBR-0057", 7), LeaderboardEntry.restore("MBR-0099", 104)));

        ParticipationSummary summary = ranking.participation(true);

        assertEquals(List.of(
                new ParticipationSummary.MemberParticipation("MBR-0011", 1, 7),
                new ParticipationSummary.MemberParticipation("MBR-0042", 2, 7),
                new ParticipationSummary.MemberParticipation("MBR-0057", 1, 7),
                new ParticipationSummary.MemberParticipation("MBR-0099", 3, 104)), summary.members());
        assertEquals(List.of("MBR-0099", "MBR-0057"),
                summary.standings().stream().map(LeaderboardEntry::getMemberId).toList());
    }

    @Test
    @DisplayName("TC-SCR-22: AC-32.3 without manager access the overview is refused and nothing is read")
    void TC_SCR_22_unauthorizedManager() {
        assertThrows(IllegalStateException.class, () -> ranking.participation(false));
        verifyNoInteractions(reader, store);
        assertThrows(IllegalArgumentException.class,
                () -> result("S", "M", "SQUAT", 0, 1, OutcomeStatus.COMPLETED, true));
    }
}
