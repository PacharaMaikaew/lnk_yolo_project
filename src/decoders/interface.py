# src/decoders/interface.py
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import List, Tuple

import numpy as np


@dataclass(frozen=True)
class DecodeResult:
    """
    Represents a single decoded code from an image.

    Attributes:
        data: The decoded string content of the code.
        rect: A tuple (x, y, width, height) representing the bounding box of the detected code.
        symbology: The type of code (e.g. 'EAN13', 'QR', 'DataMatrix').
    """
    data: str
    rect: Tuple[int, int, int, int]
    symbology: str


class ICodeDecoder(ABC):
    """
    Interface for code decoder implementations (1D barcodes, QR codes, DataMatrix, etc.).

    Concrete decoders must implement the `decode` method to process an image and return
    a list of `DecodeResult` instances.
    """

    @abstractmethod
    def decode(self, image: np.ndarray) -> List[DecodeResult]:  # pragma: no cover
        """
        Decode all supported codes in the provided image.

        Args:
            image: A NumPy array representing the image (BGR or grayscale).

        Returns:
            A list of DecodeResult objects. If no codes are found, returns an empty list.
        """
        raise NotImplementedError("Decode method must be implemented by subclasses.")


__all__ = ["ICodeDecoder", "DecodeResult"]
