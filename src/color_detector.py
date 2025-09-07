#src/color_detector.py
import cv2
import numpy as np

class ColorDetector:
    """Handles color detection operations"""
    
    def __init__(self, config_manager):
        """Initialize with configuration manager"""
        self.config_manager = config_manager
    
    def detect_dominant_color(self, image, crop_coords):
        """
        Detects the dominant color in the cropped region of an image.
        
        Args:
            image: Input image (BGR format)
            crop_coords: Tuple (x, y, width, height) defining the crop area
        
        Returns:
            Tuple of (BGR color, HSV color, color name)
        """
        x, y, w, h = crop_coords
        # Check if crop coordinates are valid
        h_img, w_img = image.shape[:2]
        if x < 0 or y < 0 or x + w > w_img or y + h > h_img:
            # Adjust crop coordinates to fit within image
            x = max(0, min(x, w_img - 1))
            y = max(0, min(y, h_img - 1))
            w = min(w, w_img - x)
            h = min(h, h_img - y)
        
        # Crop the region
        cropped_area = image[y:y+h, x:x+w]  

        cv2.imwrite('last_color_detect.jpg', cropped_area)

        # Convert cropped area to HSV for better color classification
        cropped_hsv = cv2.cvtColor(cropped_area, cv2.COLOR_BGR2HSV)

        # Compute average color in BGR
        avg_color_bgr = np.mean(cropped_area, axis=(0, 1))
        avg_color_bgr = tuple(map(int, avg_color_bgr))

        # Compute the most common HSV value using mean
        avg_color_hsv = np.mean(cropped_hsv, axis=(0, 1))
        avg_color_hsv = tuple(map(int, avg_color_hsv))
        
        # Alternative: use histograms for more accurate dominant color detection
        # if cropped_area.size > 0 and self._should_use_histogram(cropped_area):
        #     hist_color_hsv = self._get_dominant_color_histogram(cropped_hsv)
        #     if hist_color_hsv is not None:
        #         avg_color_hsv = hist_color_hsv
        #         # Convert back to BGR for consistency
        #         temp_bgr = cv2.cvtColor(np.uint8([[list(hist_color_hsv)]]), cv2.COLOR_HSV2BGR)[0][0]
        #         avg_color_bgr = tuple(map(int, temp_bgr))
        
        # Get color name
        color_name = self.config_manager.identify_color(avg_color_hsv)

        return avg_color_bgr, avg_color_hsv, color_name
    
    def _should_use_histogram(self, image, threshold=500):
        """
        Determine if histogram method should be used based on image complexity
        
        Args:
            image: Input image
            threshold: Pixel count threshold
            
        Returns:
            Boolean indicating if histogram should be used
        """
        # For very small regions, mean is more stable
        return image.shape[0] * image.shape[1] > threshold
    
    def _get_dominant_color_histogram(self, hsv_image):
        """
        Get dominant color using histogram method
        
        Args:
            hsv_image: Image in HSV format
            
        Returns:
            Dominant HSV color or None if failed
        """
        try:
            # Reduce bins to make histogram more robust
            h_bins = 30  # 180/30 = 6 degrees per bin
            s_bins = 32  # 256/32 = 8 values per bin
            v_bins = 32  # 256/32 = 8 values per bin
            
            # Calculate histogram
            hist = cv2.calcHist([hsv_image], [0, 1, 2], None, [h_bins, s_bins, v_bins], 
                               [0, 180, 0, 256, 0, 256])
            
            # Find bin with highest count
            _, _, _, max_loc = cv2.minMaxLoc(hist.reshape(-1))
            
            # Convert bin indices back to HSV values
            max_idx = np.unravel_index(max_loc[0], hist.shape)
            
            # Middle value of each bin
            h = int((max_idx[0] + 0.5) * (180 / h_bins))
            s = int((max_idx[1] + 0.5) * (256 / s_bins))
            v = int((max_idx[2] + 0.5) * (256 / v_bins))
            
            return (h, s, v)
        except Exception as e:
            print(f"Error in histogram color detection: {e}")
            return None
    
    def detect_color_range(self, image, mask=None):
        """
        Detect range of colors in an image or masked region
        
        Args:
            image: Input image
            mask: Optional binary mask
            
        Returns:
            Dictionary with min/max HSV values
        """
        # Convert to HSV
        hsv_image = cv2.cvtColor(image, cv2.COLOR_BGR2HSV)
        
        # Apply mask if provided
        if mask is not None:
            hsv_image = cv2.bitwise_and(hsv_image, hsv_image, mask=mask)
            # Filter out black (masked) pixels
            hsv_data = hsv_image[mask > 0]
        else:
            hsv_data = hsv_image.reshape(-1, 3)
        
        # Get min and max values, with some margin
        if len(hsv_data) > 0:
            h_min, s_min, v_min = np.percentile(hsv_data, 5, axis=0).astype(int)
            h_max, s_max, v_max = np.percentile(hsv_data, 95, axis=0).astype(int)
            
            # Add margins
            h_margin = 10
            s_margin = 25
            v_margin = 25
            
            h_min = max(0, h_min - h_margin)
            h_max = min(179, h_max + h_margin)
            s_min = max(0, s_min - s_margin)
            s_max = min(255, s_max + s_margin)
            v_min = max(0, v_min - v_margin)
            v_max = min(255, v_max + v_margin)
            
            return {
                "h": [h_min, h_max],
                "s": [s_min, s_max],
                "v": [v_min, v_max]
            }
        
        return {
            "h": [0, 179],
            "s": [0, 255],
            "v": [0, 255]
        }
    
    def color_distance(self, hsv1, hsv2):
        """
        Calculate distance between two HSV colors
        
        Args:
            hsv1: First HSV color tuple
            hsv2: Second HSV color tuple
            
        Returns:
            Distance score (lower is more similar)
        """
        h1, s1, v1 = hsv1
        h2, s2, v2 = hsv2
        
        # Handle hue's circular nature
        h_diff = min(abs(h1 - h2), 180 - abs(h1 - h2)) / 180.0
        
        # Normalize s and v to [0, 1]
        s_diff = abs(s1 - s2) / 255.0
        v_diff = abs(v1 - v2) / 255.0
        
        # Weight the differences (hue is most important)
        return h_diff * 0.5 + s_diff * 0.3 + v_diff * 0.2
    
    def find_nearest_color(self, hsv_color):
        """
        Find the nearest predefined color to the given HSV color
        
        Args:
            hsv_color: HSV color tuple
            
        Returns:
            Name of nearest color
        """
        colors = self.config_manager.get_all_colors()
        min_distance = float('inf')
        nearest_color = "Unknown"
        
        for color_name, ranges in colors.items():
            # Use middle of each range for comparison
            h_mid = (ranges["h"][0] + ranges["h"][1]) // 2
            s_mid = (ranges["s"][0] + ranges["s"][1]) // 2
            v_mid = (ranges["v"][0] + ranges["v"][1]) // 2
            
            distance = self.color_distance(hsv_color, (h_mid, s_mid, v_mid))
            
            if distance < min_distance:
                min_distance = distance
                nearest_color = color_name
        
        return nearest_color