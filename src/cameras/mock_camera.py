# src/cameras/mock_camera.py
import numpy as np
import inspect
import logging
import os
import cv2

from .camera_interface import CameraInterface

logger = logging.getLogger(__name__)

class MockCamera(CameraInterface):
    def __init__(self, mock_image_path=None):
        print("[Mock] Camera initialized")

        if mock_image_path:
            # user explicitly asked for this image
            path = mock_image_path
            frame = cv2.imread(path)
            if frame is None:
                raise FileNotFoundError(f"[Mock] could not load image at {path}")
            
        else:
            # use default mock.jpg next to this file
            path = os.path.join(os.path.dirname(__file__), "mock.jpg")
            frame = None
            try:
                frame = cv2.imread(path)
                if frame is None:
                    raise FileNotFoundError(f"no data in {path}")
            except Exception as e:
                print(f"[Mock] WARNING: default image problem ({e}), using black frame")
                frame = np.zeros((480, 640, 3), dtype=np.uint8)


        # ensure the frame is 640×480
        # h, w = frame.shape[:2]
        # if (h, w) != (480, 640):
        #     frame = cv2.resize(frame, (640, 480))

        self.mock_frame = frame

    def create_preview_configuration(self, **kwargs):
        print(f"[Mock] create_preview_configuration called with: {kwargs}")
        return {"mock_config": True}

    def configure(self, config):
        print(f"[Mock] configure called with: {config}")

    def set_controls(self, control):
        print(f"[Mock] set_controls called with: {control}")
        
    def start(self):
        print("[Mock] start called")

    def capture_array(self):
        logger.debug("[Mock] capture_array called by:", inspect.stack()[1].function)
        # return a copy so downstream mutations don't stick
        return self.mock_frame.copy()

    def stop(self):
        print("[Mock] stop called")