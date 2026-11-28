package com.gymarena.recognition;

/** Best enrolled member for a face sample, with the matcher confidence from 0 to 1. */
public record FaceMatch(String memberId, double confidence) {
}
