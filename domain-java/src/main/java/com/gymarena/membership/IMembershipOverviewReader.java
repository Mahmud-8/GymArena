package com.gymarena.membership;

import java.util.List;
import java.util.Optional;

/** Read port for the manager overview; realized by SqlMembershipStore (FR-03.3, FR-03.4). */
public interface IMembershipOverviewReader {
    List<Membership> findAllMemberships();

    Optional<RenewalRecord> latestRenewal(String memberId);
}
