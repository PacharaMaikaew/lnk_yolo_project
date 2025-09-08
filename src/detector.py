# src/detector.py
import cv2
import numpy as np
import os
import gc
import time
import datetime
import serial
import logging
import sys
from ultralytics import YOLO

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.decoders.barcode_decoder import BarcodeDecoder, ICodeDecoder
from src.decoders.datamatrix_decoder import DataMatrixDecoder, ICodeDecoder
from src.barcode_scanner import BarcodeScanner
from src.color_detector import ColorDetector
from src.component_validator import ComponentValidator
from src.utils import get_timestamp_str, ensure_dir, format_iso_datetime
from src.manual_barcode_scanner import ManualBarcodeScanner
from src.crop_image import PCBCropper

class YoloDetectionSystem:
    """Main detection system class"""
    
    def __init__(self, config_manager, db_logger=None):
        """Initialize the detection system"""
        self.config_manager = config_manager
        self.logger = logging.getLogger(self.__class__.__name__)
        self.db_logger = db_logger
        self.barcode_scanner = BarcodeScanner(config_manager)
        self.barcode_decoder: ICodeDecoder = DataMatrixDecoder(5000)
        self.color_detector = ColorDetector(config_manager)
        self.validator: ComponentValidator = ComponentValidator(config_manager)    
        self.manual_scanner = ManualBarcodeScanner(config_manager)
        self.pcb_cropper = PCBCropper(detector=self)

        # Initialize camera and model
        self.picam2 = self._create_default_camera()
        self._setup_camera()
        self._load_model()
        
        # Detection parameters
        self.class_indices = self.config_manager.get_class_indices()
        self.index_to_class = {v: k for k, v in self.class_indices.items()}
        self.color_classes = [(255, 75, 75), (0, 0, 255), (0, 255, 0),(0, 255, 75), (75, 0, 255), (75, 255, 0),(255, 255, 0)]
        self.color_classes = [(0, 255, 75)] * 10
        self.wire_expected_order = ["Red", "Yellow", "Grey", "Purple"]

        # เพิ่ม wire color classes ถ้ายังไม่มี
        wire_colors = ["Red", "Yellow", "Grey", "Purple"]
        for i, color in enumerate(wire_colors):
            if color not in self.class_indices:
                # หา index ที่ว่าง
                max_index = max(self.class_indices.values()) if self.class_indices else -1
                self.class_indices[color] = max_index + 1 + i
        self.index_to_class = {v: k for k, v in self.class_indices.items()}

         # Log class indices for debugging
        self.logger.info(f"Class indices: {self.class_indices}")

        # Debug and capture settings
        self.debug_mode = False
        self.capture_enabled = False
        self.capture_dir = None

    def _create_default_camera(self):
        import platform
        if platform.system() == "Linux":
            from cameras.pi_camera import PiCamera
            return PiCamera()
        else:
            from cameras.mock_camera import MockCamera
            return MockCamera()
        
    def _setup_camera(self):
        """Set up the camera"""
        camera_config = self.config_manager.get_camera_config()
        self.capture_shape = tuple(camera_config["capture_shape"])
        self.resize_shape = tuple(camera_config["resize_shape"])
        
        # self.picam2 = Picamera2()
        self.picam2.configure(self.picam2.create_preview_configuration(main={"size": self.capture_shape}))
        self.picam2.set_controls({"AfMode": 2})  # 0=Manual, 1=Auto, 2=Continuous
        self.picam2.start()
    
    def _load_model(self, force=False):
        """Load the YOLO model safely."""
        model_config = self.config_manager.get_model_config()
        path = model_config.get("path", "")
        self.confidence_threshold = model_config.get("confidence", 0.5)
        if not path or not os.path.exists(path):
            self.logger.error(f"Model file not found: {path}")
            self.model = None
            return False
        if getattr(self, "model_path_loaded", None) == path and self.model and not force:
            return True
        try:
            self.logger.info(f"Loading YOLO model: {path}")
            self.model = YOLO(path)
            self.model_path_loaded = path
            return True
        except Exception as e:
            self.logger.error(f"Failed to load model: {e}")
            self.model = None
            self.model_path_loaded = None
            return False
        
    def ensure_model_ready(self):
        """Ensure model is loaded before inference."""
        if self.model is None:
            self._load_model()
        return self.model is not None
    
    def enable_debug_mode(self):
        """Enable debug mode with additional visualization"""
        self.debug_mode = True
    
    def run_detection_on_image(self, image, model_name=None):
        """
        Run YOLO detection on a given image
        
        Args:
            image: Input image (numpy array)
            model_name: Optional model name to use (will load if different from current)
            
        Returns:
            dict: Detection results with detected_objects, detected_counts, total_objects
        """
        try:
            # Use specified model or current model
            if model_name and hasattr(self, 'model_path_loaded'):
                # Check if we need to switch models
                model_config = self.config_manager.get_model_for_project(model_name)
                if model_config and model_config.get('path'):
                    desired_path = model_config['path']
                    if getattr(self, 'model_path_loaded', None) != desired_path:
                        try:
                            self.logger.info(f"Switching model for detection: {desired_path}")
                            self.model = YOLO(desired_path)
                            self.model_path_loaded = desired_path
                            self.confidence_threshold = model_config.get('confidence', 0.5)
                        except Exception as e:
                            self.logger.error(f"Failed to load model {desired_path}: {e}")
                            # Continue with current model
            
            # Ensure model is ready
            if not self.ensure_model_ready():
                self.logger.error("Model not ready for detection")
                return {
                    'detected_objects': [],
                    'detected_counts': {},
                    'total_objects': 0
                }
            
            # Run detection
            results = self.model(image, conf=self.confidence_threshold)
            
            if not results:
                return {
                    'detected_objects': [],
                    'detected_counts': {},
                    'total_objects': 0
                }
            
            # Extract detection data
            detected_objects = []
            detected_counts = {}
            
            for result in results:
                boxes = result.boxes
                if boxes is not None:
                    for i, box in enumerate(boxes):
                        # Get class info
                        class_id = int(box.cls[0])
                        class_name = self.model.names[class_id] if class_id in self.model.names else f"Class_{class_id}"
                        confidence = float(box.conf[0])
                        
                        # Get bounding box coordinates
                        x1, y1, x2, y2 = box.xyxy[0].tolist()
                        
                        # Create detection object
                        detection_obj = {
                            'class_id': class_id,
                            'class_name': class_name,
                            'confidence': confidence,
                            'bbox': [x1, y1, x2, y2],
                            'center': [(x1 + x2) / 2, (y1 + y2) / 2]
                        }
                        
                        detected_objects.append(detection_obj)
                        
                        # Count detections by class
                        detected_counts[class_name] = detected_counts.get(class_name, 0) + 1
            
            self.logger.info(f"Detection completed: {len(detected_objects)} objects found")
            
            return {
                'detected_objects': detected_objects,
                'detected_counts': detected_counts,
                'total_objects': len(detected_objects)
            }
            
        except Exception as e:
            self.logger.error(f"Error running detection on image: {e}")
            return {
                'detected_objects': [],
                'detected_counts': {},
                'total_objects': 0
            }

    def process_dual_pcb_standard_detection_with_mapping(self, full_image, scan_results, project_config):
        """Process dual PCB standard detection with serial mapping"""
        try:
            self.logger.info("Processing dual PCB standard detection with serial mapping")
            
            # เปลี่ยนจากการเรียกใช้ PCBCropper ที่ไม่มี method
            # ให้ใช้ unified method ที่เพิ่มใหม่
            return self.process_dual_pcb_with_serial_mapping(full_image, scan_results)
            
        except Exception as e:
            self.logger.error(f"Error in dual PCB standard detection with mapping: {e}")
            return full_image, None
    
    def process_dual_pcb_wire_detection_with_mapping(self, full_image, scan_results, project_config):
        """Process dual PCB wire detection with serial mapping"""
        try:
            self.logger.info("Processing dual PCB wire detection with serial mapping")
            
            # Get PCB coordinates from config or use defaults
            pcb_coords = project_config.get('pcb_coordinates', {
                'pcb1': [1458, 1357, 272, 155],
                'pcb2': [3560, 1322, 272, 155]
            })
            
            # Process each PCB area with its mapped serial
            pcb_results = {}
            
            for pcb_name, coords in pcb_coords.items():
                pcb_barcode = scan_results.get(f'{pcb_name}_barcode', 'Unknown')
                pcb_project = scan_results.get(f'{pcb_name}_project', 'Unknown')
                pcb_config = scan_results.get(f'{pcb_name}_config', {})
                
                self.logger.info(f"Processing {pcb_name} with serial: {pcb_barcode}")
                
                # ✅ ใช้ unified method ที่มี wire validation แล้ว
                pcb_result = self.process_single_pcb_area_with_prediction(
                    full_image, coords, pcb_name, pcb_barcode, pcb_project, pcb_config
                )
                
                if pcb_result:
                    pcb_results[pcb_name] = pcb_result
            
            # Combine results with serial mapping
            combined_results = self.combine_dual_pcb_results_with_mapping(
                pcb_results, scan_results
            )
            
            return full_image, combined_results
            
        except Exception as e:
            self.logger.error(f"Error in dual PCB wire detection with mapping: {e}")
            return full_image, None  
         
    def process_dual_pcb_wire_detection(self, full_image, barcode_data, project, project_config):
        """Process dual PCB wire detection (existing method)"""
        try:
            self.logger.info("Processing dual PCB wire detection")
            
            # Get PCB coordinates
            pcb_coordinates = {
                'pcb1': [1458, 1357, 272, 155],
                'pcb2': [3560, 1322, 272, 155]
            }
            
            pcb_results = {}
            
            for pcb_name, coords in pcb_coordinates.items():
                self.logger.info(f"Processing {pcb_name} for wire detection")
                
                # Process this PCB area
                pcb_result = self._process_wire_detection_area_enhanced(
                    full_image, coords, pcb_name, barcode_data
                )
                
                if pcb_result:
                    pcb_results[pcb_name] = pcb_result
            
            # Combine results
            combined_results = self.combine_wire_detection_results(
                pcb_results, barcode_data, project, project_config
            )
            
            return full_image, combined_results
        
        except Exception as e:
            self.logger.error(f"Error in dual PCB wire detection: {e}")
            return full_image, None
            
        except Exception as e:
            self.logger.error(f"Error in dual PCB wire detection with mapping: {e}")
            return full_image, None
            
        except Exception as e:
            self.logger.error(f"Error in dual PCB wire detection with mapping: {e}")
            return full_image, None    

    def process_dual_pcb_standard_detection(self, full_image, barcode_data, project, project_config):
        """Process dual PCB standard detection (existing method)"""
        try:
            self.logger.info("Processing dual PCB standard detection")
            
            # Use PCB cropper for standard detection
            pcb_results = self.pcb_cropper.process_dual_pcb_areas(
                full_image, barcode_data, project, project_config
            )
            
            # Combine results using the cropper's method
            combined_results = self.pcb_cropper.combine_pcb_results(
                pcb_results, barcode_data, project, project_config
            )
            
            return full_image, combined_results
            
        except Exception as e:
            self.logger.error(f"Error in dual PCB standard detection: {e}")
            return full_image, None

    def combine_wire_detection_results_with_mapping(self, pcb_results, scan_results, project_config):
        """Combine wire detection results with serial mapping information"""
        try:
            # Get the primary barcode for compatibility
            primary_barcode = scan_results.get('pcb1_barcode', 'Dual_Serial')
            
            # Basic wire detection results combination
            total_detected_counts = {}
            all_detected_objects = []
            
            for pcb_name, pcb_result in pcb_results.items():
                if pcb_result:
                    # Combine counts
                    for class_name, count in pcb_result.get('detected_counts', {}).items():
                        if class_name in total_detected_counts:
                            total_detected_counts[class_name] += count
                        else:
                            total_detected_counts[class_name] = count
                    
                    # Combine objects
                    for obj in pcb_result.get('detected_objects', []):
                        all_detected_objects.append(obj)
            
            # Determine overall validity
            is_valid = True  # Implement validation logic
            
            # Create combined results
            combined_results = {
                'timestamp': datetime.datetime.now().isoformat(),
                'barcode': primary_barcode,
                'project': 'Dual Serial PCB Wire Detection',
                'customer': 'Dual_Serial',
                'project_config': project_config,
                'detection_method': 'dual_serial_wire_detection',
                
                # Results
                'detected_counts': total_detected_counts,
                'detected_objects': all_detected_objects,
                'is_valid': is_valid,
                'total_objects_detected': len(all_detected_objects),
                
                # Serial mapping info
                'pcb_mapping': {
                    'pcb1': {
                        'barcode': scan_results.get('pcb1_barcode'),
                        'project': scan_results.get('pcb1_project'),
                        'config': scan_results.get('pcb1_config')
                    },
                    'pcb2': {
                        'barcode': scan_results.get('pcb2_barcode'),
                        'project': scan_results.get('pcb2_project'),
                        'config': scan_results.get('pcb2_config')
                    }
                },
                'serial_mapping_summary': {
                    'pcb1_serial': scan_results.get('pcb1_barcode', 'Not scanned'),
                    'pcb2_serial': scan_results.get('pcb2_barcode', 'Not scanned'),
                    'both_scanned': bool(scan_results.get('pcb1_barcode') and scan_results.get('pcb2_barcode')),
                    'scan_timestamp': datetime.datetime.now().isoformat()
                },
                
                # PCB results
                'pcb_results': pcb_results,
                'pcb1_objects': len(pcb_results.get('pcb1', {}).get('detected_objects', [])),
                'pcb2_objects': len(pcb_results.get('pcb2', {}).get('detected_objects', [])),
                'pcb_areas_processed': len([r for r in pcb_results.values() if r is not None]),
                
                # Validation details
                'validation_details': {
                    'pcb1_serial': {
                        'barcode': scan_results.get('pcb1_barcode', 'Not scanned'),
                        'project': scan_results.get('pcb1_project', 'Unknown'),
                        'scanned': bool(scan_results.get('pcb1_barcode'))
                    },
                    'pcb2_serial': {
                        'barcode': scan_results.get('pcb2_barcode', 'Not scanned'),
                        'project': scan_results.get('pcb2_project', 'Unknown'),
                        'scanned': bool(scan_results.get('pcb2_barcode'))
                    }
                },
                
                # Compatibility fields
                'color_valid': True,
                'color_name': None,
                'project_color': None,
                'hsv_values': {},
                'missing_components': []
            }
            
            return combined_results
            
        except Exception as e:
            self.logger.error(f"Error combining wire detection results with mapping: {e}")
            return None

    def process_dual_pcb_with_serial_mapping(self, frame, pcb_mapping):
        """Process dual PCB with serial mapping - unified method for dual serial inspection"""
        try:
            self.logger.info("Processing dual PCB standard detection with serial mapping")
            
            # Get PCB coordinates from PCBCropper or use defaults
            pcb_coordinates = {
                'pcb1': self.pcb_cropper.get_pcb_crop_coordinates('pcb1') or (1458, 1357, 272, 155),
                'pcb2': self.pcb_cropper.get_pcb_crop_coordinates('pcb2') or (3560, 1322, 272, 155)
            }
            
            # Process each PCB
            pcb_results = {}
            for pcb_name, coords in pcb_coordinates.items():
                # Get mapped serial for this PCB
                pcb_barcode = pcb_mapping.get(f'{pcb_name}_barcode', 'Unknown')
                pcb_project = pcb_mapping.get(f'{pcb_name}_project', 'Unknown')
                pcb_config = pcb_mapping.get(f'{pcb_name}_config', {})
                
                self.logger.info(f"Processing {pcb_name} with serial: {pcb_barcode}")
                
                # Process this PCB area using enhanced wire detection method
                pcb_result = self.process_single_pcb_area_with_prediction(
                    frame, coords, pcb_name, pcb_barcode, pcb_project, pcb_config
                )
                
                if pcb_result:
                    pcb_results[pcb_name] = pcb_result
            
            # Combine results with serial mapping
            combined_results = self.combine_dual_pcb_results_with_mapping(
                pcb_results, pcb_mapping
            )
            
            return frame, combined_results
            
        except Exception as e:
            self.logger.error(f"Error in dual PCB processing with serial mapping: {e}")
            return frame, None

    def process_single_pcb_area_with_prediction(self, full_image, coords, pcb_name, barcode_data, project, project_config):
        """
        Process a single PCB area - Fixed to properly populate PCB info
        """
        try:
            if not self.ensure_model_ready():
                self.logger.error(f"Skipping {pcb_name}: model not loaded")
                return None
                
            x, y, w, h = coords
            
            # Validate coordinates
            img_height, img_width = full_image.shape[:2]
            x = max(0, min(x, img_width - 1))
            y = max(0, min(y, img_height - 1))
            w = min(w, img_width - x)
            h = min(h, img_height - y)
            
            if w <= 0 or h <= 0:
                self.logger.error(f"Invalid crop coordinates for {pcb_name}: x={x},y={y},w={w},h={h}")
                return None
            
            # Step 1: Use PCBCropper to crop and resize
            original_crop, resized_crop = self.pcb_cropper.crop_and_resize_pcb(full_image, coords)
            
            if original_crop is None or resized_crop is None:
                self.logger.error(f"Failed to crop/resize {pcb_name} area")
                return None
            
            # Step 2: Run YOLO prediction
            results = list(self.model(resized_crop, stream=True, conf=self.confidence_threshold))
            
            # Step 3: Process detection results
            detected_objects = []
            detected_counts = {}
            color_positions = {}
            detected_colors = []
            
            # Create annotated image copy
            annotated_image = resized_crop.copy()
            
            for r in results:
                if r.boxes is not None:
                    for box in r.boxes:
                        class_id = int(box.cls[0])
                        
                        # Get class name
                        if class_id < len(self.model.names):
                            class_name = self.model.names[class_id]
                        else:
                            class_name = self.index_to_class.get(class_id, f"Unknown_{class_id}")
                        
                        confidence = float(box.conf[0])
                        x1, y1, x2, y2 = map(int, box.xyxy[0])
                        
                        self.logger.debug(f"{pcb_name} - Class ID: {class_id}, Name: {class_name}, x1: {x1}, y1: {y1}, conf: {confidence:.2f}")
                        
                        # Store object info with proper PCB source info
                        detected_objects.append({
                            'class_name': class_name,
                            'confidence': confidence,
                            'coordinates': (x1, y1, x2, y2),
                            'pcb_source': pcb_name,
                            'serial_barcode': barcode_data,
                            'project': project  # ✅ Add project info
                        })
                        
                        # Count objects
                        if class_name in detected_counts:
                            detected_counts[class_name] += 1
                        else:
                            detected_counts[class_name] = 1
                        
                        # Store for wire detection
                        detected_colors.append(class_name)
                        if class_name in self.wire_expected_order:
                            color_positions[class_name] = (x1, y1, x2, y2)
                            self.logger.debug(f"{pcb_name} - {class_name} at position x1={x1}")
                        
                        # Draw bounding box with initial color (gray)
                        cv2.rectangle(annotated_image, (x1, y1), (x2, y2), (128, 128, 128), 2)
                        cv2.putText(annotated_image, f"{class_name}: {confidence:.2f}", 
                                (x1, y1-10), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (128, 128, 128), 1)
            
            # Step 4: Validate wire sequence
            wire_validation = self.validate_wire_sequence_for_pcb_area(color_positions, pcb_name)
            
            # Step 5: Draw validation results on image
            self.draw_incorrect_sequence_markers_on_image(annotated_image, color_positions, wire_validation)
            
            # ✅ Step 6: Get customer from project config for proper classification
            customer = project_config.get('customer', 'AXC') if project_config else 'AXC'
            project_type = project_config.get('type', 'component_detection') if project_config else 'component_detection'
            
            # Step 7: Create result object with complete PCB information
            result = {
                'pcb_name': pcb_name,
                'barcode': barcode_data,
                'serial_barcode': barcode_data,  # ✅ Ensure serial is populated
                'project': project,              # ✅ Ensure project is populated
                'customer': customer,            # ✅ Add customer info
                'project_config': project_config or {},  # ✅ Ensure project_config is populated
                'detected_objects': detected_objects,
                'detected_counts': detected_counts,
                'processed_image': annotated_image,
                'original_crop': original_crop,
                'resized_crop': resized_crop,
                'total_objects': len(detected_objects),
                'timestamp': datetime.datetime.now().isoformat(),
                'crop_coordinates': coords,
                
                # Wire detection specific
                'detected_colors': detected_colors,
                'color_positions': color_positions,
                'wire_validation': wire_validation,
                'has_all_colors': len(color_positions) == 4 and all(color in color_positions for color in self.wire_expected_order),
                'order_valid': wire_validation.get('sequence_correct', True),
                'correct_order': wire_validation.get('sequence_correct', True),
                
                # ✅ Add detection method for better tracking
                'detection_method': f'{pcb_name}_wire_detection' if customer == 'LNK' else f'{pcb_name}_component_detection'
            }
            
            sequence_status = "OK" if wire_validation.get('sequence_correct', True) else "NG"
            self.logger.info(f"Processed {pcb_name}: {len(detected_objects)} objects detected, Wire sequence: {sequence_status}")
            return result
            
        except Exception as e:
            self.logger.error(f"Error processing {pcb_name} area: {e}")
            import traceback
            self.logger.error(f"Traceback: {traceback.format_exc()}")
            return None

    def validate_wire_sequence_for_pcb_area(self, color_positions, pcb_name):
        """
        ตรวจสอบลำดับสายสำหรับ PCB area - ตรวจสอบตำแหน่ง x ของแต่ละสี
        Logic: Red < Yellow < Grey < Purple (จากซ้ายไปขวา)
        1. Red wire ต้องน้อยกว่าสายทุกสี
        2. Yellow > Red แต่ < Grey, Purple
        3. Grey > Yellow และ Grey > Red แต่ < Purple  
        4. Purple ต้องมากกว่าสายทุกสี
        """
        try:
            # ใช้ wire_expected_order ที่มีอยู่แล้ว
            wire_colors = self.wire_expected_order
            
            # ✅ ตรวจสอบจำนวนสีก่อน - ต้องมีครบ 4 สี
            detected_color_count = len(color_positions)
            required_color_count = len(wire_colors)  # 4 สี
            
            if detected_color_count != required_color_count:
                missing_colors = [color for color in wire_colors if color not in color_positions]
                extra_colors = [color for color in color_positions if color not in wire_colors]
                
                error_msg = f"Color count mismatch: detected {detected_color_count}, required {required_color_count}"
                if missing_colors:
                    error_msg += f", missing: {missing_colors}"
                if extra_colors:
                    error_msg += f", extra: {extra_colors}"
                    
                self.logger.warning(f"{pcb_name}: {error_msg}")
                
                return {
                    'sequence_correct': False,
                    'has_all_colors': False,
                    'detected_color_count': detected_color_count,
                    'required_color_count': required_color_count,
                    'missing_colors': missing_colors,
                    'extra_colors': extra_colors,
                    'detected_colors': list(color_positions.keys()),
                    'error': error_msg,
                    'has_red': "Red" in color_positions,
                    'has_yellow': "Yellow" in color_positions,
                    'has_grey': "Grey" in color_positions or "Gray" in color_positions,
                    'has_purple': "Purple" in color_positions,
                    'all_colors_detected': False
                }
            
            # ✅ ตรวจสอบว่ามีสีที่ต้องการครบหรือไม่ (double check)
            has_all_colors = all(color in color_positions for color in wire_colors)
            
            if not has_all_colors:
                missing_colors = [color for color in wire_colors if color not in color_positions]
                self.logger.warning(f"{pcb_name}: Missing required wire colors: {missing_colors}")
                return {
                    'sequence_correct': False,
                    'has_all_colors': False,
                    'detected_color_count': detected_color_count,
                    'required_color_count': required_color_count,
                    'missing_colors': missing_colors,
                    'extra_colors': [],
                    'detected_colors': list(color_positions.keys()),
                    'error': f"Missing required colors: {missing_colors}",
                    'has_red': "Red" in color_positions,
                    'has_yellow': "Yellow" in color_positions,
                    'has_grey': "Grey" in color_positions or "Gray" in color_positions,
                    'has_purple': "Purple" in color_positions,
                    'all_colors_detected': False
                }
            
            # ✅ มีครบ 4 สีแล้ว - ตรวจสอบลำดับตามกฎใหม่
            self.logger.info(f"{pcb_name}: All 4 colors detected, checking sequence...")
            
            try:
                red_x1 = color_positions["Red"][0]
                yellow_x1 = color_positions["Yellow"][0] 
                # Handle both "Grey" and "Gray" spellings
                grey_x1 = color_positions.get("Grey", color_positions.get("Gray", (float('inf'), 0, 0, 0)))[0]
                purple_x1 = color_positions["Purple"][0]
                
                # Check if Grey/Gray was found
                if grey_x1 == float('inf'):
                    self.logger.warning(f"{pcb_name}: Grey/Gray color not found in detection")
                    return {
                        'sequence_correct': False,
                        'has_all_colors': True,
                        'detected_color_count': detected_color_count,
                        'required_color_count': required_color_count,
                        'missing_colors': [],
                        'extra_colors': [],
                        'detected_colors': list(color_positions.keys()),
                        'error': "Grey/Gray color not found",
                        'has_red': True,
                        'has_yellow': True,
                        'has_grey': False,
                        'has_purple': True,
                        'all_colors_detected': False
                    }
                
                # ✅ ตรวจสอบลำดับตามกฎใหม่
                validation_checks = []
                failed_checks = []
                
                # 1. Red wire ต้องน้อยกว่าสายทุกสี (Red < Yellow, Grey, Purple)
                red_less_than_yellow = red_x1 < yellow_x1
                red_less_than_grey = red_x1 < grey_x1
                red_less_than_purple = red_x1 < purple_x1
                
                validation_checks.append(('Red < Yellow', red_less_than_yellow, f"Red({red_x1}) < Yellow({yellow_x1})"))
                validation_checks.append(('Red < Grey', red_less_than_grey, f"Red({red_x1}) < Grey({grey_x1})"))
                validation_checks.append(('Red < Purple', red_less_than_purple, f"Red({red_x1}) < Purple({purple_x1})"))
                
                if not red_less_than_yellow:
                    failed_checks.append('Red < Yellow')
                if not red_less_than_grey:
                    failed_checks.append('Red < Grey')
                if not red_less_than_purple:
                    failed_checks.append('Red < Purple')
                
                # 2. Yellow > Red แต่ < Grey, Purple
                yellow_greater_than_red = yellow_x1 > red_x1
                yellow_less_than_grey = yellow_x1 < grey_x1
                yellow_less_than_purple = yellow_x1 < purple_x1
                
                validation_checks.append(('Yellow > Red', yellow_greater_than_red, f"Yellow({yellow_x1}) > Red({red_x1})"))
                validation_checks.append(('Yellow < Grey', yellow_less_than_grey, f"Yellow({yellow_x1}) < Grey({grey_x1})"))
                validation_checks.append(('Yellow < Purple', yellow_less_than_purple, f"Yellow({yellow_x1}) < Purple({purple_x1})"))
                
                if not yellow_greater_than_red:
                    failed_checks.append('Yellow > Red')
                if not yellow_less_than_grey:
                    failed_checks.append('Yellow < Grey')
                if not yellow_less_than_purple:
                    failed_checks.append('Yellow < Purple')
                
                # 3. Grey > Yellow และ Grey > Red แต่ < Purple
                grey_greater_than_yellow = grey_x1 > yellow_x1
                grey_greater_than_red = grey_x1 > red_x1
                grey_less_than_purple = grey_x1 < purple_x1
                
                validation_checks.append(('Grey > Yellow', grey_greater_than_yellow, f"Grey({grey_x1}) > Yellow({yellow_x1})"))
                validation_checks.append(('Grey > Red', grey_greater_than_red, f"Grey({grey_x1}) > Red({red_x1})"))
                validation_checks.append(('Grey < Purple', grey_less_than_purple, f"Grey({grey_x1}) < Purple({purple_x1})"))
                
                if not grey_greater_than_yellow:
                    failed_checks.append('Grey > Yellow')
                if not grey_greater_than_red:
                    failed_checks.append('Grey > Red')
                if not grey_less_than_purple:
                    failed_checks.append('Grey < Purple')
                
                # 4. Purple ต้องมากกว่าสายทุกสี (Purple > Red, Yellow, Grey)
                purple_greater_than_red = purple_x1 > red_x1
                purple_greater_than_yellow = purple_x1 > yellow_x1
                purple_greater_than_grey = purple_x1 > grey_x1
                
                validation_checks.append(('Purple > Red', purple_greater_than_red, f"Purple({purple_x1}) > Red({red_x1})"))
                validation_checks.append(('Purple > Yellow', purple_greater_than_yellow, f"Purple({purple_x1}) > Yellow({yellow_x1})"))
                validation_checks.append(('Purple > Grey', purple_greater_than_grey, f"Purple({purple_x1}) > Grey({grey_x1})"))
                
                if not purple_greater_than_red:
                    failed_checks.append('Purple > Red')
                if not purple_greater_than_yellow:
                    failed_checks.append('Purple > Yellow')
                if not purple_greater_than_grey:
                    failed_checks.append('Purple > Grey')
                
                # ✅ รวมผลการตรวจสอบ
                all_checks_passed = all(check[1] for check in validation_checks)
                correct_order = all_checks_passed
                
                # Log ผลการตรวจสอบ
                if correct_order:
                    self.logger.info(f"{pcb_name}: Wire sequence OK")
                    self.logger.info(f"  All validation checks passed")
                    self.logger.info(f"  Positions: Red({red_x1}) < Yellow({yellow_x1}) < Grey({grey_x1}) < Purple({purple_x1})")
                else:
                    self.logger.warning(f"{pcb_name}: Wire sequence NG")
                    self.logger.warning(f"  Failed checks: {failed_checks}")
                    self.logger.warning(f"  Positions: Red({red_x1}), Yellow({yellow_x1}), Grey({grey_x1}), Purple({purple_x1})")
                    
                    # Log รายละเอียดการตรวจสอบที่ล้มเหลว
                    for check_name, check_result, check_description in validation_checks:
                        if not check_result:
                            self.logger.warning(f"    FAILED: {check_name} - {check_description}")
                
                return {
                    'sequence_correct': correct_order,
                    'has_all_colors': True,
                    'detected_color_count': detected_color_count,
                    'required_color_count': required_color_count,
                    'missing_colors': [],
                    'extra_colors': [],
                    'detected_colors': list(color_positions.keys()),
                    'positions': {
                        'Red': red_x1,
                        'Yellow': yellow_x1,
                        'Grey': grey_x1,
                        'Purple': purple_x1
                    },
                    'expected_order': 'Red < Yellow < Grey < Purple',
                    'actual_order': f"Red({red_x1}) < Yellow({yellow_x1}) < Grey({grey_x1}) < Purple({purple_x1})",
                    
                    # ✅ รายละเอียดการตรวจสอบแต่ละกฎ
                    'validation_checks': {
                        # กฎที่ 1: Red < ทุกสี
                        'red_checks': {
                            'red_less_than_yellow': {
                                'valid': red_less_than_yellow,
                                'description': f"Red({red_x1}) < Yellow({yellow_x1})",
                                'result': red_less_than_yellow
                            },
                            'red_less_than_grey': {
                                'valid': red_less_than_grey,
                                'description': f"Red({red_x1}) < Grey({grey_x1})",
                                'result': red_less_than_grey
                            },
                            'red_less_than_purple': {
                                'valid': red_less_than_purple,
                                'description': f"Red({red_x1}) < Purple({purple_x1})",
                                'result': red_less_than_purple
                            }
                        },
                        # กฎที่ 2: Yellow > Red แต่ < Grey, Purple
                        'yellow_checks': {
                            'yellow_greater_than_red': {
                                'valid': yellow_greater_than_red,
                                'description': f"Yellow({yellow_x1}) > Red({red_x1})",
                                'result': yellow_greater_than_red
                            },
                            'yellow_less_than_grey': {
                                'valid': yellow_less_than_grey,
                                'description': f"Yellow({yellow_x1}) < Grey({grey_x1})",
                                'result': yellow_less_than_grey
                            },
                            'yellow_less_than_purple': {
                                'valid': yellow_less_than_purple,
                                'description': f"Yellow({yellow_x1}) < Purple({purple_x1})",
                                'result': yellow_less_than_purple
                            }
                        },
                        # กฎที่ 3: Grey > Yellow, Red แต่ < Purple
                        'grey_checks': {
                            'grey_greater_than_yellow': {
                                'valid': grey_greater_than_yellow,
                                'description': f"Grey({grey_x1}) > Yellow({yellow_x1})",
                                'result': grey_greater_than_yellow
                            },
                            'grey_greater_than_red': {
                                'valid': grey_greater_than_red,
                                'description': f"Grey({grey_x1}) > Red({red_x1})",
                                'result': grey_greater_than_red
                            },
                            'grey_less_than_purple': {
                                'valid': grey_less_than_purple,
                                'description': f"Grey({grey_x1}) < Purple({purple_x1})",
                                'result': grey_less_than_purple
                            }
                        },
                        # กฎที่ 4: Purple > ทุกสี
                        'purple_checks': {
                            'purple_greater_than_red': {
                                'valid': purple_greater_than_red,
                                'description': f"Purple({purple_x1}) > Red({red_x1})",
                                'result': purple_greater_than_red
                            },
                            'purple_greater_than_yellow': {
                                'valid': purple_greater_than_yellow,
                                'description': f"Purple({purple_x1}) > Yellow({yellow_x1})",
                                'result': purple_greater_than_yellow
                            },
                            'purple_greater_than_grey': {
                                'valid': purple_greater_than_grey,
                                'description': f"Purple({purple_x1}) > Grey({grey_x1})",
                                'result': purple_greater_than_grey
                            }
                        }
                    },
                    
                    'failed_checks': failed_checks,
                    'all_checks_passed': all_checks_passed,
                    
                    'has_red': True,
                    'has_yellow': True,
                    'has_grey': True,
                    'has_purple': True,
                    'all_colors_detected': True
                }
                
            except KeyError as e:
                self.logger.error(f"{pcb_name}: Missing color in validation: {e}")
                return {
                    'sequence_correct': False,
                    'has_all_colors': False,
                    'detected_color_count': detected_color_count,
                    'required_color_count': required_color_count,
                    'missing_colors': [str(e)],
                    'extra_colors': [],
                    'detected_colors': list(color_positions.keys()),
                    'error': f"Missing color key: {e}",
                    'has_red': "Red" in color_positions,
                    'has_yellow': "Yellow" in color_positions,
                    'has_grey': "Grey" in color_positions or "Gray" in color_positions,
                    'has_purple': "Purple" in color_positions,
                    'all_colors_detected': False
                }
                
        except Exception as e:
            self.logger.error(f"Error validating wire sequence for {pcb_name}: {e}")
            return {
                'sequence_correct': False,
                'has_all_colors': False,
                'detected_color_count': len(color_positions) if color_positions else 0,
                'required_color_count': 4,
                'missing_colors': wire_colors,
                'extra_colors': [],
                'detected_colors': list(color_positions.keys()) if color_positions else [],
                'error': str(e),
                'has_red': False,
                'has_yellow': False,
                'has_grey': False,
                'has_purple': False,
                'all_colors_detected': False
            }    

    def draw_incorrect_sequence_markers_on_image(self, annotated_image, color_positions, wire_validation):
        """วาดกรอบสีตามผลการตรวจสอบ - เขียวสำหรับถูก แดงสำหรับผิด"""
        try:
            # ✅ แก้ไขใหม่: วาดกรอบตามผลการตรวจสอบแต่ละสี
            validation_checks = wire_validation.get('validation_checks', {})
            
            # ตรวจสอบและวาดกรอบสำหรับแต่ละสี
            for color_name, (x1, y1, x2, y2) in color_positions.items():
                color_is_correct = True
                failed_rules = []
                
                # ตรวจสอบ Red wire
                if color_name == "Red":
                    red_checks = validation_checks.get('red_checks', {})
                    for rule_name, rule_data in red_checks.items():
                        if not rule_data.get('valid', False):
                            color_is_correct = False
                            failed_rules.append(rule_name)
                
                # ตรวจสอบ Yellow wire
                elif color_name == "Yellow":
                    yellow_checks = validation_checks.get('yellow_checks', {})
                    for rule_name, rule_data in yellow_checks.items():
                        if not rule_data.get('valid', False):
                            color_is_correct = False
                            failed_rules.append(rule_name)
                
                # ตรวจสอบ Grey wire
                elif color_name in ["Grey", "Gray"]:
                    grey_checks = validation_checks.get('grey_checks', {})
                    for rule_name, rule_data in grey_checks.items():
                        if not rule_data.get('valid', False):
                            color_is_correct = False
                            failed_rules.append(rule_name)
                
                # ตรวจสอบ Purple wire
                elif color_name == "Purple":
                    purple_checks = validation_checks.get('purple_checks', {})
                    for rule_name, rule_data in purple_checks.items():
                        if not rule_data.get('valid', False):
                            color_is_correct = False
                            failed_rules.append(rule_name)
                
                # วาดกรอบตามผลการตรวจสอบ
                if color_is_correct:
                    # ✅ เขียว = ถูกต้อง
                    box_color = (0, 255, 0)  # Green
                    status_text = "OK"
                    text_color = (0, 255, 0)
                else:
                    # ❌ แดง = ผิด
                    box_color = (0, 0, 255)  # Red
                    status_text = "NG"
                    text_color = (0, 0, 255)
                
                # วาดกรอบ (หนา 3 pixel)
                cv2.rectangle(annotated_image, (x1, y1), (x2, y2), box_color, 3)
                
                # วาดป้ายสถานะ
                cv2.putText(annotated_image, f"{color_name}: {status_text}", 
                        (x1, y1 - 10), cv2.FONT_HERSHEY_SIMPLEX, 0.6, text_color, 2)
                
                # ถ้าผิด แสดงรายละเอียดข้อผิดพลาด
                if not color_is_correct and failed_rules:
                    error_text = f"Failed: {len(failed_rules)} rules"
                    cv2.putText(annotated_image, error_text, (x1, y2 + 20), 
                            cv2.FONT_HERSHEY_SIMPLEX, 0.4, (0, 0, 255), 1)
            
            # เพิ่มข้อความ status รวมที่มุมบน
            overall_status = wire_validation.get('sequence_correct', False)
            if overall_status:
                cv2.putText(annotated_image, "Wire Sequence: OK", (10, 30), 
                        cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 255, 0), 2)
            else:
                cv2.putText(annotated_image, "Wire Sequence: NG", (10, 30), 
                        cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 0, 255), 2)
                
                # แสดงจำนวนการตรวจสอบที่ล้มเหลว
                failed_checks = wire_validation.get('failed_checks', [])
                if failed_checks:
                    cv2.putText(annotated_image, f"Failed: {len(failed_checks)} checks", (10, 60), 
                            cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 0, 255), 1)
            
        except Exception as e:
            self.logger.error(f"Error drawing sequence markers: {e}")

    def combine_dual_pcb_results_with_mapping(self, pcb_results, pcb_mapping):
        """
        Combine dual PCB results with serial mapping - Fixed PCB info preservation
        """
        try:
            # Determine detection method based on PCB results
            is_wire_detection = any(
                pcb_result and pcb_result.get('wire_validation') is not None 
                for pcb_result in pcb_results.values()
            )
            
            detection_method = 'dual_serial_wire_detection' if is_wire_detection else 'dual_serial_standard_detection'
            
            # Extract customer from project config
            customer = self._extract_customer_from_pcb_mapping(pcb_mapping)
            project_name = self._extract_project_from_pcb_mapping(pcb_mapping)
            
            # Basic combination
            total_detected_counts = {}
            all_detected_objects = []
            all_detected_colors = []
            
            # Wire validation summary for wire detection
            wire_validation_summary = {
                'pcb1_valid': False,
                'pcb2_valid': False, 
                'both_valid': False,
                'total_wires': 0,
                'color_distribution': {}
            }
            
            # ✅ ENHANCED: Preserve and enrich PCB mapping with additional info
            enhanced_pcb_mapping = {}
            
            for pcb_name, pcb_result in pcb_results.items():
                if pcb_result:
                    # Combine counts
                    for class_name, count in pcb_result.get('detected_counts', {}).items():
                        if class_name in total_detected_counts:
                            total_detected_counts[class_name] += count
                        else:
                            total_detected_counts[class_name] = count
                    
                    # Combine objects
                    for obj in pcb_result.get('detected_objects', []):
                        all_detected_objects.append(obj)
                    
                    # Wire validation (if applicable)
                    if is_wire_detection:
                        wire_valid = pcb_result.get('order_valid', False)
                        if pcb_name == 'pcb1':
                            wire_validation_summary['pcb1_valid'] = wire_valid
                        elif pcb_name == 'pcb2':
                            wire_validation_summary['pcb2_valid'] = wire_valid
                        
                        # Combine colors for wire detection
                        detected_colors = pcb_result.get('detected_colors', [])
                        all_detected_colors.extend(detected_colors)
                        wire_validation_summary['total_wires'] += len(detected_colors)
                    
                    # ✅ ENHANCED: Create enriched PCB mapping with result data
                    original_mapping = pcb_mapping.get(pcb_name, {})
                    enhanced_pcb_mapping[pcb_name] = {
                        # Original mapping data
                        'barcode': original_mapping.get('barcode', pcb_result.get('barcode', 'Unknown')),
                        'project': original_mapping.get('project', pcb_result.get('project', 'Unknown')),
                        'config': original_mapping.get('config', pcb_result.get('project_config', {})),
                        
                        # ✅ Additional enriched data from results
                        'customer': pcb_result.get('customer', customer),
                        'detection_method': pcb_result.get('detection_method', f'{pcb_name}_detection'),
                        'objects_found': pcb_result.get('total_objects', 0),
                        'validation_status': 'OK' if pcb_result.get('order_valid', True) else 'NG',
                        'processed': True
                    }
                else:
                    # ✅ Handle missing PCB results
                    original_mapping = pcb_mapping.get(pcb_name, {})
                    enhanced_pcb_mapping[pcb_name] = {
                        'barcode': original_mapping.get('barcode', 'N/A'),
                        'project': original_mapping.get('project', 'N/A'),
                        'config': original_mapping.get('config', {}),
                        'customer': 'N/A',
                        'detection_method': 'not_processed',
                        'objects_found': 0,
                        'validation_status': 'N/A',
                        'processed': False
                    }
            
            # Overall validation
            if is_wire_detection:
                wire_validation_summary['both_valid'] = (
                    wire_validation_summary['pcb1_valid'] and 
                    wire_validation_summary['pcb2_valid']
                )
                is_valid = wire_validation_summary['both_valid']
                
                # Color distribution for wire detection
                for color in all_detected_colors:
                    if color in wire_validation_summary['color_distribution']:
                        wire_validation_summary['color_distribution'][color] += 1
                    else:
                        wire_validation_summary['color_distribution'][color] = 1
            else:
                # Standard detection - check if any objects found
                is_valid = len(all_detected_objects) > 0
            
            # Get primary barcode for filename
            primary_barcode = enhanced_pcb_mapping.get('pcb1', {}).get('barcode', 'Dual_Serial')
            
            # Extract primary project config from first available PCB
            primary_project_config = {}
            for pcb_name in ['pcb1', 'pcb2']:
                pcb_config = enhanced_pcb_mapping.get(pcb_name, {}).get('config', {})
                if pcb_config:
                    primary_project_config = pcb_config
                    break
            
            # Create combined results with enhanced PCB mapping
            combined_results = {
                'timestamp': datetime.datetime.now().isoformat(),
                'barcode': primary_barcode,
                'project': project_name,
                'customer': customer,
                'project_config': primary_project_config,
                'detection_method': detection_method,
                'barcode_source': 'manual_scanner',
                
                # Results
                'detected_counts': total_detected_counts,
                'detected_objects': all_detected_objects,
                'is_valid': is_valid,
                'total_objects_detected': len(all_detected_objects),
                
                # ✅ ENHANCED: Use enriched PCB mapping instead of original
                'pcb_mapping': enhanced_pcb_mapping,
                
                # PCB results
                'pcb_results': pcb_results,
                'pcb1_objects': len(pcb_results.get('pcb1', {}).get('detected_objects', [])),
                'pcb2_objects': len(pcb_results.get('pcb2', {}).get('detected_objects', [])),
                'pcb_areas_processed': len([r for r in pcb_results.values() if r is not None]),
                
                # Wire detection specific (if applicable)
                'wire_validation_summary': wire_validation_summary if is_wire_detection else None,
                'detected_colors': all_detected_colors if is_wire_detection else [],
                
                # Validation details (for wire detection)
                'validation_details': {
                    'wire_sequence_pcb1': {
                        'required': 'Red < Yellow < Grey < Purple',
                        'detected': pcb_results.get('pcb1', {}).get('order_valid', False),
                        'valid': pcb_results.get('pcb1', {}).get('order_valid', False)
                    },
                    'wire_sequence_pcb2': {
                        'required': 'Red < Yellow < Grey < Purple',
                        'detected': pcb_results.get('pcb2', {}).get('order_valid', False),
                        'valid': pcb_results.get('pcb2', {}).get('order_valid', False)
                    }
                } if is_wire_detection else {},
                
                # Compatibility fields
                'color_valid': True,
                'color_name': None,
                'project_color': None,
                'hsv_values': {},
                'missing_components': []
            }
            
            return combined_results
            
        except Exception as e:
            self.logger.error(f"Error combining dual PCB results with mapping: {e}")
            return None   
        
    def _extract_customer_from_pcb_mapping(self, pcb_mapping):
        """Extract customer name from PCB mapping data"""
        try:
            # Check each PCB's config for customer info
            for pcb_name in ['pcb1', 'pcb2']:
                pcb_config = pcb_mapping.get(f'{pcb_name}_config', {})
                if pcb_config and pcb_config.get('customer'):
                    return pcb_config['customer']
            
            # Check each PCB's project info for customer hints
            for pcb_name in ['pcb1', 'pcb2']:
                pcb_project = pcb_mapping.get(f'{pcb_name}_project', '')
                if pcb_project:
                    if 'LNK' in pcb_project.upper():
                        return 'LNK'
                    elif 'AXC' in pcb_project.upper():
                        return 'AXC'
                    elif 'LDL' in pcb_project.upper():
                        return 'LDL'
            
            # Check barcodes for customer hints
            for pcb_name in ['pcb1', 'pcb2']:
                pcb_barcode = pcb_mapping.get(f'{pcb_name}_barcode', '')
                if pcb_barcode:
                    # Look for LNK pattern (typically starts with specific prefixes)
                    if any(prefix in pcb_barcode for prefix in ['10MDPI', 'LNK']):
                        return 'LNK'
                    elif 'AXC' in pcb_barcode.upper():
                        return 'AXC'
                    elif 'LDL' in pcb_barcode.upper():
                        return 'LDL'
            
            # Default fallback
            return 'AXC'
            
        except Exception as e:
            self.logger.error(f"Error extracting customer from PCB mapping: {e}")
            return 'AXC'

    def _extract_project_from_pcb_mapping(self, pcb_mapping):
        """Extract project name from PCB mapping data"""
        try:
            # Get first available project name
            for pcb_name in ['pcb1', 'pcb2']:
                pcb_project = pcb_mapping.get(f'{pcb_name}_project')
                if pcb_project and pcb_project != 'Unknown':
                    return pcb_project
            
            # Try to get from barcode mapping if project not directly available
            for pcb_name in ['pcb1', 'pcb2']:
                pcb_barcode = pcb_mapping.get(f'{pcb_name}_barcode', '')
                if pcb_barcode:
                    # Try to match barcode to known projects
                    project, project_config = self.config_manager.get_project_from_barcode(pcb_barcode)
                    if project:
                        return project
            
            # Fallback to generic name based on customer
            customer = self._extract_customer_from_pcb_mapping(pcb_mapping)
            return f"{customer} Dual Serial PCB Inspection"
            
        except Exception as e:
            self.logger.error(f"Error extracting project from PCB mapping: {e}")
            return 'Dual Serial PCB Inspection'
        
    def _get_project_config_from_barcode(self, barcode):
        """Get project configuration from barcode using config manager"""
        try:
            if not barcode or barcode in ['Unknown', 'N/A']:
                return None, {}
            
            project, project_config = self.config_manager.get_project_from_barcode(barcode)
            return project, project_config
            
        except Exception as e:
            self.logger.error(f"Error getting project config for barcode {barcode}: {e}")
            return None, {}
    
    def process_frame_with_context(self, image, customer, project_config):
        """
        Process frame with customer and project context for better component identification
        
        Args:
            image: Input image to process
            customer: Customer type (AXC, LNK, LDL)
            project_config: Project configuration dictionary
            
        Returns:
            tuple: (processed_image, detection_results)
        """
        try:
            # Run YOLO detection
            detection_results = self.run_detection_on_image(image)
            
            # Create processed image with annotations
            processed_image = image.copy()
            
            # Get customer-specific validation logic
            detected_objects = detection_results.get('detected_objects', [])
            detected_counts = detection_results.get('detected_counts', {})
            
            # Draw bounding boxes with customer-specific colors/labels
            for obj in detected_objects:
                bbox = obj.get('bbox', [])
                if len(bbox) == 4:
                    x1, y1, x2, y2 = [int(coord) for coord in bbox]
                    class_name = obj.get('class_name', 'Unknown')
                    confidence = obj.get('confidence', 0.0)
                    
                    # Customer-specific color coding
                    if customer == 'LNK':
                        # Wire detection colors
                        if class_name == 'Red':
                            color = (0, 0, 255)  # Red
                        elif class_name == 'Yellow':
                            color = (0, 255, 255)  # Yellow
                        elif class_name in ['Grey', 'Gray']:
                            color = (128, 128, 128)  # Grey
                        elif class_name == 'Purple':
                            color = (128, 0, 128)  # Purple
                        else:
                            color = (255, 255, 255)  # White for unknown
                    elif customer == 'AXC':
                        # Component detection colors
                        color = (0, 255, 0)  # Green for components
                    else:
                        # Default color
                        color = (255, 0, 0)  # Blue
                    
                    # Draw bounding box
                    cv2.rectangle(processed_image, (x1, y1), (x2, y2), color, 2)
                    cv2.putText(processed_image, f"{class_name}: {confidence:.2f}", 
                            (x1, y1-10), cv2.FONT_HERSHEY_SIMPLEX, 0.5, color, 1)
            
            # Validate based on customer type
            is_valid = self._validate_detection_by_customer(detected_counts, customer, project_config)
            
            # Create comprehensive results
            results = {
                'detected_objects': detected_objects,
                'detected_counts': detected_counts,
                'total_objects': len(detected_objects),
                'is_valid': is_valid,
                'customer': customer,
                'project_config': project_config,
                'timestamp': datetime.datetime.now().isoformat()
            }
            
            return processed_image, results
            
        except Exception as e:
            self.logger.error(f"Error processing frame with context: {e}")
            return image, {
                'detected_objects': [],
                'detected_counts': {},
                'total_objects': 0,
                'is_valid': False,
                'customer': customer,
                'project_config': project_config,
                'error': str(e)
            }    

    def _validate_detection_by_customer(self, detected_counts, customer, project_config):
        """Validate detection results based on customer type"""
        try:
            if customer == 'LNK':
                # LNK wire validation - check if required colors are present
                required_colors = project_config.get('required_colors', ['Red', 'Yellow', 'Grey', 'Purple'])
                return all(detected_counts.get(color, 0) > 0 for color in required_colors)
            
            elif customer == 'AXC':
                # AXC component validation - check if any components detected
                return sum(detected_counts.values()) > 0
            
            elif customer == 'LDL':
                # LDL component validation - check if spacers and stickers detected
                required_components = ['spacer', 'sticker']
                return all(detected_counts.get(comp, 0) > 0 for comp in required_components)
            
            else:
                # Default validation - any objects detected
                return sum(detected_counts.values()) > 0
                
        except Exception as e:
            self.logger.error(f"Error validating detection for customer {customer}: {e}")
            return False

    def get_component_display_name(self, component_name, customer):
        """Get display-friendly name for component based on customer"""
        try:
            if customer == 'AXC':
                # AXC component mapping
                axc_mapping = {
                    "rubber": "GASKET SPEAKER WALL D6310 E1",
                    "triangle": "SPEAKER",
                    "curved": "LIGHT GUIDE TOP CHASSIS", 
                    "screw": "SCREW TX6 DOME M2x5 8.8",
                    "black dome": "LENS FRESNEL NCL-10R",
                    "black rectangle": "GASKET MIC BACK D6310 E1",
                    "speaker": "SENSOR SEN66-SIN-T"
                }
                return axc_mapping.get(component_name, component_name.title())
            
            elif customer == 'LNK':
                # LNK wire mapping
                return f"{component_name} Wire"
            
            elif customer == 'LDL':
                # LDL component mapping
                return component_name.title()
            
            else:
                return component_name.title()
                
        except Exception as e:
            self.logger.error(f"Error getting display name for {component_name}: {e}")
            return component_name.title()

    def combine_standard_detection_results_with_mapping(self, pcb_results, scan_results, project_config):
        """Combine standard detection results with serial mapping information"""
        try:
            # Basic combination logic for standard detection
            total_detected_counts = {}
            all_detected_objects = []
            
            for pcb_name, pcb_result in pcb_results.items():
                if pcb_result:
                    # Add serial info to PCB result
                    serial = scan_results.get(f'{pcb_name}_barcode', 'Unknown')
                    pcb_result['serial_barcode'] = serial
                    pcb_result['serial_project'] = scan_results.get(f'{pcb_name}_project', 'Unknown')
                    
                    # Combine counts
                    for class_name, count in pcb_result.get('detected_counts', {}).items():
                        if class_name in total_detected_counts:
                            total_detected_counts[class_name] += count
                        else:
                            total_detected_counts[class_name] = count
                    
                    # Combine objects
                    for obj in pcb_result.get('detected_objects', []):
                        obj_copy = obj.copy()
                        obj_copy['pcb_source'] = pcb_name
                        obj_copy['pcb_serial'] = serial
                        all_detected_objects.append(obj_copy)
            
            # Determine overall validity
            primary_customer = project_config.get('primary_customer', 'AXC')
            is_valid = True  # Implement your validation logic here
            
            # Create combined results
            combined_results = {
                'timestamp': datetime.datetime.now().isoformat(),
                'barcode': scan_results.get('pcb1_barcode', 'Dual_Serial'),
                'project': 'Dual Serial PCB Inspection',
                'customer': 'Dual_Serial',
                'primary_customer': primary_customer,
                'project_config': project_config,
                'detection_method': 'dual_serial_standard_detection',
                
                # Results
                'detected_counts': total_detected_counts,
                'detected_objects': all_detected_objects,
                'is_valid': is_valid,
                'total_objects_detected': len(all_detected_objects),
                
                # Serial mapping info
                'pcb_mapping': {
                    'pcb1': {
                        'barcode': scan_results.get('pcb1_barcode'),
                        'project': scan_results.get('pcb1_project'),
                        'config': scan_results.get('pcb1_config')
                    },
                    'pcb2': {
                        'barcode': scan_results.get('pcb2_barcode'),
                        'project': scan_results.get('pcb2_project'),
                        'config': scan_results.get('pcb2_config')
                    }
                },
                'serial_mapping_summary': {
                    'pcb1_serial': scan_results.get('pcb1_barcode', 'Not scanned'),
                    'pcb2_serial': scan_results.get('pcb2_barcode', 'Not scanned'),
                    'both_scanned': bool(scan_results.get('pcb1_barcode') and scan_results.get('pcb2_barcode')),
                    'scan_timestamp': datetime.datetime.now().isoformat()
                },
                
                # PCB results
                'pcb_results': pcb_results,
                'pcb1_objects': len(pcb_results.get('pcb1', {}).get('detected_objects', [])),
                'pcb2_objects': len(pcb_results.get('pcb2', {}).get('detected_objects', [])),
                'pcb_areas_processed': len([r for r in pcb_results.values() if r is not None]),
                
                # Compatibility fields
                'color_valid': True,
                'color_name': None,
                'project_color': None,
                'hsv_values': {},
                'missing_components': []
            }
            
            return combined_results
            
        except Exception as e:
            self.logger.error(f"Error combining standard detection results with mapping: {e}")
            return None
        
    # def _process_wire_detection_area_enhanced(self, frame, crop_coords, area_name, barcode_data):
    #     """Enhanced wire detection processing for dual PCB"""
    #     try:
    #         # ใช้ PCBCropper สำหรับ crop และ resize
    #         pcb_name = area_name.lower()
            
    #         # ตั้งค่า coordinates ชั่วคราว
    #         original_coords = self.pcb_cropper.get_pcb_crop_coordinates(pcb_name)
    #         self.pcb_cropper.set_pcb_crop_coordinates(pcb_name, crop_coords)
            
    #         # Crop และ resize
    #         resized = self.pcb_cropper.crop_and_resize_pcb(frame, pcb_name)
            
    #         # Also get the original crop (without resize) for display
    #         original_crop = self.pcb_cropper.crop_pcb_area(frame, pcb_name)
            
    #         # คืนค่า coordinates เดิม
    #         if original_coords:
    #             self.pcb_cropper.set_pcb_crop_coordinates(pcb_name, original_coords)
            
    #         if resized is None:
    #             raise Exception(f"Failed to crop and resize {area_name}")
            
    #         # Predict with YOLO
    #         results = list(self.model(resized, stream=True, conf=self.confidence_threshold))
            
    #         # รับ class สีจาก YOLO และตรวจสอบลำดับ
    #         color_x1 = {}
    #         detected_colors = []
    #         detected_objects = []
    #         detected_counts = {}
            
    #         # Create annotated image for display
    #         annotated_image = resized.copy()
            
    #         # Get crop coordinates for drawing on original frame
    #         x, y, w, h = crop_coords
    #         height, width = frame.shape[:2]
            
    #         # ปรับพิกัดให้อยู่ในขอบเขตของภาพ
    #         x = max(0, min(x, width-1))
    #         y = max(0, min(y, height-1))
    #         w = min(w, width-x)
    #         h = min(h, height-y)
            
    #         for r in results:
    #             if r.boxes is not None:
    #                 for box in r.boxes:
    #                     class_id = int(box.cls[0])
                        
    #                     # ตรวจสอบว่า class_id อยู่ใน model.names หรือไม่
    #                     if class_id < len(self.model.names):
    #                         class_name = self.model.names[class_id]
    #                     else:
    #                         # ใช้ index_to_class แทน
    #                         class_name = self.index_to_class.get(class_id, f"Unknown_{class_id}")
                        
    #                     confidence = float(box.conf[0])
    #                     x1, y1, x2, y2 = map(int, box.xyxy[0])
                        
    #                     self.logger.debug(f"{area_name} - Class ID: {class_id}, Name: {class_name}, x1: {x1}, y1: {y1}, conf: {confidence:.2f}")
                        
    #                     detected_colors.append(class_name)
    #                     color_x1[class_name] = (x1, y1, x2, y2)
                        
    #                     # เก็บข้อมูล object
    #                     detected_objects.append({
    #                         'class_name': class_name,
    #                         'confidence': confidence,
    #                         'coordinates': (x1, y1, x2, y2)
    #                     })
                        
    #                     # นับจำนวน
    #                     if class_name in detected_counts:
    #                         detected_counts[class_name] += 1
    #                     else:
    #                         detected_counts[class_name] = 1
                        
    #                     # วาดกรอบบนภาพที่ resize แล้ว
    #                     cv2.rectangle(annotated_image, (x1, y1), (x2, y2), (0, 255, 0), 2)
    #                     cv2.putText(annotated_image, f"{class_name}: {confidence:.2f}", 
    #                             (x1, y1-10), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 255, 0), 1)
                        
    #                     # วาดกรอบบนภาพต้นฉบับ
    #                     orig_x1 = x + int(x1 * w / 240)
    #                     orig_y1 = y + int(y1 * h / 240)
    #                     orig_x2 = x + int(x2 * w / 240)
    #                     orig_y2 = y + int(y2 * h / 240)
                        
    #                     cv2.rectangle(frame, (orig_x1, orig_y1), (orig_x2, orig_y2), (255,255,255), 2)
    #                     cv2.putText(frame, class_name, (orig_x1, orig_y1-10), 
    #                             cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255,255,255), 2)

    #         self.logger.info(f"{area_name} - Detected colors with positions: {color_x1}")
            
    #         # ตรวจสอบว่ามีครบ 4 สี และเรียงลำดับ Red Yellow Grey Purple
    #         has_all_colors = all(color in color_x1 for color in self.wire_expected_order)
    #         correct_order = False
    #         order_valid = False  # เริ่มต้นเป็น False
            
    #         if has_all_colors:
    #             try:
    #                 # ตรวจสอบลำดับ x1: Red < Yellow < Grey < Purple
    #                 red_x1 = color_x1["Red"][0]
    #                 yellow_x1 = color_x1["Yellow"][0]
    #                 # Handle both "Grey" and "Gray" spellings
    #                 grey_x1 = color_x1.get("Grey", color_x1.get("Gray", (float('inf'), 0, 0, 0)))[0]
    #                 purple_x1 = color_x1["Purple"][0]
                    
    #                 # Check if Grey/Gray was found
    #                 if grey_x1 == float('inf'):
    #                     self.logger.warning(f"{area_name}: Grey/Gray color not found in detection")
    #                     correct_order = False
    #                     order_valid = False
    #                 else:
    #                     # Check correct sequence: Red < Yellow < Grey < Purple
    #                     if red_x1 < yellow_x1 < grey_x1 < purple_x1:
    #                         correct_order = True
    #                         order_valid = True
    #                         self.logger.info(f"{area_name}: Wire colors in correct order - Red({red_x1}) < Yellow({yellow_x1}) < Grey({grey_x1}) < Purple({purple_x1})")
    #                     else:
    #                         correct_order = False
    #                         order_valid = False
    #                         self.logger.warning(f"{area_name}: Wire colors order incorrect - Red({red_x1}), Yellow({yellow_x1}), Grey({grey_x1}), Purple({purple_x1})")
                            
    #                         # วาดกรอบผิดปกติ (สีแดง) เฉพาะสีที่ผิดลำดับ
    #                         order_list = [("Red", red_x1), ("Yellow", yellow_x1), ("Grey", grey_x1), ("Purple", purple_x1)]
    #                         for idx in range(1, len(order_list)):
    #                             if order_list[idx-1][1] >= order_list[idx][1]:
    #                                 cname = order_list[idx][0]
    #                                 if cname in color_x1:
    #                                     x1_err, y1_err, x2_err, y2_err = color_x1[cname]
                                        
    #                                     # วาดกรอบแดงบนภาพ resize
    #                                     cv2.rectangle(annotated_image, (x1_err, y1_err), (x2_err, y2_err), (0,0,255), 3)
    #                                     cv2.putText(annotated_image, f"Wrong: {cname}", (x1_err, y2_err+20), 
    #                                             cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0,0,255), 2)
                                        
    #                                     # วาดกรอบแดงบนภาพต้นฉบับ
    #                                     orig_x1 = x + int(x1_err * w / 240)
    #                                     orig_y1 = y + int(y1_err * h / 240)
    #                                     orig_x2 = x + int(x2_err * w / 240)
    #                                     orig_y2 = y + int(y2_err * h / 240)
    #                                     cv2.rectangle(frame, (orig_x1, orig_y1), (orig_x2, orig_y2), (0,0,255), 3)
    #                                     cv2.putText(frame, f"Wrong: {cname}", (orig_x1, orig_y2+20), 
    #                                             cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0,0,255), 2)
                                        
    #             except KeyError as ke:
    #                 self.logger.error(f"Missing color in detection for {area_name}: {ke}")
    #                 order_valid = False
    #                 correct_order = False
    #         else:
    #             order_valid = False
    #             missing_colors = [color for color in self.wire_expected_order if color not in color_x1]
    #             self.logger.warning(f"{area_name}: Missing wire colors: {missing_colors}")

    #         # แสดงผลสถานะบน frame พร้อม barcode
    #         status_y = y - 20 if y > 30 else y + h + 30
    #         if correct_order and has_all_colors:
    #             cv2.putText(frame, f"{area_name}: OK ({barcode_data})", (x, status_y), 
    #                     cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0,255,0), 2)
    #         else:
    #             cv2.putText(frame, f"{area_name}: NG ({barcode_data})", (x, status_y), 
    #                     cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0,0,255), 2)

    #         return {
    #             "pcb_name": area_name,
    #             "barcode": barcode_data,
    #             "detected_objects": detected_objects,
    #             "detected_counts": detected_counts,
    #             "processed_image": annotated_image,  # ภาพที่มี bounding boxes
    #             "original_crop": original_crop,      # ภาพ crop ต้นฉบับ (ไม่มี resize)
    #             "resized_crop": resized,            # ภาพที่ resize แล้วสำหรับ inference
    #             "total_objects": len(detected_objects),
    #             "timestamp": datetime.datetime.now().isoformat(),
    #             "crop_coordinates": crop_coords,
                
    #             # Wire detection specific
    #             "detected_colors": detected_colors,
    #             "has_all_colors": has_all_colors,
    #             "correct_order": correct_order,
    #             "order_valid": order_valid,  # This is the key field for validation
    #             "color_positions": color_x1,
    #             "wire_validation": {
    #                 "has_red": "Red" in color_x1,
    #                 "has_yellow": "Yellow" in color_x1,
    #                 "has_grey": "Grey" in color_x1 or "Gray" in color_x1,
    #                 "has_purple": "Purple" in color_x1,
    #                 "sequence_correct": correct_order,
    #                 "all_colors_detected": has_all_colors
    #             }
    #         }
            
    #     except Exception as e:
    #         self.logger.error(f"Error processing {area_name}: {str(e)}")
    #         return {
    #             "pcb_name": area_name,
    #             "barcode": barcode_data,
    #             "detected_objects": [],
    #             "detected_counts": {},
    #             "processed_image": None,
    #             "original_crop": None,
    #             "resized_crop": None,
    #             "total_objects": 0,
    #             "timestamp": datetime.datetime.now().isoformat(),
    #             "crop_coordinates": crop_coords,
                
    #             # Wire detection specific
    #             "detected_colors": [],
    #             "has_all_colors": False,
    #             "correct_order": False,
    #             "order_valid": False,
    #             "color_positions": {},
    #             "error": str(e),
    #             "wire_validation": {
    #                 "has_red": False,
    #                 "has_yellow": False,
    #                 "has_grey": False,
    #                 "has_purple": False,
    #                 "sequence_correct": False,
    #                 "all_colors_detected": False
    #             }
    #         }

    def _process_wire_detection_area_enhanced(self, frame, crop_coords, area_name, barcode_data):
        """Enhanced wire detection processing for dual PCB - ปรับปรุงการวาดกรอบ"""
        try:
            # ใช้ PCBCropper สำหรับ crop และ resize
            pcb_name = area_name.lower()
            
            # ตั้งค่า coordinates ชั่วคราว
            original_coords = self.pcb_cropper.get_pcb_crop_coordinates(pcb_name)
            self.pcb_cropper.set_pcb_crop_coordinates(pcb_name, crop_coords)
            
            # Crop และ resize
            resized = self.pcb_cropper.crop_and_resize_pcb(frame, pcb_name)
            original_crop = self.pcb_cropper.crop_pcb_area(frame, pcb_name)
            
            # คืนค่า coordinates เดิม
            if original_coords:
                self.pcb_cropper.set_pcb_crop_coordinates(pcb_name, original_coords)
            
            if resized is None:
                raise Exception(f"Failed to crop and resize {area_name}")
            
            # Predict with YOLO
            results = list(self.model(resized, stream=True, conf=self.confidence_threshold))
            
            # รับ class สีจาก YOLO และตรวจสอบลำดับ
            color_x1 = {}
            detected_colors = []
            detected_objects = []
            detected_counts = {}
            
            # Create annotated image for display
            annotated_image = resized.copy()
            
            # Get crop coordinates for drawing on original frame
            x, y, w, h = crop_coords
            height, width = frame.shape[:2]
            
            # ปรับพิกัดให้อยู่ในขอบเขตของภาพ
            x = max(0, min(x, width-1))
            y = max(0, min(y, height-1))
            w = min(w, width-x)
            h = min(h, height-y)
            
            for r in results:
                if r.boxes is not None:
                    for box in r.boxes:
                        class_id = int(box.cls[0])
                        
                        # ตรวจสอบว่า class_id อยู่ใน model.names หรือไม่
                        if class_id < len(self.model.names):
                            class_name = self.model.names[class_id]
                        else:
                            # ใช้ index_to_class แทน
                            class_name = self.index_to_class.get(class_id, f"Unknown_{class_id}")
                        
                        confidence = float(box.conf[0])
                        x1, y1, x2, y2 = map(int, box.xyxy[0])
                        
                        self.logger.debug(f"{area_name} - Class ID: {class_id}, Name: {class_name}, x1: {x1}, y1: {y1}, conf: {confidence:.2f}")
                        
                        detected_colors.append(class_name)
                        color_x1[class_name] = (x1, y1, x2, y2)
                        
                        # เก็บข้อมูล object
                        detected_objects.append({
                            'class_name': class_name,
                            'confidence': confidence,
                            'coordinates': (x1, y1, x2, y2)
                        })
                        
                        # นับจำนวน
                        if class_name in detected_counts:
                            detected_counts[class_name] += 1
                        else:
                            detected_counts[class_name] = 1
                        
                        # ✅ วาดกรอบเริ่มต้น (สีเทา) ก่อนการตรวจสอบ
                        cv2.rectangle(annotated_image, (x1, y1), (x2, y2), (128, 128, 128), 2)
                        cv2.putText(annotated_image, f"{class_name}: {confidence:.2f}", 
                                (x1, y1-10), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (128, 128, 128), 1)
                        
                        # วาดกรอบบนภาพต้นฉบับ (สีขาว)
                        orig_x1 = x + int(x1 * w / 240)
                        orig_y1 = y + int(y1 * h / 240)
                        orig_x2 = x + int(x2 * w / 240)
                        orig_y2 = y + int(y2 * h / 240)
                        
                        cv2.rectangle(frame, (orig_x1, orig_y1), (orig_x2, orig_y2), (255,255,255), 2)
                        cv2.putText(frame, class_name, (orig_x1, orig_y1-10), 
                                cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255,255,255), 2)

            self.logger.info(f"{area_name} - Detected colors with positions: {color_x1}")
            
            # ✅ ตรวจสอบ wire sequence โดยใช้ validate_wire_sequence_for_pcb_area ใหม่
            wire_validation = self.validate_wire_sequence_for_pcb_area(color_x1, area_name)
            
            # ✅ วาดกรอบสีตามผลการตรวจสอบ (แทนที่กรอบเทาเดิม)
            self.draw_incorrect_sequence_markers_on_image(annotated_image, color_x1, wire_validation)
            
            # ใช้ข้อมูลจาก wire_validation
            has_all_colors = wire_validation.get('has_all_colors', False)
            correct_order = wire_validation.get('sequence_correct', False)
            order_valid = wire_validation.get('sequence_correct', False)

            # แสดงผลสถานะบน frame พร้อม barcode
            status_y = y - 20 if y > 30 else y + h + 30
            if correct_order and has_all_colors:
                cv2.putText(frame, f"{area_name}: OK ({barcode_data})", (x, status_y), 
                        cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0,255,0), 2)
            else:
                cv2.putText(frame, f"{area_name}: NG ({barcode_data})", (x, status_y), 
                        cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0,0,255), 2)

            return {
                "pcb_name": area_name,
                "barcode": barcode_data,
                "detected_objects": detected_objects,
                "detected_counts": detected_counts,
                "processed_image": annotated_image,  # ภาพที่มี bounding boxes สีเขียว/แดง
                "original_crop": original_crop,
                "resized_crop": resized,
                "total_objects": len(detected_objects),
                "timestamp": datetime.datetime.now().isoformat(),
                "crop_coordinates": crop_coords,
                
                # Wire detection specific
                "detected_colors": detected_colors,
                "has_all_colors": has_all_colors,
                "correct_order": correct_order,
                "order_valid": order_valid,
                "color_positions": color_x1,
                "wire_validation": wire_validation  # เพิ่มข้อมูล validation ครบถ้วน
            }
            
        except Exception as e:
            self.logger.error(f"Error processing {area_name}: {str(e)}")
            return {
                "pcb_name": area_name,
                "barcode": barcode_data,
                "detected_objects": [],
                "detected_counts": {},
                "processed_image": None,
                "original_crop": None,
                "resized_crop": None,
                "total_objects": 0,
                "timestamp": datetime.datetime.now().isoformat(),
                "crop_coordinates": crop_coords,
                
                # Wire detection specific
                "detected_colors": [],
                "has_all_colors": False,
                "correct_order": False,
                "order_valid": False,
                "color_positions": {},
                "error": str(e),
                "wire_validation": {
                    "has_red": False,
                    "has_yellow": False,
                    "has_grey": False,
                    "has_purple": False,
                    "sequence_correct": False,
                    "all_colors_detected": False
                }
            }    

    def process_dual_pcb_wire_detection(self, full_image, barcode_data, project="AXC", project_config=None):
        """
        ประมวลผล PCB ทั้ง 2 ตัวแยกกันด้วยวิธี wire detection
        Args:
            full_image: ภาพต้นฉบับ
            barcode_data: ข้อมูล barcode
            project: ชื่อโปรเจค
            project_config: config ของโปรเจค
        Returns:
            tuple: (processed_frame, combined_detection_results)
        """
        try:
            # เก็บภาพต้นฉบับ
            processed_frame = full_image.copy()
            
            # PCB crop coordinates ใช้จาก PCBCropper
            pcb_coordinates = {
                'pcb1': self.pcb_cropper.get_pcb_crop_coordinates('pcb1'),
                'pcb2': self.pcb_cropper.get_pcb_crop_coordinates('pcb2')
            }
            
            # ตรวจสอบว่ามี coordinates หรือไม่
            if not pcb_coordinates['pcb1'] or not pcb_coordinates['pcb2']:
                # ใช้ default coordinates
                pcb_coordinates = {
                    'pcb1': (1458, 1357, 272, 155),  # PCB1 coordinates
                    'pcb2': (3560, 1322, 272, 155)   # PCB2 coordinates
                }
                
                # อัปเดตใน PCBCropper
                self.pcb_cropper.set_pcb_crop_coordinates('pcb1', pcb_coordinates['pcb1'])
                self.pcb_cropper.set_pcb_crop_coordinates('pcb2', pcb_coordinates['pcb2'])
            
            # ประมวลผล PCB แต่ละตัว
            pcb_results = {}
            
            for pcb_name, coords in pcb_coordinates.items():
                self.logger.info(f"Processing {pcb_name} with wire detection...")
                
                # ใช้ wire detection method (enhanced version ที่ใช้ PCBCropper)
                pcb_result = self._process_wire_detection_area_enhanced(
                    processed_frame, coords, pcb_name, barcode_data
                )
                
                if pcb_result:
                    pcb_results[pcb_name] = pcb_result
                    
                    # วาดกรอบบนภาพต้นฉบับเพื่อแสดง PCB area
                    x, y, w, h = coords
                    cv2.rectangle(processed_frame, (x, y), (x + w, y + h), (255, 0, 0), 3)
                    cv2.putText(processed_frame, f"{pcb_name.upper()}", 
                            (x, y - 10), cv2.FONT_HERSHEY_SIMPLEX, 1, (255, 0, 0), 2)
                    
                    # แสดงจำนวน objects ที่พบ
                    total_objects = pcb_result['total_objects']
                    order_status = "OK" if pcb_result['order_valid'] else "NG"
                    cv2.putText(processed_frame, f"Objects: {total_objects} ({order_status})", 
                            (x, y + h + 25), cv2.FONT_HERSHEY_SIMPLEX, 0.7, 
                            (0, 255, 0) if pcb_result['order_valid'] else (0, 0, 255), 2)
                else:
                    self.logger.warning(f"Failed to process {pcb_name}")
                    pcb_results[pcb_name] = None
            
            # รวมผลลัพธ์
            combined_results = self.combine_wire_detection_results(pcb_results, barcode_data, project, project_config)
            
            return processed_frame, combined_results
            
        except Exception as e:
            self.logger.error(f"Error in dual PCB wire detection: {e}")
            return full_image, None

    def combine_wire_detection_results(self, pcb_results, barcode_data, project, project_config):
        """รวมผลลัพธ์จาก PCB ทั้ง 2 ตัว สำหรับ wire detection"""
        try:
            # นับจำนวน objects รวม
            total_detected_counts = {}
            all_detected_objects = []
            all_detected_colors = []
            
            # Wire validation summary
            wire_validation_summary = {
                'pcb1_valid': False,
                'pcb2_valid': False,
                'both_valid': False,
                'total_wires': 0,
                'color_distribution': {}
            }
            
            for pcb_name, pcb_result in pcb_results.items():
                if pcb_result:
                    # รวมจำนวน
                    for class_name, count in pcb_result['detected_counts'].items():
                        if class_name in total_detected_counts:
                            total_detected_counts[class_name] += count
                        else:
                            total_detected_counts[class_name] = count
                    
                    # รวม objects
                    for obj in pcb_result['detected_objects']:
                        obj_copy = obj.copy()
                        obj_copy['pcb_source'] = pcb_name
                        all_detected_objects.append(obj_copy)
                    
                    # รวม colors
                    all_detected_colors.extend(pcb_result.get('detected_colors', []))
                    
                    # Wire validation
                    if pcb_name == 'pcb1':
                        wire_validation_summary['pcb1_valid'] = pcb_result.get('order_valid', False)
                    elif pcb_name == 'pcb2':
                        wire_validation_summary['pcb2_valid'] = pcb_result.get('order_valid', False)
                    
                    wire_validation_summary['total_wires'] += len(pcb_result.get('detected_colors', []))
            
            # Overall wire validation
            wire_validation_summary['both_valid'] = (
                wire_validation_summary['pcb1_valid'] and 
                wire_validation_summary['pcb2_valid']
            )
            
            # Color distribution
            for color in all_detected_colors:
                if color in wire_validation_summary['color_distribution']:
                    wire_validation_summary['color_distribution'][color] += 1
                else:
                    wire_validation_summary['color_distribution'][color] = 1
            
            # ตรวจสอบความถูกต้องตาม wire requirements
            is_valid = wire_validation_summary['both_valid']
            
            # สร้าง validation details สำหรับ wire detection
            validation_details = {
                'wire_sequence_pcb1': {
                    'required': 'Red < Yellow < Grey < Purple',
                    'detected': pcb_results.get('pcb1', {}).get('order_valid', False),
                    'valid': pcb_results.get('pcb1', {}).get('order_valid', False)
                },
                'wire_sequence_pcb2': {
                    'required': 'Red < Yellow < Grey < Purple',
                    'detected': pcb_results.get('pcb2', {}).get('order_valid', False),
                    'valid': pcb_results.get('pcb2', {}).get('order_valid', False)
                }
            }
            
            # สร้างผลลัพธ์รวม
            combined_results = {
                'timestamp': datetime.datetime.now().isoformat(),
                'barcode': barcode_data,
                'project': project,
                'customer': project_config.get('customer', 'LNK'),
                'project_config': project_config,
                'barcode_source': 'manual_scanner',
                'detection_method': 'dual_pcb_wire_detection',  # แก้ไขตรงนี้
                
                # ผลลัพธ์รวม
                'detected_counts': total_detected_counts,
                'detected_objects': all_detected_objects,
                'is_valid': is_valid,
                'validation_details': validation_details,
                
                # Wire detection specific
                'wire_validation_summary': wire_validation_summary,
                'detected_colors': all_detected_colors,
                
                # ผลลัพธ์แยกตาม PCB
                'pcb_results': pcb_results,
                'pcb1_objects': len(pcb_results.get('pcb1', {}).get('detected_objects', [])),
                'pcb2_objects': len(pcb_results.get('pcb2', {}).get('detected_objects', [])),
                
                # Color validation (ไม่ใช้สำหรับ wire detection)
                'project_color': None,
                'color_valid': True,
                'color_name': None,
                'hsv_values': {},
                
                # Summary
                'total_objects_detected': len(all_detected_objects),
                'pcb_areas_processed': len([r for r in pcb_results.values() if r is not None]),
                'missing_components': []
            }
            
            self.logger.info(f"Combined wire detection results: {len(all_detected_objects)} total objects, Valid: {is_valid}")
            return combined_results
            
        except Exception as e:
            self.logger.error(f"Error combining wire detection results: {e}")
            return None

    def process_dual_pcb_standard_detection(self, full_image, barcode_data, project="AXC", project_config=None):
        """
        ประมวลผล PCB ทั้ง 2 ตัวแยกกันด้วยวิธี standard detection - ใช้ PCBCropper
        """
        try:
            # ใช้ PCBCropper เพื่อประมวลผล
            return self.pcb_cropper.process_dual_pcb_detection(
                full_image, barcode_data, project, project_config
            )
            
        except Exception as e:
            self.logger.error(f"Error in dual PCB standard detection: {e}")
            return full_image, None
        
    def scan_barcode_with_timeout(self, timeout_seconds=10, progress_callback=None):
        """
        Continuously scan for barcode until found or timeout
        
        Args:
            timeout_seconds: Maximum time to scan for barcode
            progress_callback: Optional callback function to report progress
            
        Returns:
            Tuple of (barcode_data, project, project_config, success)
        """
        start_time = time.time()
        
        while (time.time() - start_time) < timeout_seconds:
            # Capture frame
            frame_full = self.picam2.capture_array()
            frame = cv2.resize(frame_full, self.resize_shape)
            
            # Convert RGBA to BGR if needed
            if frame.shape[2] == 4:
                frame = cv2.cvtColor(frame, cv2.COLOR_RGBA2BGR)
            
            # Convert to grayscale for barcode scanning
            gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
            
            try:
                results = self.barcode_decoder.decode(gray)
                if results:
                    dr = results[0]
                    barcode_data = dr.data
                    barcode_type = dr.symbology
                    x, y, w, h = dr.rect
                    # if you need polygon, you can reconstruct:
                    points = [(x, y), (x+w, y), (x+w, y+h), (x, y+h)]
            except Exception as err:
                self.logger.error(err)
                # Try to scan barcode instead of generic
                barcode_data, barcode_type, points = self.barcode_scanner.scan_barcode_with_preprocessing(gray)
                results = self.barcode_decoder.decode(gray)
                if results:
                    dr = results[0]
                    barcode_data = dr.data
                    barcode_type = dr.symbology
                    x, y, w, h = dr.rect
                    points = [(x, y), (x+w, y), (x+w, y+h), (x, y+h)]
                else:
                    barcode_data = None
                    barcode_type = None
                    points = None
                if barcode_data:
                    # Found barcode, get project info
                    project, project_config = self.config_manager.get_project_from_barcode(barcode_data)
                    self.logger.info(f"Barcode found: {barcode_data}, Project: {project}")
                    return barcode_data, project, project_config, True
                
                # Report progress if callback provided
                if progress_callback:
                    elapsed = time.time() - start_time
                    progress = (elapsed / timeout_seconds) * 100
                    progress_callback(progress)
            
            # Small delay to prevent excessive CPU usage
            time.sleep(0.1)
        
        # Timeout reached without finding barcode
        self.logger.warning("Barcode scan timeout reached")
        return None, None, None, False

    def scan_datamatrix_with_timeout(self, timeout_seconds=10, progress_callback=None):
        """
        Continuously scan for barcode until found or timeout
        
        Args:
            timeout_seconds: Maximum time to scan for barcode
            progress_callback: Optional callback function to report progress
            
        Returns:
            Tuple of (barcode_data, project, project_config, success)
        """
        start_time = time.time()
        
        while (time.time() - start_time) < timeout_seconds:
            # Capture frame
            frame_full = self.picam2.capture_array()
            frame = cv2.resize(frame_full, self.resize_shape)
            
            # Convert RGBA to BGR if needed
            if frame_full.shape[2] == 4:
                frame_full = cv2.cvtColor(frame_full, cv2.COLOR_RGBA2BGR)

            # Convert to grayscale for barcode scanning
                gray = cv2.cvtColor(frame_full, cv2.COLOR_BGR2GRAY)

            try:
                results = self.barcode_decoder.decode(frame_full)
                print(results)
                if results:
                    dr = results[0]
                    barcode_data = dr.data
                    barcode_type = dr.symbology
                    x, y, w, h = dr.rect
                    # if you need polygon, you can reconstruct:
                    points = [(x, y), (x+w, y), (x+w, y+h), (x, y+h)]
                    self.logger.info(f"Barcode found: {barcode_data}, Project: AXC")
                    return barcode_data, None, None, True
            except Exception as err:
                self.logger.error(err)
                # Try to scan barcode instead of generic
                barcode_data, barcode_type, points = self.barcode_scanner.scan_barcode_with_preprocessing(gray)
                results = self.barcode_decoder.decode(gray)
                if results:
                    dr = results[0]
                    barcode_data = dr.data
                    barcode_type = dr.symbology
                    x, y, w, h = dr.rect
                    points = [(x, y), (x+w, y), (x+w, y+h), (x, y+h)]
                else:
                    barcode_data = None
                    barcode_type = None
                    points = None
                if barcode_data:
                    # Found barcode, get project info
                    # project, project_config = self.config_manager.get_project_from_barcode(barcode_data)
                    self.logger.info(f"Barcode found: {barcode_data}, Project: AXC")
                    return barcode_data, None, None, True
                
                # Report progress if callback provided
                if progress_callback:
                    elapsed = time.time() - start_time
                    progress = (elapsed / timeout_seconds) * 100
                    progress_callback(progress)
            
            # Small delay to prevent excessive CPU usage
            time.sleep(0.1)
        
        # Timeout reached without finding barcode
        self.logger.warning("Barcode scan timeout reached")
        return None, None, None, False

    def process_frame_barcode_first(self, input_frame=None, barcode_timeout=10, progress_callback=None):
        """
        Process frame with barcode-first approach
        
        Args:
            input_frame: Optional input frame to process instead of capturing new one
            barcode_timeout: Timeout for barcode scanning in seconds
            progress_callback: Optional callback for barcode scanning progress
            
        Returns:
            Tuple of (processed frame, detection results, barcode_scan_result)
        """
        # Step 1: Try to scan barcode first (if not using input frame)
        if input_frame is None:
            self.logger.info("Starting barcode scan...")
            # LDL
            # barcode_data, project, project_config, barcode_success = self.scan_barcode_with_timeout(
            # AXC
            barcode_data, project, project_config, barcode_success = self.scan_datamatrix_with_timeout(
                barcode_timeout, progress_callback)
            
            if not barcode_success:
                # Return failure result for barcode scan
                return None, {
                    'timestamp': datetime.datetime.now().isoformat(),
                    'barcode_scan_failed': True,
                    'error_message': 'Failed to read barcode within timeout period'
                }, False
            
            # Capture final frame for object detection
            frame_full = self.picam2.capture_array()
            frame = cv2.resize(frame_full, self.resize_shape)
            # Convert RGBA to BGR if needed
            if frame.shape[2] == 4:
                frame = cv2.cvtColor(frame, cv2.COLOR_RGBA2BGR)
        else:
            # Use provided frame and try to find barcode in it
            frame = input_frame
            frame_full = input_frame  # Use same frame
            
            # Convert to grayscale for barcode scanning
            gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
            barcode_data, barcode_type, points = self.barcode_scanner.scan_barcode_with_preprocessing(gray)
            results = self.barcode_decoder.decode(gray)
            if results:
                dr = results[0]
                barcode_data = dr.data
                barcode_type = dr.symbology
                x, y, w, h = dr.rect
                points = [(x, y), (x+w, y), (x+w, y+h), (x, y+h)]
            else:
                barcode_data = None
                barcode_type = None
                points = None
            if not barcode_data:
                # Return failure if no barcode in provided frame
                return frame, {
                    'timestamp': datetime.datetime.now().isoformat(),
                    'barcode_scan_failed': True,
                    'error_message': 'No barcode detected in provided frame'
                }, False
            
            # Get project info
            project, project_config = self.config_manager.get_project_from_barcode(barcode_data)
        
        self.logger.info(f"Barcode scan successful: {barcode_data}")
        self.logger.debug("Starting object detection...")
        
        # Step 2: Now proceed with object detection
        return self._process_frame_with_barcode(frame, frame_full, barcode_data, project, project_config)

    def _process_frame_with_barcode(self, frame, frame_full, barcode_data, project, project_config):
        """Process frame with known barcode information"""
        if not self.ensure_model_ready():
            self.logger.error("Skipping frame processing: model not loaded")
            return frame, {
                'timestamp': datetime.datetime.now().isoformat(),
                'barcode': barcode_data,
                'project': project,
                'project_config': project_config,
                'is_valid': False,
                'detected_counts': {},
                'missing_components': [],
                'color_name': None,
                'project_color': None,
                'color_valid': False,
                'hsv_values': {},
                'error': 'model_not_loaded'
            }, False
        
        # Run object detection
        results = list(self.model(frame, stream=True, conf=self.confidence_threshold))

        # ตรวจสอบ customer/project type
        customer = project_config.get('customer', 'AXC')  # default เป็น AXC
        project_type = project_config.get('type', 'component_detection')  # default เป็น component detection
        
        # กำหนด detected_counts ตาม customer
        if customer == 'LDL':
            # Counters and storage - LDL Case
            detected_counts = {
                "spacer": 0,
                "sticker": 0,
                "label": 0
            }
        elif customer == 'AXC':
            # AXC component detection
            detected_counts = {
                "rubber": 0,
                "triangle": 0,
                "curved": 0,
                "screw": 0,
                "black dome": 0,
                "black rectangle": 0,
                "speaker": 0
            }
        elif customer == 'LNK':
            # LNK wire detection
            detected_counts = {
                "Red": 0,
                "Yellow": 0,
                "Grey": 0,
                "Purple": 0
            }
        else:
            detected_counts = {}
        
        # ตรวจสอบว่าเป็น LNK project ที่ใช้ dual PCB function
        if customer == 'LNK' and project_config.get('dual_pcb', False):
            # ใช้ dual PCB wire detection สำหรับ LNK
            self.logger.info(f"Using dual PCB wire detection for LNK project: {project}")
            
            # เรียกใช้ dual PCB wire detection
            processed_frame, detection_results = self.process_dual_pcb_wire_detection(
                frame_full, barcode_data, project, project_config
            )
            
            if detection_results:
                # Add missing hsv_values to detection_results
                if 'hsv_values' not in detection_results:
                    detection_results['hsv_values'] = {}
                return processed_frame, detection_results, True
            else:
                # fallback ถ้า dual PCB detection ล้มเหลว
                self.logger.warning("Dual PCB detection failed, falling back to single frame processing")
        
        # แก้ไขตรงนี้ - ประกาศตัวแปรก่อนใช้
        color_name = None
        hsv_values = {}  # เพิ่มบรรทัดนี้
        
        # Process detection results
        for r in results:
            for box in r.boxes:
                x1, y1, x2, y2 = map(int, box.xyxy[0])
                conf = box.conf[0]
                cls = int(box.cls[0])
                
                if customer == 'LDL':
                    # Skip low confidence label detections
                    if cls == self.class_indices["label"] and conf < 0.8:
                        continue
                        
                    # Count components - LDL
                    if cls == self.class_indices["spacer"]:
                        detected_counts["spacer"] += 1
                    elif cls == self.class_indices["sticker"]:
                        detected_counts["sticker"] += 1
                        # Detect color for LDL only (ใช้ color_detector)
                        w = int((x2 - x1) * 0.5)
                        h = int((y2 - y1) * 0.5)
                        crop_coords = (x1 + int(w * 0.5), y1 + int(h * 0.5), w, h)
                        bgr_color, hsv_color, color_name = self.color_detector.detect_dominant_color(frame, crop_coords)
                        hsv_values["sticker"] = hsv_color
                        self.logger.debug(f"LDL Detected Color: {color_name}, HSV: {hsv_color}")
                    elif cls == self.class_indices["label"]:
                        detected_counts["label"] += 1
                        
                elif customer == 'AXC':                        
                    # Count components - AXC                    
                    class_name = self.index_to_class.get(cls)
                    if class_name in detected_counts:
                        detected_counts[class_name] += 1
                        
                elif customer == 'LNK':
                    # Count wire colors - LNK (ไม่ใช้ color_detector)
                    class_name = self.index_to_class.get(cls)
                    if class_name in detected_counts:
                        detected_counts[class_name] += 1
                        self.logger.debug(f"LNK Detected wire color: {class_name}")

                # Draw bounding box
                class_name = [k for k, v in self.class_indices.items() if v == cls][0]
                color = self.color_classes[cls] if cls < len(self.color_classes) else (255, 255, 255)
                cv2.rectangle(frame, (x1, y1), (x2, y2), color, 2)
                cv2.putText(frame, class_name, (x1, y1 - 10), cv2.FONT_HERSHEY_SIMPLEX, 0.5, color, 2)
        
        # Display barcode info on frame
        cv2.putText(frame, f"SN:{barcode_data}-{customer}", (15, 70),
                cv2.FONT_HERSHEY_SIMPLEX, 1.2, (255, 255, 0), 2)
        
        # Validate components with the project configuration
        if customer == 'LNK':
            # LNK wire validation
            is_valid, missing_components, project_color = self.validate_lnk_wires(
                detected_counts, project_config)
        else:
            # Standard component validation for LDL/AXC
            is_valid, missing_components, project_color = self.validator.validate_components(
                detected_counts, project_config)
        
        # Check if color is valid (เฉพาะ LDL ที่ใช้ color_detector)
        color_valid = True  # default
        if customer == 'LDL' and project_color is not None and color_name is not None:
            color_valid = (color_name.lower() == project_color.lower())
        elif customer == 'LNK':
            # สำหรับ LNK ไม่ต้องตรวจสอบสีแยก เพราะใช้ wire sequence
            color_valid = True
        
        # Display validation results
        if is_valid:
            cv2.putText(frame, f'{customer} Components OK', (15, 35), cv2.FONT_HERSHEY_SIMPLEX, 1, (0, 255, 0), 2)
        else:
            if customer == 'LNK':
                result_text = 'Wire Sequence NG'
            else:
                result_text = 'Missing'
                for component in missing_components:
                    result_text += f' {component.capitalize()},'
                result_text = result_text[:-1]  # ตัดเครื่องหมาย comma ตัวสุดท้าย
            cv2.putText(frame, result_text, (15, 35), cv2.FONT_HERSHEY_SIMPLEX, 1, (0, 0, 255), 2)
        
        # Validate color if required (เฉพาะ LDL)
        if customer == 'LDL' and project_color is not None:
            if color_name is None:
                cv2.putText(frame, 'Color NG', (15, 105), cv2.FONT_HERSHEY_SIMPLEX, 1, (0, 0, 255), 2)
            elif color_name == project_color:
                cv2.putText(frame, f'Color OK ({project_color})', (15, 105), cv2.FONT_HERSHEY_SIMPLEX, 1, (0, 255, 0), 2)
            else:
                cv2.putText(frame, f'Color NG (Got: {color_name}, Expected: {project_color})', (15, 105), 
                        cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 0, 255), 2)
        
        # Compile detection results
        detection_results = {
            'timestamp': datetime.datetime.now().isoformat(),
            'barcode': barcode_data,
            'project': project,
            'customer': customer,  # เพิ่มข้อมูล customer
            'project_config': project_config,
            'is_valid': is_valid,
            'detected_counts': detected_counts,
            'missing_components': missing_components,
            'color_name': color_name,
            'project_color': project_color,
            'color_valid': color_valid,
            'hsv_values': hsv_values,
            'barcode_scan_failed': False
        }
        
        return frame, detection_results, True
    
    def validate_lnk_wires(self, detected_counts, project_config):
        """
        Validate LNK wire detection results
        Args:
            detected_counts: Dictionary of detected wire colors
            project_config: Project configuration
        Returns:
            Tuple of (is_valid, missing_components, project_color)
        """
        try:
            required_colors = project_config.get('required_colors', ['Red', 'Yellow', 'Grey', 'Purple'])
            sequence_required = project_config.get('wire_sequence_required', True)
            
            missing_components = []
            is_valid = True
            
            # ตรวจสอบว่ามีสีครบหรือไม่
            for color in required_colors:
                if detected_counts.get(color, 0) == 0:
                    missing_components.append(color)
                    is_valid = False
            
            # สำหรับ single frame detection ไม่ตรวจสอบ sequence (จะตรวจสอบใน dual PCB)
            if not sequence_required:
                # ตรวจสอบเฉพาะว่ามีสีครบหรือไม่
                pass
            
            self.logger.info(f"LNK wire validation: Valid={is_valid}, Missing={missing_components}")
            
            return is_valid, missing_components, None  # LNK ไม่มี project_color
            
        except Exception as e:
            self.logger.error(f"Error validating LNK wires: {e}")
            return False, required_colors, None
        
    def process_frame(self, input_frame=None):
        """Process a single frame from the camera or use provided frame"""
        # Use provided frame or capture a new one
        if not self.ensure_model_ready():
            self.logger.error("Skipping frame: model not loaded")
            return (input_frame if input_frame is not None else 
                    np.zeros((480, 640, 3), dtype=np.uint8)), {
                        'timestamp': datetime.datetime.now().isoformat(),
                        'barcode': None,
                        'project': None,
                        'project_config': {},
                        'is_valid': False,
                        'detected_counts': {},
                        'missing_components': [],
                        'color_name': None,
                        'project_color': None,
                        'color_valid': False,
                        'hsv_values': {},
                        'error': 'model_not_loaded'
                    }
        
        if input_frame is not None:
            frame = input_frame
        else:
            # Capture and resize frame
            frame_full = self.picam2.capture_array()
            frame = cv2.resize(frame_full, self.resize_shape)
            # Convert RGBA to BGR if needed
            if frame.shape[2] == 4:
                frame = cv2.cvtColor(frame, cv2.COLOR_RGBA2BGR)
        
        # Run object detection
        results = list(self.model(frame, stream=True, conf=self.confidence_threshold))
        
        # Default customer (แก้ไขจาก customer เป็น AXC)
        customer = 'AXC'
        
        # กำหนด detected_counts ตาม customer
        if customer == 'LDL':
            detected_counts = {
                "spacer": 0,
                "sticker": 0,
                "label": 0
            }
        elif customer == 'AXC':
            detected_counts = {
                "rubber": 0,
                "triangle": 0,
                "curved": 0,
                "screw": 0,
                "black dome": 0,
                "black rectangle": 0,
                "speaker": 0
            }
        elif customer == 'LNK':
            detected_counts = {
                "Red": 0,
                "Yellow": 0,
                "Grey": 0,
                "Purple": 0
            }
        else:
            detected_counts = {}

        barcode_frame = None
        color_name = None
        project = None
        project_config = None
        last_barcode_x1 = 9999
        hsv_values = {}
        
        # Process detection results
        for r in results:
            for box in r.boxes:
                x1, y1, x2, y2 = map(int, box.xyxy[0])
                conf = box.conf[0]
                cls = int(box.cls[0])
                
                if customer == 'LDL':
                    # Skip low confidence label detections
                    if cls == self.class_indices["label"] and conf < 0.8:
                        continue
                        
                    # Count components - LDL
                    if cls == self.class_indices["spacer"]:
                        detected_counts["spacer"] += 1
                    elif cls == self.class_indices["sticker"]:
                        detected_counts["sticker"] += 1
                        # Detect color
                        w = int((x2 - x1) * 0.5)
                        h = int((y2 - y1) * 0.5)
                        crop_coords = (x1 + int(w * 0.5), y1 + int(h * 0.5), w, h)
                        bgr_color, hsv_color, color_name = self.color_detector.detect_dominant_color(frame, crop_coords)
                        hsv_values["sticker"] = hsv_color
                        self.logger.debug(f"Detected Color: {color_name}, HSV: {hsv_color}")
                    elif cls == self.class_indices["label"]:
                        detected_counts["label"] += 1
                elif customer == 'AXC':                        
                    # Count components - AXC
                    class_name = self.index_to_class.get(cls)
                    if class_name in detected_counts:
                        detected_counts[class_name] += 1
                # Draw bounding box
                class_name = [k for k, v in self.class_indices.items() if v == cls][0]
                color = self.color_classes[cls]
                cv2.rectangle(frame, (x1, y1), (x2, y2), color, 2)
                cv2.putText(frame, class_name, (x1, y1 - 10), cv2.FONT_HERSHEY_SIMPLEX, 0.5, color, 2)
        
        # Process barcode if found
        barcode_data = None
        if barcode_frame:
            x1, y1, x2, y2 = barcode_frame
            
            # Extract and convert barcode region
            frame_barcode = frame[y1:y2, x1:x2]
            if frame_barcode.size > 0:  # Ensure valid crop
                gray = cv2.cvtColor(frame_barcode, cv2.COLOR_BGR2GRAY)
                
                # Scan barcode
                barcode_data, barcode_type, points = self.barcode_scanner.scan_barcode_with_preprocessing(gray)
                results = self.barcode_decoder.decode(gray)
                if results:
                    dr = results[0]
                    barcode_data = dr.data
                    barcode_type = dr.symbology
                    x, y, w, h = dr.rect
                    points = [(x, y), (x+w, y), (x+w, y+h), (x, y+h)]
                else:
                    barcode_data = None
                    barcode_type = None
                    points = None
                
                if barcode_data:
                    # Determine project from barcode
                    project, project_config = self.config_manager.get_project_from_barcode(barcode_data)
                    cv2.putText(frame, f"SN:{barcode_data}-{project}", (15, 70),
                            cv2.FONT_HERSHEY_SIMPLEX, 1.2, (255, 255, 0), 2)
                else:
                    project_config = {
                        "color": None,
                        "label_count": 2,
                        "spacer_count": 3
                    }
        else:
            # No barcode detected - use default config
            project_config = {
                "color": None,
                "label_count": 2,
                "spacer_count": 3
            }
        
        # Validate components with the project configuration
        is_valid, missing_components, project_color = self.validator.validate_components(
            detected_counts, project_config)
        
        # Check if color is valid
        color_valid = False
        if project_color is not None and color_name is not None:
            color_valid = (color_name.lower() == project_color.lower())
        
        # Display validation results
        if is_valid:
            cv2.putText(frame, 'Components OK', (15, 35), cv2.FONT_HERSHEY_SIMPLEX, 1, (0, 255, 0), 2)
        else:
            result_text = 'Missing'
            for component in missing_components:
                result_text += f' {component.capitalize()},'
            cv2.putText(frame, result_text[:-1], (15, 35), cv2.FONT_HERSHEY_SIMPLEX, 1, (0, 0, 255), 2)
        
        # Validate color if required
        if project_color is not None:
            if color_name is None:
                cv2.putText(frame, 'Color NG', (15, 105), cv2.FONT_HERSHEY_SIMPLEX, 1, (0, 0, 255), 2)
            elif color_name == project_color:
                cv2.putText(frame, f'Color OK ({project_color})', (15, 105), cv2.FONT_HERSHEY_SIMPLEX, 1, (0, 255, 0), 2)
            else:
                cv2.putText(frame, f'Color NG (Got: {color_name}, Expected: {project_color})', (15, 105), 
                        cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 0, 255), 2)
        
        # Compile detection results
        detection_results = {
            'timestamp': datetime.datetime.now().isoformat(),
            'barcode': barcode_data,
            'project': project,
            'project_config': project_config,  # Include full config in results
            'is_valid': is_valid,
            'detected_counts': detected_counts,
            'missing_components': missing_components,
            'color_name': color_name,
            'project_color': project_color,
            'color_valid': color_valid,
            'hsv_values': hsv_values
        }
        
        return frame, detection_results
    
    def save_inspection_image(self, frame, detection_results, frame_full):
        """
        Save inspection image with results
        
        Args:
            frame: Processed frame with annotations
            detection_results: Detection results dictionary
            
        Returns:
            Path to saved image or None
        """
        if not self.capture_enabled or self.capture_dir is None:
            return None
        
        try:
            # Create filename with timestamp and result
            timestamp = get_timestamp_str()
            barcode = detection_results['barcode'] or 'nobarcode'
            
            # Determine if the inspection passed
            color_valid = detection_results['color_valid'] if detection_results['project_color'] is not None else True
            is_valid = detection_results['is_valid'] and color_valid
            result_text = 'PASS' if is_valid else 'FAIL'
            
            filename = f"{timestamp}_{barcode}_{result_text}.jpg"
            filepath = os.path.join(self.capture_dir, filename)
            frame_full = cv2.cvtColor(frame_full, cv2.COLOR_RGBA2BGR)
                
            # Save full raw image
            cv2.imwrite(os.path.join(self.capture_dir, f"{timestamp}.jpg"), frame_full)
            # Add additional text to the image
            img_copy = frame.copy()
            
            # Add timestamp
            cv2.putText(img_copy, f"Time: {timestamp}", (10, frame.shape[0] - 60), 
                    cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 255, 255), 2)
            
            # Add project info
            project_text = f"Project: {detection_results['project'] or 'Unknown'}"
            cv2.putText(img_copy, project_text, (10, frame.shape[0] - 30), 
                    cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 255, 255), 2)
            
            # Save the image
            cv2.imwrite(filepath, img_copy)
            
            self.logger.info(f"Image saved to: {filepath}")
            return filepath
            
        except Exception as e:
            self.logger.error(f"Error saving inspection image: {e}")
            return None
        
    def enable_image_capture(self, capture_dir=None):
        """
        Enable saving inspection images
        
        Args:
            capture_dir: Directory to save images (if None, will use 'captures' subdirectory)
        """
        self.capture_enabled = True
        
        if capture_dir is None:
            # Use default directory
            self.capture_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "captures")
        else:
            self.capture_dir = capture_dir
            
        # Create the directory if it doesn't exist
        ensure_dir(self.capture_dir)
        
        self.logger.info(f"Image capture enabled. Saving to: {self.capture_dir}")

    def log_inspection_result(self, detection_results, image_path=None):
        """
        Log inspection result to database
        
        Args:
            detection_results: Detection results dictionary
            image_path: Path to saved image (optional)
        """
        if self.db_logger is None:
            return
        
        # Create component counts dictionary in required format
        component_counts = {}
        for component_type, actual_count in detection_results['detected_counts'].items():
            # Determine expected count based on component type and project
            expected_count = 0
            
            if component_type == 'spacer':
                expected_count = 3  # Always require 3 spacers
            elif component_type == 'label':
                if detection_results['project'] is not None:
                    _, label_count = self.config_manager.get_project_specs(detection_results['project'])
                    expected_count = label_count
                else:
                    expected_count = 2  # Default
            elif component_type == 'sticker':
                if detection_results['project_color'] is not None:
                    expected_count = 1
                else:
                    expected_count = 0
            
            component_counts[component_type] = {
                'expected': expected_count,
                'actual': actual_count
            }
        
        # Log to database
        self.db_logger.log_inspection(
            barcode=detection_results['barcode'],
            project=detection_results['project'],
            valid=detection_results['is_valid'],
            color_name=detection_results['color_name'],
            color_valid=detection_results['color_valid'],
            component_counts=component_counts,
            hsv_values=detection_results['hsv_values'],
            image_path=image_path,
            notes=None
        )
    
    def run(self):
        """Run the detection system continuously"""
        try:
            last_log_time = 0
            log_interval = 1.0  # Log at most once per second
            
            while True:
                # Process frame
                frame, detection_results = self.process_frame()
                
                # Show result
                cv2.imshow("Inspection System", frame)
                
                # Save image and log result at certain interval
                current_time = time.time()
                if current_time - last_log_time >= log_interval:
                    # Only log if we have a barcode or invalid components
                    if (detection_results['barcode'] is not None or 
                        not detection_results['is_valid'] or 
                        (detection_results['project_color'] is not None and not detection_results['color_valid'])):
                        
                        # Save image
                        image_path = self.save_inspection_image(frame, detection_results)
                        # del frame_full
                        # gc.collect()
                        # Log to database
                        self.log_inspection_result(detection_results, image_path)
                        
                        last_log_time = current_time
                
                # Exit on 'q' key
                if cv2.waitKey(1) & 0xFF == ord('q'):
                    break
        finally:
            self.cleanup()
    
    def cleanup(self):
        """Clean up resources"""
        cv2.destroyAllWindows()
        self.picam2.stop()