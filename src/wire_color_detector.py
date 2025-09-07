# src/wire_color_detector.py
import cv2
import numpy as np
import os
import time
import logging
from ultralytics import YOLO
from pathlib import Path

class WireColorDetector:
    """Wire color detection system using YOLO model"""
    
    def __init__(self, model_path="best.pt", confidence_threshold=0.45):
        """
        Initialize wire color detector
        
        Args:
            model_path: Path to YOLO model file
            confidence_threshold: Minimum confidence for detection
        """
        self.logger = logging.getLogger(self.__class__.__name__)
        self.confidence_threshold = confidence_threshold
        
        # Load YOLO model
        self.model = self._load_model(model_path)
        
        # Define wire colors (Red, Yellow, Gray, Purple)
        self.wire_colors = {
            "red": {
                "name": "แดง",
                "hsv_ranges": [
                    # Red color ranges (handles both ends of HSV hue spectrum)
                    {"h": [0, 10], "s": [100, 255], "v": [50, 255]},
                    {"h": [170, 180], "s": [100, 255], "v": [50, 255]}
                ],
                "bgr_color": (0, 0, 255),
                "display_color": (0, 0, 255)
            },
            "yellow": {
                "name": "เหลือง", 
                "hsv_ranges": [
                    {"h": [20, 35], "s": [100, 255], "v": [50, 255]}
                ],
                "bgr_color": (0, 255, 255),
                "display_color": (0, 255, 255)
            },
            "gray": {
                "name": "เทา",
                "hsv_ranges": [
                    {"h": [0, 180], "s": [0, 50], "v": [50, 200]}
                ],
                "bgr_color": (128, 128, 128),
                "display_color": (128, 128, 128)
            },
            "purple": {
                "name": "ม่วง",
                "hsv_ranges": [
                    {"h": [130, 160], "s": [100, 255], "v": [50, 255]}
                ],
                "bgr_color": (255, 0, 255),
                "display_color": (255, 0, 255)
            }
        }
        
        # Detection results storage
        self.detection_history = []
        self.max_history = 10
        
    def _load_model(self, model_path):
        """Load YOLO model from file"""
        try:
            if os.path.exists(model_path):
                self.logger.info(f"Loading YOLO model from {model_path}")
                return YOLO(model_path)
            else:
                self.logger.error(f"Model file not found: {model_path}")
                return None
        except Exception as e:
            self.logger.error(f"Error loading model: {e}")
            return None
    
    def detect_wires(self, image):
        """
        Detect wires in image using YOLO model
        
        Args:
            image: Input image (BGR format)
            
        Returns:
            List of detection results with bounding boxes and confidence scores
        """
        if self.model is None:
            self.logger.error("Model not loaded")
            return []
        
        try:
            # Define specific regions to crop (PCB1_wire and PCB2_wire)
            crop_regions = [
                (1458, 1357, 272, 155),  # PCB1_wire: (x, y, width, height)
                (3560, 1322, 272, 155)   # PCB2_wire: (x, y, width, height)
            ]
            
            detections = []
            original_shape = image.shape[:2]  # (height, width)
            
            for i, (crop_x, crop_y, crop_w, crop_h) in enumerate(crop_regions):
                # Ensure crop coordinates are within image bounds
                crop_x = max(0, min(crop_x, original_shape[1] - 1))
                crop_y = max(0, min(crop_y, original_shape[0] - 1))
                crop_w = min(crop_w, original_shape[1] - crop_x)
                crop_h = min(crop_h, original_shape[0] - crop_y)
                
                # Crop the specific region
                cropped_region = image[crop_y:crop_y+crop_h, crop_x:crop_x+crop_w]
                
                if cropped_region.size == 0:
                    continue
                
                # Resize cropped region to 240x240
                resized_region = cv2.resize(cropped_region, (240, 240))
                
                # Run YOLO detection on resized region
                results = self.model(resized_region, conf=self.confidence_threshold)
                
                for result in results:
                    boxes = result.boxes
                    if boxes is not None:
                        for box in boxes:
                            # Get bounding box coordinates from resized region
                            x1, y1, x2, y2 = box.xyxy[0].cpu().numpy()
                            confidence = float(box.conf[0].cpu().numpy())
                            class_id = int(box.cls[0].cpu().numpy())
                            
                            # Scale bounding box back to cropped region size
                            scale_x = crop_w / 240.0
                            scale_y = crop_h / 240.0
                            
                            # Convert to original image coordinates
                            orig_x1 = int(x1 * scale_x) + crop_x
                            orig_y1 = int(y1 * scale_y) + crop_y
                            orig_x2 = int(x2 * scale_x) + crop_x
                            orig_y2 = int(y2 * scale_y) + crop_y
                            
                            detection = {
                                "bbox": [orig_x1, orig_y1, orig_x2, orig_y2],
                                "confidence": confidence,
                                "class_id": class_id,
                                "color": None,
                                "color_name": None,
                                "region": f"PCB{i+1}_wire"
                            }
                            detections.append(detection)
            
            return detections
            
        except Exception as e:
            self.logger.error(f"Error in wire detection: {e}")
            return []
    
    def detect_wire_color(self, image, bbox):
        """
        Detect the color of a wire in the specified bounding box
        
        Args:
            image: Input image (BGR format)
            bbox: Bounding box [x1, y1, x2, y2]
            
        Returns:
            Tuple of (color_name, confidence_score, hsv_values)
        """
        x1, y1, x2, y2 = bbox
        
        # Ensure coordinates are within image bounds
        h, w = image.shape[:2]
        x1 = max(0, min(x1, w-1))
        y1 = max(0, min(y1, h-1))
        x2 = max(0, min(x2, w-1))
        y2 = max(0, min(y2, h-1))
        
        # Crop the wire region
        wire_region = image[y1:y2, x1:x2]
        
        if wire_region.size == 0:
            return "Unknown", 0.0, (0, 0, 0)
        
        # Convert to HSV for better color detection
        hsv_region = cv2.cvtColor(wire_region, cv2.COLOR_BGR2HSV)
        
        # Calculate average HSV values
        avg_hsv = np.mean(hsv_region, axis=(0, 1))
        h, s, v = int(avg_hsv[0]), int(avg_hsv[1]), int(avg_hsv[2])
        
        # Find the best matching color
        best_color = "Unknown"
        best_confidence = 0.0
        
        for color_key, color_info in self.wire_colors.items():
            confidence = self._calculate_color_confidence(h, s, v, color_info["hsv_ranges"])
            if confidence > best_confidence:
                best_confidence = confidence
                best_color = color_info["name"]
        
        return best_color, best_confidence, (h, s, v)
    
    def _calculate_color_confidence(self, h, s, v, hsv_ranges):
        """
        Calculate confidence score for a color match
        
        Args:
            h, s, v: HSV values
            hsv_ranges: List of HSV ranges for the color
            
        Returns:
            Confidence score (0.0 to 1.0)
        """
        max_confidence = 0.0
        
        for range_info in hsv_ranges:
            h_range = range_info["h"]
            s_range = range_info["s"]
            v_range = range_info["v"]
            
            # Check if HSV values fall within the range
            h_match = (h_range[0] <= h <= h_range[1])
            s_match = (s_range[0] <= s <= s_range[1])
            v_match = (v_range[0] <= v <= v_range[1])
            
            if h_match and s_match and v_match:
                # Calculate confidence based on how well the values fit
                h_confidence = 1.0 - (abs(h - (h_range[0] + h_range[1]) / 2) / (h_range[1] - h_range[0]))
                s_confidence = 1.0 - (abs(s - (s_range[0] + s_range[1]) / 2) / (s_range[1] - s_range[0]))
                v_confidence = 1.0 - (abs(v - (v_range[0] + v_range[1]) / 2) / (v_range[1] - v_range[0]))
                
                # Weight the confidence scores
                confidence = (h_confidence * 0.5 + s_confidence * 0.3 + v_confidence * 0.2)
                max_confidence = max(max_confidence, confidence)
        
        return max_confidence
    
    def process_image(self, image):
        """
        Complete wire detection and color analysis
        
        Args:
            image: Input image (BGR format)
            
        Returns:
            Dictionary with detection results and statistics
        """
        # Detect wires
        detections = self.detect_wires(image)
        
        # Analyze colors for each detection
        for detection in detections:
            color_name, color_confidence, hsv_values = self.detect_wire_color(
                image, detection["bbox"]
            )
            detection["color"] = color_name
            detection["color_confidence"] = color_confidence
            detection["hsv_values"] = hsv_values
        
        # Calculate statistics
        color_counts = {}
        for detection in detections:
            color = detection["color"]
            if color != "Unknown":
                color_counts[color] = color_counts.get(color, 0) + 1
        
        # Store in history
        result = {
            "timestamp": time.time(),
            "detections": detections,
            "color_counts": color_counts,
            "total_wires": len(detections),
            "detected_colors": list(color_counts.keys())
        }
        
        self.detection_history.append(result)
        if len(self.detection_history) > self.max_history:
            self.detection_history.pop(0)
        
        return result
    
    def draw_detections(self, image, detections):
        """
        Draw detection results on image
        
        Args:
            image: Input image
            detections: List of detection results
            
        Returns:
            Image with detection overlays
        """
        result_image = image.copy()
        
        for detection in detections:
            bbox = detection["bbox"]
            x1, y1, x2, y2 = bbox
            confidence = detection["confidence"]
            color_name = detection["color"]
            color_confidence = detection.get("color_confidence", 0.0)
            
            # Get display color
            display_color = (0, 255, 0)  # Default green
            for color_info in self.wire_colors.values():
                if color_info["name"] == color_name:
                    display_color = color_info["display_color"]
                    break
            
            # Draw bounding box
            cv2.rectangle(result_image, (x1, y1), (x2, y2), display_color, 2)
            
            # Draw labels
            label_text = f"{color_name} ({color_confidence:.2f})"
            label_size = cv2.getTextSize(label_text, cv2.FONT_HERSHEY_SIMPLEX, 0.6, 2)[0]
            
            # Draw label background
            cv2.rectangle(result_image, 
                         (x1, y1 - label_size[1] - 10), 
                         (x1 + label_size[0], y1), 
                         display_color, -1)
            
            # Draw label text
            cv2.putText(result_image, label_text, 
                       (x1, y1 - 5), 
                       cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 2)
        
        return result_image
    
    def get_detection_summary(self):
        """
        Get summary of recent detections
        
        Returns:
            Dictionary with detection statistics
        """
        if not self.detection_history:
            return {"message": "No detections available"}
        
        # Aggregate statistics from recent detections
        total_detections = sum(len(result["detections"]) for result in self.detection_history)
        all_colors = {}
        
        for result in self.detection_history:
            for color, count in result["color_counts"].items():
                all_colors[color] = all_colors.get(color, 0) + count
        
        return {
            "total_detections": total_detections,
            "color_distribution": all_colors,
            "recent_detections": len(self.detection_history),
            "most_common_color": max(all_colors.items(), key=lambda x: x[1])[0] if all_colors else "None"
        }
    
    def save_detection_image(self, image, detections, output_path="captures"):
        """
        Save detection results as image
        
        Args:
            image: Input image
            detections: Detection results
            output_path: Output directory
        """
        try:
            # Create output directory
            Path(output_path).mkdir(parents=True, exist_ok=True)
            
            # Draw detections
            result_image = self.draw_detections(image, detections)
            
            # Save image with timestamp
            timestamp = time.strftime("%Y%m%d_%H%M%S")
            filename = f"wire_detection_{timestamp}.jpg"
            filepath = os.path.join(output_path, filename)
            
            cv2.imwrite(filepath, result_image)
            self.logger.info(f"Detection image saved: {filepath}")
            
            return filepath
            
        except Exception as e:
            self.logger.error(f"Error saving detection image: {e}")
            return None
    
    def update_color_ranges(self, color_name, hsv_ranges):
        """
        Update HSV ranges for a specific color
        
        Args:
            color_name: Name of the color to update
            hsv_ranges: New HSV ranges
        """
        for color_key, color_info in self.wire_colors.items():
            if color_info["name"] == color_name:
                self.wire_colors[color_key]["hsv_ranges"] = hsv_ranges
                self.logger.info(f"Updated color ranges for {color_name}")
                return True
        
        self.logger.warning(f"Color {color_name} not found for update")
        return False
    
    def get_cropped_regions(self, image):
        """
        Get the cropped regions used for detection
        
        Args:
            image: Original input image
            
        Returns:
            List of cropped regions (240x240 each)
        """
        # Define specific regions to crop
        crop_regions = [
            (1458, 1357, 272, 155),  # PCB1_wire: (x, y, width, height)
            (3560, 1322, 272, 155)   # PCB2_wire: (x, y, width, height)
        ]
        
        cropped_images = []
        original_shape = image.shape[:2]
        
        for crop_x, crop_y, crop_w, crop_h in crop_regions:
            # Ensure crop coordinates are within image bounds
            crop_x = max(0, min(crop_x, original_shape[1] - 1))
            crop_y = max(0, min(crop_y, original_shape[0] - 1))
            crop_w = min(crop_w, original_shape[1] - crop_x)
            crop_h = min(crop_h, original_shape[0] - crop_y)
            
            # Crop the specific region
            cropped_region = image[crop_y:crop_y+crop_h, crop_x:crop_x+crop_w]
            
            if cropped_region.size > 0:
                # Resize to 240x240
                resized_region = cv2.resize(cropped_region, (240, 240))
                cropped_images.append(resized_region)
            else:
                # Create empty image if crop failed
                empty_image = np.zeros((240, 240, 3), dtype=np.uint8)
                cropped_images.append(empty_image)
        
        return cropped_images
    
    def get_resized_image(self, image):
        """
        Get the 240x240 resized image used for detection
        
        Args:
            image: Original input image
            
        Returns:
            Resized image (240x240)
        """
        return cv2.resize(image, (240, 240))
    
    def draw_detections_on_cropped(self, image, detections):
        """
        Draw detection results on the cropped regions
        
        Args:
            image: Original input image
            detections: List of detection results
            
        Returns:
            List of cropped images with detection overlays
        """
        # Define crop regions
        crop_regions = [
            (1458, 1357, 272, 155),  # PCB1_wire
            (3560, 1322, 272, 155)   # PCB2_wire
        ]
        
        cropped_images = []
        original_shape = image.shape[:2]
        
        for i, (crop_x, crop_y, crop_w, crop_h) in enumerate(crop_regions):
            # Ensure crop coordinates are within image bounds
            crop_x = max(0, min(crop_x, original_shape[1] - 1))
            crop_y = max(0, min(crop_y, original_shape[0] - 1))
            crop_w = min(crop_w, original_shape[1] - crop_x)
            crop_h = min(crop_h, original_shape[0] - crop_y)
            
            # Crop the specific region
            cropped_region = image[crop_y:crop_y+crop_h, crop_x:crop_x+crop_w]
            
            if cropped_region.size == 0:
                # Create empty image if crop failed
                resized_region = np.zeros((240, 240, 3), dtype=np.uint8)
            else:
                # Resize to 240x240
                resized_region = cv2.resize(cropped_region, (240, 240))
            
            # Draw detections for this region
            region_detections = [d for d in detections if d.get("region") == f"PCB{i+1}_wire"]
            
            for detection in region_detections:
                bbox = detection["bbox"]
                x1, y1, x2, y2 = bbox
                confidence = detection["confidence"]
                color_name = detection["color"]
                color_confidence = detection.get("color_confidence", 0.0)
                
                # Convert original coordinates to cropped region coordinates
                rel_x1 = x1 - crop_x
                rel_y1 = y1 - crop_y
                rel_x2 = x2 - crop_x
                rel_y2 = y2 - crop_y
                
                # Scale to 240x240
                scale_x = 240.0 / crop_w
                scale_y = 240.0 / crop_h
                
                scaled_x1 = int(rel_x1 * scale_x)
                scaled_y1 = int(rel_y1 * scale_y)
                scaled_x2 = int(rel_x2 * scale_x)
                scaled_y2 = int(rel_y2 * scale_y)
                
                # Ensure coordinates are within 240x240 bounds
                scaled_x1 = max(0, min(scaled_x1, 239))
                scaled_y1 = max(0, min(scaled_y1, 239))
                scaled_x2 = max(0, min(scaled_x2, 240))
                scaled_y2 = max(0, min(scaled_y2, 240))
                
                # Get display color
                display_color = (0, 255, 0)  # Default green
                for color_info in self.wire_colors.values():
                    if color_info["name"] == color_name:
                        display_color = color_info["display_color"]
                        break
                
                # Draw bounding box
                cv2.rectangle(resized_region, (scaled_x1, scaled_y1), (scaled_x2, scaled_y2), display_color, 2)
                
                # Draw labels
                label_text = f"{color_name} ({color_confidence:.2f})"
                label_size = cv2.getTextSize(label_text, cv2.FONT_HERSHEY_SIMPLEX, 0.5, 2)[0]
                
                # Draw label background
                cv2.rectangle(resized_region, 
                             (scaled_x1, scaled_y1 - label_size[1] - 8), 
                             (scaled_x1 + label_size[0], scaled_y1), 
                             display_color, -1)
                
                # Draw label text
                cv2.putText(resized_region, label_text, 
                           (scaled_x1, scaled_y1 - 3), 
                           cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 255, 255), 2)
            
            # Add region label
            cv2.putText(resized_region, f"PCB{i+1}_wire", (10, 30), 
                       cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 255, 255), 2)
            
            cropped_images.append(resized_region)
        
        return cropped_images
    
    def draw_detections_on_resized(self, image, detections):
        """
        Draw detection results on the 240x240 resized image
        
        Args:
            image: Original input image
            detections: List of detection results
            
        Returns:
            Resized image with detection overlays
        """
        # Resize image to 240x240
        resized_image = cv2.resize(image, (240, 240))
        
        for detection in detections:
            bbox = detection["bbox"]
            x1, y1, x2, y2 = bbox
            confidence = detection["confidence"]
            color_name = detection["color"]
            color_confidence = detection.get("color_confidence", 0.0)
            
            # Scale bounding box to 240x240
            original_shape = image.shape[:2]
            scale_x = 240.0 / original_shape[1]
            scale_y = 240.0 / original_shape[0]
            
            scaled_x1 = int(x1 * scale_x)
            scaled_y1 = int(y1 * scale_y)
            scaled_x2 = int(x2 * scale_x)
            scaled_y2 = int(y2 * scale_y)
            
            # Get display color
            display_color = (0, 255, 0)  # Default green
            for color_info in self.wire_colors.values():
                if color_info["name"] == color_name:
                    display_color = color_info["display_color"]
                    break
            
            # Draw bounding box
            cv2.rectangle(resized_image, (scaled_x1, scaled_y1), (scaled_x2, scaled_y2), display_color, 2)
            
            # Draw labels
            label_text = f"{color_name} ({color_confidence:.2f})"
            label_size = cv2.getTextSize(label_text, cv2.FONT_HERSHEY_SIMPLEX, 0.5, 2)[0]
            
            # Draw label background
            cv2.rectangle(resized_image, 
                         (scaled_x1, scaled_y1 - label_size[1] - 8), 
                         (scaled_x1 + label_size[0], scaled_y1), 
                         display_color, -1)
            
            # Draw label text
            cv2.putText(resized_image, label_text, 
                       (scaled_x1, scaled_y1 - 3), 
                       cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 255, 255), 2)
        
        return resized_image
