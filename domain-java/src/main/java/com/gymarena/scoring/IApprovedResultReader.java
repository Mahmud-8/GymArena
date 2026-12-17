package com.gymarena.scoring;

import java.util.List;

/** Read port over score_entries; realized by SqlScoringStore (FR-16.2 to FR-16.4). */
public interface IApprovedResultReader {
    List<ApprovedResult> findResults();
}
