"""
PCB Image Cropping and Processing Module
Handles cropping of PCB areas from full images only (no YOLO inference)
"""

import cv2
import numpy as np
import logging
import datetime
from typing import Dict, List, Tuple, Optional, Any

class PCBCropper:
    """Class for handling PCB area cropping and processing only"""
    
    def __init__(self, detector=None):
        """
        Initialize PCB Cropper
        Args:
            detector: YoloDetectionSystem instance (for coordination only)
        """
        self.detector = detector
        self.logger = logging.getLogger(self.__class__.__name__)
        
        # PCB crop coordinates (x, y, w, h)
        self.pcb_crop_coords = {
            'pcb1': (1458, 1357, 272, 155),  # PCB1 coordinates
            'pcb2': (3560, 1322, 272, 155)   # PCB2 coordinates
        }
        
        # Target resize dimensions
        self.target_size = (240, 240)

    def crop_pcb_area(self, full_image: np.ndarray, coords: Tuple[int, int, int, int]) -> Optional[np.ndarray]:
        """
        Crop PCB area from full image using specific coordinates
        Args:
            full_image: Full camera image (numpy array)
            coords: Crop coordinates (x, y, w, h)
        Returns:
            cropped_image: Cropped PCB area or None if error
        """
        try:
            x, y, w, h = coords
            
            # Validate image and coordinates
            if full_image is None or full_image.size == 0:
                raise ValueError("Invalid input image")
            
            img_height, img_width = full_image.shape[:2]
            
            # Adjust coordinates to be within image bounds
            x = max(0, min(x, img_width - 1))
            y = max(0, min(y, img_height - 1))
            w = min(w, img_width - x)
            h = min(h, img_height - y)
            
            if w <= 0 or h <= 0:
                raise ValueError(f"Invalid crop coordinates: x={x},y={y},w={w},h={h} for image size {img_width}x{img_height}")
            
            # Crop the image
            cropped = full_image[y:y+h, x:x+w]
            
            self.logger.debug(f"Successfully cropped area: Original: {full_image.shape} -> Cropped: {cropped.shape}")
            return cropped
            
        except Exception as e:
            self.logger.error(f"Error cropping PCB area: {e}")
            return None

    def crop_pcb_by_name(self, full_image: np.ndarray, pcb_name: str) -> Optional[np.ndarray]:
        """
        Crop PCB area by PCB name using predefined coordinates
        Args:
            full_image: Full camera image (numpy array)
            pcb_name: 'pcb1' or 'pcb2'
        Returns:
            cropped_image: Cropped PCB area or None if error
        """
        try:
            if pcb_name not in self.pcb_crop_coords:
                raise ValueError(f"Unknown PCB name: {pcb_name}")
            
            coords = self.pcb_crop_coords[pcb_name]
            return self.crop_pcb_area(full_image, coords)
            
        except Exception as e:
            self.logger.error(f"Error cropping {pcb_name}: {e}")
            return None

    def resize_image(self, image: np.ndarray, target_size: Optional[Tuple[int, int]] = None) -> Optional[np.ndarray]:
        """
        Resize image to target size
        Args:
            image: Image to resize
            target_size: Target size (width, height) or use default
        Returns:
            resized_image: Resized image or None if error
        """
        try:
            if image is None or image.size == 0:
                raise ValueError("Input image is None or empty")
            
            if target_size is None:
                target_size = self.target_size
            
            # Resize image
            resized = cv2.resize(image, target_size)
            
            self.logger.debug(f"Successfully resized image: {image.shape} -> {resized.shape}")
            return resized
            
        except Exception as e:
            self.logger.error(f"Error resizing image: {e}")
            return None

    def crop_and_resize_pcb(self, full_image: np.ndarray, coords: Tuple[int, int, int, int], 
                           target_size: Optional[Tuple[int, int]] = None) -> Tuple[Optional[np.ndarray], Optional[np.ndarray]]:
        """
        Crop and resize PCB area for inference
        Args:
            full_image: Full camera image (numpy array)
            coords: Crop coordinates (x, y, w, h)
            target_size: Target resize dimensions (default: 240x240)
        Returns:
            tuple: (original_crop, resized_crop) or (None, None) if error
        """
        try:
            # Step 1: Crop
            original_crop = self.crop_pcb_area(full_image, coords)
            if original_crop is None:
                return None, None
            
            # Step 2: Resize
            resized_crop = self.resize_image(original_crop, target_size)
            if resized_crop is None:
                return original_crop, None
            
            self.logger.info(f"Successfully processed PCB area: {full_image.shape} -> {original_crop.shape} -> {resized_crop.shape}")
            return original_crop, resized_crop
            
        except Exception as e:
            self.logger.error(f"Error processing PCB area: {e}")
            return None, None

    def crop_and_resize_pcb_by_name(self, full_image: np.ndarray, pcb_name: str, 
                                   target_size: Optional[Tuple[int, int]] = None) -> Tuple[Optional[np.ndarray], Optional[np.ndarray]]:
        """
        Crop and resize PCB by name
        Args:
            full_image: Full camera image (numpy array)
            pcb_name: 'pcb1' or 'pcb2'
            target_size: Target resize dimensions (default: 240x240)
        Returns:
            tuple: (original_crop, resized_crop) or (None, None) if error
        """
        try:
            if pcb_name not in self.pcb_crop_coords:
                raise ValueError(f"Unknown PCB name: {pcb_name}")
            
            coords = self.pcb_crop_coords[pcb_name]
            return self.crop_and_resize_pcb(full_image, coords, target_size)
            
        except Exception as e:
            self.logger.error(f"Error processing {pcb_name}: {e}")
            return None, None

    def extract_dual_pcb_areas(self, full_image: np.ndarray, 
                              crop_only: bool = False) -> Dict[str, Dict[str, Optional[np.ndarray]]]:
        """
        Extract both PCB areas from full image
        Args:
            full_image: Full camera image
            crop_only: If True, only crop without resizing
        Returns:
            dict: {'pcb1': {'original': img, 'resized': img}, 'pcb2': {...}}
        """
        result = {}
        
        for pcb_name in ['pcb1', 'pcb2']:
            try:
                if crop_only:
                    # Only crop
                    original_crop = self.crop_pcb_by_name(full_image, pcb_name)
                    result[pcb_name] = {
                        'original': original_crop,
                        'resized': None
                    }
                else:
                    # Crop and resize
                    original_crop, resized_crop = self.crop_and_resize_pcb_by_name(full_image, pcb_name)
                    result[pcb_name] = {
                        'original': original_crop,
                        'resized': resized_crop
                    }
                    
            except Exception as e:
                self.logger.error(f"Error extracting {pcb_name}: {e}")
                result[pcb_name] = {
                    'original': None,
                    'resized': None
                }
        
        return result

    def validate_coordinates(self, coords: Tuple[int, int, int, int], 
                           image_shape: Tuple[int, int]) -> Tuple[int, int, int, int]:
        """
        Validate and adjust coordinates to fit within image bounds
        Args:
            coords: Original coordinates (x, y, w, h)
            image_shape: Image shape (height, width)
        Returns:
            tuple: Adjusted coordinates (x, y, w, h)
        """
        try:
            x, y, w, h = coords
            img_height, img_width = image_shape[:2]
            
            # Adjust coordinates to be within image bounds
            x = max(0, min(x, img_width - 1))
            y = max(0, min(y, img_height - 1))
            w = min(w, img_width - x)
            h = min(h, img_height - y)
            
            # Ensure minimum dimensions
            w = max(1, w)
            h = max(1, h)
            
            return x, y, w, h
            
        except Exception as e:
            self.logger.error(f"Error validating coordinates: {e}")
            return coords

    # === Coordinate Management Methods ===
    
    def get_pcb_crop_coordinates(self, pcb_name: str) -> Optional[Tuple[int, int, int, int]]:
        """
        Get crop coordinates for specific PCB
        Args:
            pcb_name: 'pcb1' or 'pcb2'
        Returns:
            tuple: (x, y, w, h) or None if not found
        """
        return self.pcb_crop_coords.get(pcb_name)

    def set_pcb_crop_coordinates(self, pcb_name: str, coordinates: Tuple[int, int, int, int]):
        """
        Set crop coordinates for specific PCB
        Args:
            pcb_name: 'pcb1' or 'pcb2'
            coordinates: (x, y, w, h)
        """
        if pcb_name in ['pcb1', 'pcb2']:
            self.pcb_crop_coords[pcb_name] = coordinates
            self.logger.info(f"Updated {pcb_name} coordinates to {coordinates}")

    def get_all_crop_coordinates(self) -> Dict[str, Tuple[int, int, int, int]]:
        """
        Get all PCB crop coordinates
        Returns:
            dict: {'pcb1': (x,y,w,h), 'pcb2': (x,y,w,h)}
        """
        return self.pcb_crop_coords.copy()

    def update_target_size(self, width: int, height: int):
        """
        Update target resize dimensions
        Args:
            width: target width
            height: target height
        """
        self.target_size = (width, height)
        self.logger.info(f"Updated target size to {self.target_size}")

    def get_target_size(self) -> Tuple[int, int]:
        """
        Get current target resize dimensions
        Returns:
            tuple: (width, height)
        """
        return self.target_size

    # === Utility Methods ===

    def get_crop_info(self, pcb_name: str) -> Dict[str, Any]:
        """
        Get comprehensive crop information for a PCB
        Args:
            pcb_name: 'pcb1' or 'pcb2'
        Returns:
            dict: Crop information
        """
        coords = self.get_pcb_crop_coordinates(pcb_name)
        if coords is None:
            return {'error': f'Unknown PCB name: {pcb_name}'}
        
        x, y, w, h = coords
        return {
            'pcb_name': pcb_name,
            'coordinates': {
                'x': x,
                'y': y,
                'width': w,
                'height': h
            },
            'crop_area': w * h,
            'target_resize': self.target_size,
            'resize_area': self.target_size[0] * self.target_size[1]
        }

    def preview_crop_areas(self, full_image: np.ndarray) -> np.ndarray:
        """
        Create a preview image showing crop areas
        Args:
            full_image: Full camera image
        Returns:
            preview_image: Image with crop areas marked
        """
        try:
            preview = full_image.copy()
            
            for pcb_name, coords in self.pcb_crop_coords.items():
                x, y, w, h = coords
                
                # Draw rectangle for crop area
                color = (0, 255, 0) if pcb_name == 'pcb1' else (255, 0, 0)
                cv2.rectangle(preview, (x, y), (x + w, y + h), color, 3)
                
                # Add label
                cv2.putText(preview, pcb_name.upper(), (x, y - 10), 
                           cv2.FONT_HERSHEY_SIMPLEX, 1, color, 2)
                
                # Add size info
                cv2.putText(preview, f"{w}x{h}", (x, y + h + 25), 
                           cv2.FONT_HERSHEY_SIMPLEX, 0.7, color, 2)
            
            return preview
            
        except Exception as e:
            self.logger.error(f"Error creating crop preview: {e}")
            return full_image

    def calculate_crop_stats(self, full_image: np.ndarray) -> Dict[str, Any]:
        """
        Calculate statistics for crop operations
        Args:
            full_image: Full camera image
        Returns:
            dict: Crop statistics
        """
        try:
            img_height, img_width = full_image.shape[:2]
            total_image_area = img_width * img_height
            
            stats = {
                'full_image': {
                    'width': img_width,
                    'height': img_height,
                    'area': total_image_area
                },
                'pcb_areas': {},
                'target_resize': self.target_size
            }
            
            total_crop_area = 0
            for pcb_name, coords in self.pcb_crop_coords.items():
                x, y, w, h = coords
                crop_area = w * h
                total_crop_area += crop_area
                
                stats['pcb_areas'][pcb_name] = {
                    'coordinates': coords,
                    'area': crop_area,
                    'percentage': (crop_area / total_image_area) * 100
                }
            
            stats['summary'] = {
                'total_crop_area': total_crop_area,
                'crop_percentage': (total_crop_area / total_image_area) * 100,
                'unused_area': total_image_area - total_crop_area
            }
            
            return stats
            
        except Exception as e:
            self.logger.error(f"Error calculating crop stats: {e}")
            return {'error': str(e)}