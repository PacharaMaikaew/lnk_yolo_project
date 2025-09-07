"""
PCB Image Cropping and Processing Module
Handles cropping of PCB areas from full images and YOLO inference
"""

import cv2
import numpy as np
import logging
import datetime
from typing import Dict, List, Tuple, Optional, Any

class PCBCropper:
    """Class for handling PCB area cropping and processing"""
    
    def __init__(self, detector=None):
        """
        Initialize PCB Cropper
        Args:
            detector: YoloDetectionSystem instance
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
        
        # AXC required component counts
        self.required_counts = {
            "rubber": 1,
            "triangle": 1,
            "curved": 4,
            "screw": 4,
            "black dome": 1,
            "black rectangle": 1,
            "speaker": 1
        }

    def crop_pcb_area(self, full_image: np.ndarray, pcb_name: str) -> Optional[np.ndarray]:
        """
        Condition 1: Crop PCB area only (no resize)
        Args:
            full_image: ภาพต้นฉบับ (numpy array)
            pcb_name: 'pcb1' หรือ 'pcb2'
        Returns:
            cropped_image: ภาพที่ crop แล้ว (original size) หรือ None ถ้าผิดพลาด
        """
        try:
            if pcb_name not in self.pcb_crop_coords:
                raise ValueError(f"Unknown PCB name: {pcb_name}")
            
            x, y, w, h = self.pcb_crop_coords[pcb_name]
            
            # ตรวจสอบขนาดภาพและพิกัด
            img_height, img_width = full_image.shape[:2]
            
            # ปรับพิกัดให้อยู่ในขอบเขตของภาพ
            x = max(0, min(x, img_width - 1))
            y = max(0, min(y, img_height - 1))
            w = min(w, img_width - x)
            h = min(h, img_height - y)
            
            if w <= 0 or h <= 0:
                raise ValueError(f"Invalid crop coordinates for {pcb_name}: "
                               f"x={x},y={y},w={w},h={h} for image size {img_width}x{img_height}")
            
            # Crop ภาพ (ไม่ resize)
            cropped = full_image[y:y+h, x:x+w]
            
            self.logger.info(f"Successfully cropped {pcb_name}: "
                           f"Original: {full_image.shape} -> Cropped: {cropped.shape}")
            
            return cropped
            
        except Exception as e:
            self.logger.error(f"Error cropping {pcb_name}: {e}")
            return None

    def resize_image(self, image: np.ndarray, target_size: Optional[Tuple[int, int]] = None) -> Optional[np.ndarray]:
        """
        Condition 2: Resize image to target size
        Args:
            image: ภาพที่ต้องการ resize
            target_size: ขนาดเป้าหมาย (width, height) หรือใช้ default
        Returns:
            resized_image: ภาพที่ resize แล้ว หรือ None ถ้าผิดพลาด
        """
        try:
            if image is None:
                raise ValueError("Input image is None")
            
            if target_size is None:
                target_size = self.target_size
            
            # Resize image
            resized = cv2.resize(image, target_size)
            
            self.logger.info(f"Successfully resized image: "
                           f"{image.shape} -> {resized.shape}")
            
            return resized
            
        except Exception as e:
            self.logger.error(f"Error resizing image: {e}")
            return None

    def crop_and_resize_pcb(self, full_image: np.ndarray, pcb_name: str) -> Optional[np.ndarray]:
        """
        Combined function: Crop และ resize PCB area สำหรับการ inference
        Args:
            full_image: ภาพต้นฉบับ (numpy array)
            pcb_name: 'pcb1' หรือ 'pcb2'
        Returns:
            resized_image: ภาพที่ crop และ resize แล้ว หรือ None ถ้าผิดพลาด
        """
        try:
            # Step 1: Crop
            cropped = self.crop_pcb_area(full_image, pcb_name)
            if cropped is None:
                return None
            
            # Step 2: Resize
            resized = self.resize_image(cropped)
            if resized is None:
                return None
            
            self.logger.info(f"Successfully cropped and resized {pcb_name}: "
                           f"{full_image.shape} -> {cropped.shape} -> {resized.shape}")
            
            return resized
            
        except Exception as e:
            self.logger.error(f"Error cropping and resizing {pcb_name}: {e}")
            return None

    def run_pcb_inference_via_detector(self, pcb_image: np.ndarray, pcb_name: str, 
                                      crop_coords: Tuple[int, int, int, int]) -> Optional[Dict[str, Any]]:
        """
        รัน YOLO inference ผ่าน detector.py แทนการทำเอง
        Args:
            pcb_image: ภาพ PCB ที่ crop และ resize แล้ว
            pcb_name: 'pcb1' หรือ 'pcb2'
            crop_coords: พิกัด crop ต้นฉบับ (x, y, w, h)
        Returns:
            dict: ผลลัพธ์การ inference หรือ None ถ้าผิดพลาด
        """
        try:
            if pcb_image is None or self.detector is None:
                return None
            
            # ใช้ detector method แทนการทำเอง
            if hasattr(self.detector, '_process_wire_detection_area_enhanced'):
                # ใช้ wire detection method จาก detector
                result = self.detector._process_wire_detection_area_enhanced(
                    pcb_image, crop_coords, pcb_name, ""  # barcode_data ว่าง
                )
                return result
            else:
                # ใช้ standard YOLO detection
                results = self.detector.model(pcb_image, stream=True, 
                                            conf=self.detector.confidence_threshold)
                
                detected_objects = []
                detected_counts = {}
                
                # สร้างสำเนาของภาพสำหรับการวาด bounding boxes
                annotated_image = pcb_image.copy()
                
                for r in results:
                    boxes = r.boxes
                    if boxes is not None:
                        for box in boxes:
                            class_id = int(box.cls[0])
                            class_name = self.detector.model.names[class_id]
                            confidence = float(box.conf[0])
                            x1, y1, x2, y2 = map(int, box.xyxy[0])
                            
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
                            
                            # วาด bounding box
                            cv2.rectangle(annotated_image, (x1, y1), (x2, y2), (0, 255, 0), 2)
                            cv2.putText(annotated_image, f"{class_name}: {confidence:.2f}", 
                                       (x1, y1-10), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 255, 0), 1)
                
                # สร้างผลลัพธ์
                pcb_result = {
                    'pcb_name': pcb_name,
                    'detected_objects': detected_objects,
                    'detected_counts': detected_counts,
                    'processed_image': annotated_image,
                    'original_crop': pcb_image,
                    'total_objects': len(detected_objects),
                    'timestamp': datetime.datetime.now().isoformat(),
                    'crop_coordinates': crop_coords
                }
                
                self.logger.info(f"{pcb_name} inference completed: {len(detected_objects)} objects detected")
                return pcb_result
                
        except Exception as e:
            self.logger.error(f"Error running inference for {pcb_name}: {e}")
            return None

    def process_dual_pcb_detection(self, full_image: np.ndarray, barcode_data: str, 
                                  project: str, project_config: Dict) -> Tuple[np.ndarray, Optional[Dict]]:
        """
        ประมวลผล PCB ทั้ง 2 ตัวแยกกัน - ใช้ detector.py สำหรับ inference
        Args:
            full_image: ภาพต้นฉบับ
            barcode_data: ข้อมูล barcode
            project: ชื่อโปรเจค
            project_config: config ของโปรเจค
        Returns:
            tuple: (processed_frame, combined_detection_results)
        """
        try:
            # Check if detector has wire detection method
            if hasattr(self.detector, 'process_dual_pcb_wire_detection'):
                # ใช้ wire detection method จาก detector.py
                return self.detector.process_dual_pcb_wire_detection(
                    full_image, barcode_data, project, project_config
                )
            
            # Fallback: Standard dual PCB processing
            # เก็บภาพต้นฉบับ
            processed_frame = full_image.copy()
            
            # ประมวลผล PCB แต่ละตัว
            pcb_results = {}
            
            for pcb_name in ['pcb1', 'pcb2']:
                self.logger.info(f"Processing {pcb_name}...")
                
                # Condition 1: Crop PCB area
                cropped_pcb = self.crop_pcb_area(full_image, pcb_name)
                
                if cropped_pcb is not None:
                    # Condition 2: Resize for inference
                    resized_pcb = self.resize_image(cropped_pcb)
                    
                    if resized_pcb is not None:
                        # ใช้ detector.py สำหรับ inference
                        crop_coords = self.pcb_crop_coords[pcb_name]
                        pcb_result = self.run_pcb_inference_via_detector(
                            resized_pcb, pcb_name, crop_coords
                        )
                        
                        if pcb_result:
                            pcb_results[pcb_name] = pcb_result
                            
                            # วาดกรอบบนภาพต้นฉบับเพื่อแสดง PCB area
                            x, y, w, h = crop_coords
                            cv2.rectangle(processed_frame, (x, y), (x + w, y + h), (255, 0, 0), 3)
                            cv2.putText(processed_frame, f"{pcb_name.upper()}", 
                                       (x, y - 10), cv2.FONT_HERSHEY_SIMPLEX, 1, (255, 0, 0), 2)
                            
                            # แสดงจำนวน objects ที่พบ
                            total_objects = pcb_result['total_objects']
                            cv2.putText(processed_frame, f"Objects: {total_objects}", 
                                       (x, y + h + 25), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 0, 0), 2)
                    else:
                        self.logger.warning(f"Failed to resize {pcb_name}")
                        pcb_results[pcb_name] = None
                else:
                    self.logger.warning(f"Failed to crop {pcb_name}")
                    pcb_results[pcb_name] = None
            
            # รวมผลลัพธ์
            combined_results = self.combine_pcb_results(pcb_results, barcode_data, project, project_config)
            
            return processed_frame, combined_results
            
        except Exception as e:
            self.logger.error(f"Error in dual PCB detection: {e}")
            return full_image, None

    def combine_pcb_results(self, pcb_results: Dict, barcode_data: str, 
                        project: str, project_config: Dict) -> Optional[Dict]:
        """รวมผลลัพธ์จาก PCB ทั้ง 2 ตัว"""
        try:
            # Check if using wire detection method
            is_wire_detection = any(
                pcb_result and pcb_result.get('detected_colors') is not None 
                for pcb_result in pcb_results.values()
            )
            
            if is_wire_detection:
                # ใช้ combine method จาก detector.py สำหรับ wire detection
                if hasattr(self.detector, 'combine_wire_detection_results'):
                    return self.detector.combine_wire_detection_results(
                        pcb_results, barcode_data, project, project_config
                    )
            
            # Standard component detection combining
            total_detected_counts = {}
            all_detected_objects = []
            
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
            
            # ตรวจสอบความถูกต้องตาม AXC requirements
            is_valid = True
            validation_details = {}
            
            for component, required in self.required_counts.items():
                detected = total_detected_counts.get(component, 0)
                validation_details[component] = {
                    'required': required,
                    'detected': detected,
                    'valid': detected >= required
                }
                if detected < required:
                    is_valid = False
            
            # สร้างผลลัพธ์รวม
            combined_results = {
                'timestamp': datetime.datetime.now().isoformat(),
                'barcode': barcode_data,
                'project': project,
                'customer': project_config.get('customer', 'AXC'),  # เพิ่ม customer
                'project_config': project_config,
                'barcode_source': 'manual_scanner',
                'detection_method': 'dual_pcb_inference',  # แก้ไขให้ชัดเจน
                
                # ผลลัพธ์รวม
                'detected_counts': total_detected_counts,
                'detected_objects': all_detected_objects,
                'is_valid': is_valid,
                'validation_details': validation_details,
                
                # ผลลัพธ์แยกตาม PCB
                'pcb_results': pcb_results,
                'pcb1_objects': len(pcb_results.get('pcb1', {}).get('detected_objects', [])),
                'pcb2_objects': len(pcb_results.get('pcb2', {}).get('detected_objects', [])),
                
                # Color validation
                'project_color': project_config.get('color') if project_config else None,
                'color_valid': True,
                'color_name': None,
                'hsv_values': {},  # เพิ่ม hsv_values
                
                # Summary
                'total_objects_detected': len(all_detected_objects),
                'pcb_areas_processed': len([r for r in pcb_results.values() if r is not None]),
                'missing_components': []  # เพิ่ม missing_components
            }
            
            self.logger.info(f"Combined results: {len(all_detected_objects)} total objects, Valid: {is_valid}")
            return combined_results
            
        except Exception as e:
            self.logger.error(f"Error combining PCB results: {e}")
            return None

    def get_pcb_crop_coordinates(self, pcb_name: str) -> Optional[Tuple[int, int, int, int]]:
        """
        Get crop coordinates for specific PCB
        Args:
            pcb_name: 'pcb1' หรือ 'pcb2'
        Returns:
            tuple: (x, y, w, h) หรือ None ถ้าไม่พบ
        """
        return self.pcb_crop_coords.get(pcb_name)

    def set_pcb_crop_coordinates(self, pcb_name: str, coordinates: Tuple[int, int, int, int]):
        """
        Set crop coordinates for specific PCB
        Args:
            pcb_name: 'pcb1' หรือ 'pcb2'
            coordinates: (x, y, w, h)
        """
        if pcb_name in ['pcb1', 'pcb2']:
            self.pcb_crop_coords[pcb_name] = coordinates
            self.logger.info(f"Updated {pcb_name} coordinates to {coordinates}")

    def update_target_size(self, width: int, height: int):
        """
        Update target resize dimensions
        Args:
            width: target width
            height: target height
        """
        self.target_size = (width, height)
        self.logger.info(f"Updated target size to {self.target_size}")

    def extract_pcb_areas_for_display(self, full_image: np.ndarray) -> Dict[str, np.ndarray]:
        """
        Extract PCB areas for display purposes (not for inference)
        ใช้ condition 1 (crop only) สำหรับการแสดงผล
        Args:
            full_image: ภาพต้นฉบับ
        Returns:
            dict: {'pcb1': image, 'pcb2': image}
        """
        pcb_images = {}
        
        for pcb_name in ['pcb1', 'pcb2']:
            try:
                # ใช้ condition 1: crop only
                cropped = self.crop_pcb_area(full_image, pcb_name)
                pcb_images[pcb_name] = cropped
                    
            except Exception as e:
                self.logger.error(f"Error extracting {pcb_name} for display: {e}")
                pcb_images[pcb_name] = None
        
        return pcb_images

    def prepare_pcb_for_inference(self, full_image: np.ndarray, pcb_name: str) -> Optional[np.ndarray]:
        """
        Prepare PCB image for inference using both conditions
        Args:
            full_image: ภาพต้นฉบับ
            pcb_name: 'pcb1' หรือ 'pcb2'
        Returns:
            prepared_image: ภาพที่พร้อมสำหรับ inference (240x240)
        """
        try:
            # Condition 1: Crop
            cropped = self.crop_pcb_area(full_image, pcb_name)
            if cropped is None:
                return None
            
            # Condition 2: Resize for inference
            resized = self.resize_image(cropped)
            if resized is None:
                return None
            
            return resized
            
        except Exception as e:
            self.logger.error(f"Error preparing {pcb_name} for inference: {e}")
            return None
        
    def process_dual_pcb_with_mapping(self, full_image, scan_results, project_config):
        """Process dual PCB with serial mapping"""
        try:
            # Get PCB coordinates
            pcb_coordinates = project_config.get('pcb_coordinates', {
                'pcb1': [1458, 1357, 272, 155],
                'pcb2': [3560, 1322, 272, 155]
            })
            
            pcb_results = {}
            
            for pcb_name, coords in pcb_coordinates.items():
                # Get serial for this PCB
                pcb_serial = scan_results.get(f'{pcb_name}_barcode', 'Unknown')
                
                self.logger.info(f"Processing {pcb_name} with serial: {pcb_serial}")
                
                # Process this PCB
                pcb_result = self.process_single_pcb_area(
                    full_image, coords, pcb_name, project_config
                )
                
                if pcb_result:
                    # Add serial mapping info
                    pcb_result['serial_barcode'] = pcb_serial
                    pcb_result['serial_project'] = scan_results.get(f'{pcb_name}_project', 'Unknown')
                    pcb_result['mapped_config'] = scan_results.get(f'{pcb_name}_config', {})
                    pcb_results[pcb_name] = pcb_result
            
            return pcb_results
            
        except Exception as e:
            self.logger.error(f"Error in dual PCB processing with mapping: {e}")
            return {}
        
    def process_single_pcb_area(self, full_image, coords, pcb_name, project_config):
        """Process a single PCB area for detection"""
        try:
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
            
            # Crop the PCB area
            cropped = full_image[y:y+h, x:x+w]
            
            if cropped is None or cropped.size == 0:
                self.logger.error(f"Failed to crop {pcb_name} area")
                return None
            
            # Resize for inference
            resized = cv2.resize(cropped, (240, 240))
            
            # Create annotated image copy for processed_image
            annotated_image = resized.copy()
            
            # Run YOLO inference
            results = list(self.detector.model(resized, stream=True, conf=self.detector.confidence_threshold))
            
            detected_objects = []
            detected_counts = {}
            
            for r in results:
                if r.boxes is not None:
                    for box in r.boxes:
                        class_id = int(box.cls[0])
                        
                        # Get class name
                        if class_id < len(self.detector.model.names):
                            class_name = self.detector.model.names[class_id]
                        else:
                            class_name = self.detector.index_to_class.get(class_id, f"Unknown_{class_id}")
                        
                        confidence = float(box.conf[0])
                        x1, y1, x2, y2 = map(int, box.xyxy[0])
                        
                        # Store object info
                        detected_objects.append({
                            'class_name': class_name,
                            'confidence': confidence,
                            'coordinates': (x1, y1, x2, y2),
                            'pcb_source': pcb_name
                        })
                        
                        # Count objects
                        if class_name in detected_counts:
                            detected_counts[class_name] += 1
                        else:
                            detected_counts[class_name] = 1
                        
                        # Draw bounding box on annotated image
                        cv2.rectangle(annotated_image, (x1, y1), (x2, y2), (0, 255, 0), 2)
                        cv2.putText(annotated_image, f"{class_name}: {confidence:.2f}", 
                                (x1, y1-10), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 255, 0), 1)
            
            result = {
                'pcb_name': pcb_name,
                'detected_objects': detected_objects,
                'detected_counts': detected_counts,
                'processed_image': annotated_image,  # ✅ Image with bounding boxes drawn
                'original_crop': cropped,           # ✅ Original cropped image (full size)
                'resized_crop': resized,           # ✅ Resized image used for inference (240x240)
                'total_objects': len(detected_objects),
                'timestamp': datetime.datetime.now().isoformat(),
                'crop_coordinates': coords
            }
            
            self.logger.info(f"Processed {pcb_name}: {len(detected_objects)} objects detected")
            return result
            
        except Exception as e:
            self.logger.error(f"Error processing {pcb_name} area: {e}")
            import traceback
            self.logger.error(f"Traceback: {traceback.format_exc()}")
            return None
        
    def process_dual_pcb_areas(self, full_image: np.ndarray, barcode_data: str, 
                            project: str, project_config: Dict) -> Dict:
        """Process dual PCB areas for standard detection"""
        try:
            # Get PCB coordinates
            pcb_coordinates = {
                'pcb1': [1458, 1357, 272, 155],
                'pcb2': [3560, 1322, 272, 155]
            }
            
            pcb_results = {}
            
            for pcb_name, coords in pcb_coordinates.items():
                self.logger.info(f"Processing {pcb_name} area")
                
                # Process this PCB area
                pcb_result = self.process_single_pcb_area(
                    full_image, coords, pcb_name, project_config
                )
                
                if pcb_result:
                    pcb_result['barcode'] = barcode_data
                    pcb_results[pcb_name] = pcb_result
            
            return pcb_results
            
        except Exception as e:
            self.logger.error(f"Error processing dual PCB areas: {e}")
            return {}