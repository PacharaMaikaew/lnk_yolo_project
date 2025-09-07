# src/decoders/barcode_decoder.py
from typing import List, Optional, Tuple
import numpy as np
import cv2
from pyzbar.pyzbar import decode as zbar_decode

from .interface import ICodeDecoder, DecodeResult


class BarcodeDecoder(ICodeDecoder):
    """
    Decoder for 1D barcodes using pyzbar, with optional preprocessing and rotation.
    Implements ICodeDecoder.decode to extract barcode(s) and return structured DecodeResult(s).
    """

    def __init__(self, config_manager):
        """
        Args:
            config_manager: Provides barcode_config dict with keys:
                - length: minimum data length to accept
                - max_rotation_angle: max degrees to rotate
                - rotation_step: step degrees for rotation
        """
        cfg = config_manager.get_barcode_config()
        self.min_length: int = cfg.get("length", 0)
        self.max_angle: int = cfg.get("max_rotation_angle", 0)
        self.step: int = cfg.get("rotation_step", 0)

    def decode(self, image: np.ndarray) -> List[DecodeResult]:
        """
        Attempt to decode a barcode via several strategies.

        Args:
            image: A NumPy array (BGR or grayscale).

        Returns:
            List of DecodeResult; empty if none found.
        """
        # Define strategies in order
        methods = [
            self._scan_direct,
            self._scan_rotations,
            self._scan_contrast,
            self._scan_blur,
            self._scan_adaptive_threshold,
            self._scan_edge_enhancement,
            self._scan_sharpening,
            self._scan_dilation,
            self._scan_erosion,
        ]

        for method in methods:
            data, sym, pts = method(image)
            if data:
                rect = self._polygon_to_rect(pts)
                return [DecodeResult(data=data, rect=rect, symbology=sym)]
        return []

    def _scan_direct(self, image: np.ndarray) -> Tuple[Optional[str], Optional[str], Optional[List[Tuple[int, int]]]]:
        barcodes = zbar_decode(image)
        if barcodes:
            raw = barcodes[0].data.decode('utf-8')
            if len(raw) >= self.min_length:
                data = raw[-self.min_length:] if self.min_length else raw
                return data, barcodes[0].type, barcodes[0].polygon
        return None, None, None

    def _scan_rotations(self, image: np.ndarray) -> Tuple[Optional[str], Optional[str], Optional[List[Tuple[int, int]]]]:
        h, w = image.shape[:2]
        center = (w // 2, h // 2)
        for angle in range(-self.max_angle, self.max_angle + 1, self.step):
            if angle == 0:
                continue
            M = cv2.getRotationMatrix2D(center, angle, 1.0)
            rotated = cv2.warpAffine(image, M, (w, h), flags=cv2.INTER_LINEAR,
                                     borderMode=cv2.BORDER_CONSTANT)
            data, sym, pts = self._scan_direct(rotated)
            if data:
                return data, sym, pts
        return None, None, None

    def _scan_contrast(self, image: np.ndarray) -> Tuple[Optional[str], Optional[str], Optional[List[Tuple[int, int]]]]:
        enhanced = cv2.convertScaleAbs(image, alpha=1.5, beta=10)
        return self._scan_direct(enhanced)

    def _scan_blur(self, image: np.ndarray) -> Tuple[Optional[str], Optional[str], Optional[List[Tuple[int, int]]]]:
        blurred = cv2.GaussianBlur(image, (5, 5), 0)
        return self._scan_direct(blurred)

    def _scan_adaptive_threshold(self, image: np.ndarray) -> Tuple[Optional[str], Optional[str], Optional[List[Tuple[int, int]]]]:
        gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY) if image.ndim == 3 else image
        thresh = cv2.adaptiveThreshold(gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
                                       cv2.THRESH_BINARY, 11, 2)
        return self._scan_direct(thresh)

    def _scan_edge_enhancement(self, image: np.ndarray) -> Tuple[Optional[str], Optional[str], Optional[List[Tuple[int, int]]]]:
        gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY) if image.ndim == 3 else image
        edges = cv2.Canny(gray, 100, 200)
        kernel = np.ones((3, 3), np.uint8)
        dilated = cv2.dilate(edges, kernel, iterations=1)
        return self._scan_direct(dilated)

    def _scan_sharpening(self, image: np.ndarray) -> Tuple[Optional[str], Optional[str], Optional[List[Tuple[int, int]]]]:
        kernel = np.array([[-1, -1, -1], [-1, 9, -1], [-1, -1, -1]])
        sharpened = cv2.filter2D(image, -1, kernel)
        return self._scan_direct(sharpened)

    def _scan_dilation(self, image: np.ndarray) -> Tuple[Optional[str], Optional[str], Optional[List[Tuple[int, int]]]]:
        return self._scan_morphology(image, cv2.MORPH_DILATE)

    def _scan_erosion(self, image: np.ndarray) -> Tuple[Optional[str], Optional[str], Optional[List[Tuple[int, int]]]]:
        return self._scan_morphology(image, cv2.MORPH_ERODE)

    def _scan_morphology(self, image: np.ndarray, op: int) -> Tuple[Optional[str], Optional[str], Optional[List[Tuple[int, int]]]]:
        gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY) if image.ndim == 3 else image
        _, binary = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
        kernel = np.ones((3, 3), np.uint8)
        processed = cv2.morphologyEx(binary, op, kernel, iterations=1)
        return self._scan_direct(processed)

    @staticmethod
    def _polygon_to_rect(points: List[Tuple[int, int]]) -> Tuple[int, int, int, int]:
        """
        Convert a polygon (list of (x, y) points) to a bounding rectangle.
        """
        pts = np.array([pt for pt in points])
        x, y, w, h = cv2.boundingRect(pts)
        return x, y, w, h


__all__ = ['BarcodeDecoder']
