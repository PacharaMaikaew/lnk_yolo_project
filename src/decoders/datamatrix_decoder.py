# src/decoders/datamatrix_decoder.py
from typing import List
import numpy as np
import cv2
from pylibdmtx import pylibdmtx
from PIL import Image
from .interface import ICodeDecoder, DecodeResult



class DataMatrixDecoder(ICodeDecoder):
    """
    Decoder for DataMatrix codes using pylibdmtx.

    Implements ICodeDecoder.decode to extract all DataMatrix symbols
    from an image and return structured DecodeResult instances.
    """

    def __init__(self, timeout_ms: int = 300):
        """
        Args:
            timeout_ms: Maximum time in milliseconds to spend decoding.
        """
        self.timeout_ms = timeout_ms

    def decode(self, image: np.ndarray) -> List[DecodeResult]:
        """
        Decode all DataMatrix codes in the provided image.

        Args:
            image: A NumPy array representing the image (BGR color or grayscale).

        Returns:
            A list of DecodeResult objects. If none found, returns an empty list.
        """
        # Ensure grayscale
        if image.ndim == 3:
            gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
        else:
            gray = image
            
        decoded = pylibdmtx.decode(gray, timeout=self.timeout_ms)
        results: List[DecodeResult] = []
        for obj in decoded:
            # Extract bounding box
            box = obj.rect
            rect = (box.left, box.top, box.width, box.height)
            # Decode data bytes to string
            data = obj.data.decode('utf-8', errors='replace')
            results.append(DecodeResult(data=data, rect=rect, symbology='DataMatrix'))
        return results


__all__ = ['DataMatrixDecoder']

if __name__ == '__main__':
    from PIL import Image
    decoder = DataMatrixDecoder(5000)
    img_path = r'D:\dev\yolo_platform\src\cameras\mock.jpg'
    try:
        img = Image.open(img_path)
        img_array = np.array(img)
    except FileNotFoundError:
        print(f"Error: Image not found at {img_path}")
    except Exception as e:
        print(f"An error occurred: {e}")
    decoder.decode(img_array)