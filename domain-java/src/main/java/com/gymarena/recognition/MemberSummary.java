package com.gymarena.recognition;

/** Profile data returned by Member Management (IMemberProfile) for challenge access. */
public record MemberSummary(String memberId, String fullName, String memberCode) {
}
