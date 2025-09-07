#src/barcode_scanner.py
import cv2
import numpy as np
from pyzbar.pyzbar import decode

class BarcodeScanner:
    """Handles barcode scanning operations"""
    
    def __init__(self, config_manager):
        """Initialize with configuration manager"""
        self.config_manager = config_manager
        self.barcode_config = config_manager.get_barcode_config()
    
    def scan_barcode_with_rotation(self, image):
        """
        Scan image for barcodes, rotating at incremental angles if initial scan fails.
        
        Args:
            image: Input image (numpy array)
        
        Returns:
            Tuple of (decoded data, barcode type, polygon points) or (None, None, None)
        """
        barcode_length = self.barcode_config["length"]
        max_angle = self.barcode_config["max_rotation_angle"]
        step = self.barcode_config["rotation_step"]
        
        # Try initial scan without rotation
        barcodes = decode(image)
        if barcodes:
            if len(barcodes[0].data.decode('utf-8')) >= barcode_length:
                return (barcodes[0].data.decode('utf-8')[-barcode_length:], 
                        barcodes[0].type, 
                        barcodes[0].polygon)
        
        # Get image dimensions for rotation
        height, width = image.shape[:2]
        center = (width // 2, height // 2)
        
        # Try rotating at incremental angles
        for angle in range(-max_angle, max_angle + 1, step):
            if angle == 0:  # Skip 0 as we already tried
                continue
                
            # Get rotation matrix
            rotation_matrix = cv2.getRotationMatrix2D(center, angle, 1.0)
            
            # Apply rotation
            rotated = cv2.warpAffine(image, rotation_matrix, (width, height), 
                                    flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT)
            
            # Scan rotated image
            barcodes = decode(rotated)
            if barcodes:
                if len(barcodes[0].data.decode('utf-8')) >= barcode_length:
                    return (barcodes[0].data.decode('utf-8')[-barcode_length:], 
                            barcodes[0].type, 
                            barcodes[0].polygon)
        
        return None, None, None
    
    def scan_barcode(self, image):
        """
        Simplified barcode scanner without rotation.
        
        Args:
            image: Input image (numpy array)
            
        Returns:
            Tuple of (decoded data, barcode type) or (None, None)
        """
        barcodes = decode(image)
        if barcodes:
            return barcodes[0].data.decode('utf-8'), barcodes[0].type
        return None, None
        
    def scan_barcode_with_preprocessing(self, image):
        """
        Attempt to scan a barcode using various preprocessing techniques.
        
        Args:
            image: Input image (numpy array)
        
        Returns:
            Tuple of (decoded data, barcode type, polygon points) or (None, None, None)
        """
        barcode_length = self.barcode_config["length"]
        max_angle = self.barcode_config["max_rotation_angle"]
        step = self.barcode_config["rotation_step"]
        
        # Step 1: Try original image
        barcodes = decode(image)
        if barcodes and len(barcodes[0].data.decode('utf-8')) >= barcode_length:
            return (barcodes[0].data.decode('utf-8')[-barcode_length:], 
                    barcodes[0].type, 
                    barcodes[0].polygon)
        
        # Step 2: Try with different preprocessing methods
        preprocessing_methods = [
            # Original rotation method
            lambda img: self._try_rotations(img, max_angle, step),
            
            # Increase contrast
            lambda img: self._try_with_contrast(img, alpha=1.5, beta=10),
            
            # Gaussian blur to reduce noise
            lambda img: self._try_with_blur(img, kernel_size=5),
            
            # Adaptive thresholding 
            lambda img: self._try_with_adaptive_threshold(img),
            
            # Edge enhancement
            lambda img: self._try_with_edge_enhancement(img),
            
            # Sharpening
            lambda img: self._try_with_sharpening(img),
            
            # Dilation 
            lambda img: self._try_with_morphology(img, cv2.MORPH_DILATE),
            
            # Erosion
            lambda img: self._try_with_morphology(img, cv2.MORPH_ERODE)
        ]
        
        # Try each preprocessing method
        for preprocess in preprocessing_methods:
            result = preprocess(image)
            if result[0]:
                return result
        
        # If all methods fail, return None
        return None, None, None

    def draw_barcode(self, image, data, points):
        """
        Draw barcode data and boundary on image.
        
        Args:
            image: Input image (numpy array)
            data: Decoded barcode data
            points: Polygon points of barcode boundary
            
        Returns:
            Image with barcode highlighted
        """
        if points is None:
            return image
            
        # Convert points to numpy array for drawing
        points = np.array([list(point) for point in points])
        
        # Draw boundary
        cv2.polylines(image, [points], True, (0, 255, 0), 2)
        
        # Draw data
        x = points[0][0]
        y = points[0][1]
        font = cv2.FONT_HERSHEY_SIMPLEX
        cv2.putText(image, data, (x, y - 10), font, 0.5, (0, 255, 0), 2)
        
        return image
        
    def _try_rotations(self, image, max_angle, step):
        """Try to detect barcode with rotations"""
        barcode_length = self.barcode_config["length"]
        height, width = image.shape[:2]
        center = (width // 2, height // 2)
        
        # Try rotating at incremental angles
        for angle in range(-max_angle, max_angle + 1, step):
            if angle == 0:  # Skip 0 as we already tried
                continue
                
            # Get rotation matrix
            rotation_matrix = cv2.getRotationMatrix2D(center, angle, 1.0)
            
            # Apply rotation
            rotated = cv2.warpAffine(image, rotation_matrix, (width, height), 
                                    flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT)
            
            # Scan rotated image
            barcodes = decode(rotated)
            if barcodes:
                if len(barcodes[0].data.decode('utf-8')) >= barcode_length:
                    return (barcodes[0].data.decode('utf-8')[-barcode_length:], 
                            barcodes[0].type, 
                            barcodes[0].polygon)
        
        return None, None, None

    def _try_with_contrast(self, image, alpha=1.5, beta=10):
        """Try with increased contrast"""
        barcode_length = self.barcode_config["length"]
        enhanced = cv2.convertScaleAbs(image, alpha=alpha, beta=beta)
        barcodes = decode(enhanced)
        if barcodes:
            if len(barcodes[0].data.decode('utf-8')) >= barcode_length:
                return (barcodes[0].data.decode('utf-8')[-barcode_length:], 
                        barcodes[0].type, 
                        barcodes[0].polygon)
        return None, None, None

    def _try_with_blur(self, image, kernel_size=5):
        """Try with Gaussian blur to reduce noise"""
        barcode_length = self.barcode_config["length"]
        blurred = cv2.GaussianBlur(image, (kernel_size, kernel_size), 0)
        barcodes = decode(blurred)
        if barcodes:
            if len(barcodes[0].data.decode('utf-8')) >= barcode_length:
                return (barcodes[0].data.decode('utf-8')[-barcode_length:], 
                        barcodes[0].type, 
                        barcodes[0].polygon)
        return None, None, None

    def _try_with_adaptive_threshold(self, image):
        """Try with adaptive thresholding"""
        barcode_length = self.barcode_config["length"]
        # Ensure image is grayscale
        if len(image.shape) > 2:
            gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
        else:
            gray = image
        
        # Apply adaptive threshold
        thresh = cv2.adaptiveThreshold(gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, 
                                    cv2.THRESH_BINARY, 11, 2)
        barcodes = decode(thresh)
        if barcodes:
            if len(barcodes[0].data.decode('utf-8')) >= barcode_length:
                return (barcodes[0].data.decode('utf-8')[-barcode_length:], 
                        barcodes[0].type, 
                        barcodes[0].polygon)
        return None, None, None
    
    def _try_with_edge_enhancement(self, image):
        """Try with edge enhancement"""
        barcode_length = self.barcode_config["length"]
        # Ensure image is grayscale
        if len(image.shape) > 2:
            gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
        else:
            gray = image
        # Apply Canny edge detection
        edges = cv2.Canny(gray, 100, 200)
        # Dilate edges to make barcode more visible
        kernel = np.ones((3, 3), np.uint8)
        dilated = cv2.dilate(edges, kernel, iterations=1)
        
        barcodes = decode(dilated)
        if barcodes:
            if len(barcodes[0].data.decode('utf-8')) >= barcode_length:
                return (barcodes[0].data.decode('utf-8')[-barcode_length:], 
                        barcodes[0].type, 
                        barcodes[0].polygon)
        return None, None, None

    def _try_with_sharpening(self, image):
        """Try with image sharpening"""
        barcode_length = self.barcode_config["length"]
        kernel = np.array([[-1,-1,-1], [-1,9,-1], [-1,-1,-1]])
        sharpened = cv2.filter2D(image, -1, kernel)
        
        barcodes = decode(sharpened)
        if barcodes:
            if len(barcodes[0].data.decode('utf-8')) >= barcode_length:
                return (barcodes[0].data.decode('utf-8')[-barcode_length:], 
                        barcodes[0].type, 
                        barcodes[0].polygon)
        return None, None, None

    def _try_with_morphology(self, image, morph_type):
        """Try with morphological operations"""
        barcode_length = self.barcode_config["length"]
        # Ensure image is grayscale
        if len(image.shape) > 2:
            gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
        else:
            gray = image
        
        # Apply threshold
        _, binary = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY+cv2.THRESH_OTSU)
        
        # Apply morphological operation
        kernel = np.ones((3, 3), np.uint8)
        processed = cv2.morphologyEx(binary, morph_type, kernel, iterations=1)
        
        barcodes = decode(processed)
        if barcodes:
            if len(barcodes[0].data.decode('utf-8')) >= barcode_length:
                return (barcodes[0].data.decode('utf-8')[-barcode_length:], 
                        barcodes[0].type, 
                        barcodes[0].polygon)
        return None, None, None