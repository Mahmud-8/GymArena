package com.gymarena.recognition;

/** Narrow port to the camera (ICameraFeed), realized by CameraFrameClient. */
public interface ICameraFrames {
    FaceSample captureFace();
}
