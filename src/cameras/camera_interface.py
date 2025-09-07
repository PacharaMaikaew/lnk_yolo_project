# src/cameras/camera_interface.py
from abc import ABC, abstractmethod

class CameraInterface(ABC):
    @abstractmethod
    def configure(self, config):
        pass

    @abstractmethod
    def create_preview_configuration(self, **kwargs):
        pass

    @abstractmethod
    def set_controls(self, control):
        pass

    @abstractmethod
    def start(self):
        pass

    @abstractmethod
    def capture_array(self):
        pass

    @abstractmethod
    def stop(self):
        pass