package com.gymarena.recognition;

import java.util.Optional;

/** Narrow port to Member Management (IMemberProfile), realized by MemberProfileClient. */
public interface IMemberAccess {
    boolean exists(String memberId);

    Optional<MemberSummary> findById(String memberId);

    Optional<MemberSummary> findByCode(String memberCode);
}
