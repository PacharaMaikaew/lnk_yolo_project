# src/cameras/pi_camera.py
from picamera2 import Picamera2
from .camera_interface import CameraInterface

class PiCamera(CameraInterface):
    def __init__(self):
        self.cam = Picamera2()

    def create_preview_configuration(self, **kwargs):
        return self.cam.create_preview_configuration(**kwargs)

    def configure(self, config):
        self.cam.configure(config)

    def set_controls(self, control):
        self.cam.set_controls(control)

    def start(self):
        self.cam.start()

    def capture_array(self):
        return self.cam.capture_array()
    
    def stop(self):
        self.cam.stop()
