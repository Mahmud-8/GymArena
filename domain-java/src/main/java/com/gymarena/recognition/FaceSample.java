package com.gymarena.recognition;

import java.util.Objects;

/** Face template computed from a camera frame, with its image quality from 0 to 1. */
public record FaceSample(String template, double quality) {

    public FaceSample {
        Objects.requireNonNull(template, "template");
        if (quality < 0 || quality > 1) {
            throw new IllegalArgumentException("quality must be between 0 and 1");
        }
    }
}
