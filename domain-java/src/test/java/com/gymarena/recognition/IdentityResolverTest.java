package com.gymarena.recognition;

import static com.gymarena.recognition.RecognitionFixtures.*;
import static org.junit.jupiter.api.Assertions.*;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.Mockito.*;

import java.util.Optional;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.InOrder;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;

/** Scenario "Identify a returning member": mocks = camera, face matcher and member client. */
@ExtendWith(MockitoExtension.class)
class IdentityResolverTest {

    @Mock ICameraFrames camera;      // :CameraFrameClient
    @Mock IFaceMatcher matcher;      // :OpenCvFaceMatcher
    @Mock IMemberAccess members;     // :MemberProfileClient

    IdentityResolver resolver;

    @BeforeEach
    void setUp() {
        resolver = new IdentityResolver(camera, matcher, members, MIN_QUALITY, MIN_CONFIDENCE);
    }

    @Test
    @DisplayName("TC-FRC-07: a confident match suggests the profile (1.1 captureFace, 1.2 bestMatch); no profile read yet")
    void TC_FRC_07_confidentMatchSuggests() {
        when(camera.captureFace()).thenReturn(goodSample());
        when(matcher.bestMatch(goodSample())).thenReturn(Optional.of(new FaceMatch(MEMBER_ID, 0.93)));

        Identification id = resolver.suggest();

        assertEquals(Optional.of(MEMBER_ID), id.suggestedMemberId());
        assertFalse(id.memberCodeRequired());
        InOrder order = inOrder(camera, matcher);
        order.verify(camera).captureFace();
        order.verify(matcher).bestMatch(goodSample());
        verifyNoInteractions(members);
    }

    @Test
    @DisplayName("TC-FRC-08: a match below the confidence threshold asks for the member code")
    void TC_FRC_08_lowConfidenceUsesCode() {
        when(camera.captureFace()).thenReturn(goodSample());
        when(matcher.bestMatch(goodSample())).thenReturn(Optional.of(new FaceMatch(MEMBER_ID, 0.60)));

        Identification id = resolver.suggest();

        assertTrue(id.memberCodeRequired());
        assertTrue(id.suggestedMemberId().isEmpty());
    }

    @Test
    @DisplayName("TC-FRC-09: a low-quality frame asks for the member code without matching")
    void TC_FRC_09_lowQualityUsesCode() {
        when(camera.captureFace()).thenReturn(blurredSample());

        assertTrue(resolver.suggest().memberCodeRequired());
        verifyNoInteractions(matcher);
    }

    @Test
    @DisplayName("TC-FRC-10: no enrolled face matches: member code is required")
    void TC_FRC_10_noMatchUsesCode() {
        when(camera.captureFace()).thenReturn(goodSample());
        when(matcher.bestMatch(any())).thenReturn(Optional.empty());

        assertTrue(resolver.suggest().memberCodeRequired());
    }

    @Test
    @DisplayName("TC-FRC-11: the profile is retrieved after the member confirms (2.1 findById)")
    void TC_FRC_11_confirmRetrievesProfile() {
        when(members.findById(MEMBER_ID)).thenReturn(Optional.of(omar()));

        assertEquals(Optional.of(omar()), resolver.confirm(MEMBER_ID, true));
        verify(members).findById(MEMBER_ID);
    }

    @Test
    @DisplayName("TC-FRC-12: a rejected suggestion returns no profile")
    void TC_FRC_12_rejectedSuggestion() {
        assertTrue(resolver.confirm(MEMBER_ID, false).isEmpty());
        verifyNoInteractions(members);
    }

    @Test
    @DisplayName("TC-FRC-13: a valid member code retrieves the profile without staff (3.1 findByCode)")
    void TC_FRC_13_identifyByCode() {
        when(members.findByCode(CODE)).thenReturn(Optional.of(omar()));

        assertEquals(Optional.of(omar()), resolver.identifyByCode(" ga-7q4k "));
        verify(members).findByCode(CODE);
    }

    @Test
    @DisplayName("TC-FRC-14: an unknown or blank member code returns no profile")
    void TC_FRC_14_invalidCode() {
        when(members.findByCode("GA-0000")).thenReturn(Optional.empty());

        assertTrue(resolver.identifyByCode("GA-0000").isEmpty());
        assertTrue(resolver.identifyByCode(" ").isEmpty());
        assertTrue(resolver.identifyByCode(null).isEmpty());
        verify(members, times(1)).findByCode(any());
    }
}
