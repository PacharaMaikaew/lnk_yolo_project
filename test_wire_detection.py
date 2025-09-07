import cv2
import numpy as np
from ultralytics import YOLO
import os

class WireDetectionTest:
    def __init__(self):
        self.model = YOLO('best.pt')
        self.confidence_threshold = 0.5
        # กำหนดช่วงสี HSV สำหรับแต่ละสี
        self.color_ranges = {
            "Red": ((0, 70, 50), (10, 255, 255)),
            "Yellow": ((20, 100, 100), (30, 255, 255)), 
            "Gray": ((0, 0, 50), (180, 50, 200)),
            "Purple": ((130, 50, 50), (160, 255, 255))
        }
        
        self.expected_order = ["Red", "Yellow", "Grey", "Purple"]

    def process_image(self, image_path, crop_coords):
        """
        ประมวลผลภาพและตรวจสอบสายไฟ
        Args:
            image_path: path ของภาพ
            crop_coords: tuple (x,y,w,h) สำหรับ crop
        """
        # อ่านภาพ
        img = cv2.imread(image_path)
        if img is None:
            raise Exception(f"Could not read image: {image_path}")

        # ตรวจสอบขนาดภาพและพิกัด
        height, width = img.shape[:2]
        x, y, w, h = crop_coords
        
        # ปรับพิกัดให้อยู่ในขอบเขตของภาพ
        x = max(0, min(x, width-1))
        y = max(0, min(y, height-1))
        w = min(w, width-x)
        h = min(h, height-y)
        
        if w <= 0 or h <= 0:
            raise Exception(f"Invalid crop coordinates: x={x},y={y},w={w},h={h} for image size {width}x{height}")

        # Crop ภาพ
        cropped = img[y:y+h, x:x+w]
        
        # แสดงข้อมูลขนาดภาพเพื่อช่วยในการ debug
        print(f"Image size: {width}x{height}")
        print(f"Crop coordinates: x={x},y={y},w={w},h={h}")
        print(f"Cropped size: {cropped.shape}")

        # Resize เป็น 240x240
        resized = cv2.resize(cropped, (240, 240))
        
        # Predict ด้วย YOLO
        results = self.model(resized, stream=True, conf=self.confidence_threshold)
        
        color_x1 = {}
        detected_colors = []
        for r in results:
            boxes = r.boxes
            for box in boxes:
                class_id = int(box.cls[0])
                class_name = self.model.names[class_id]
                x1, y1, x2, y2 = map(int, box.xyxy[0])  
                print(f"Class: {class_name}, x1: {x1}, y1: {y1}")  

                detected_colors.append(class_name)
                # เก็บค่า x1 ตามชื่อสี
                color_x1[class_name] = (x1, y1, x2, y2)

                wire_roi = resized[y1:y2, x1:x2]
                cv2.rectangle(resized, (x1,y1), (x2,y2), (255,255,255), 2)
                cv2.putText(resized, class_name, (x1,y1-10), 
                           cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255,255,255), 2)
        print(f"ผลการตรวจสอบสีรอบนี้: {color_x1}")
        # ตรวจสอบจำนวนสี
        has_all_colors = all(color in color_x1 for color in self.expected_order)
        correct_order = False

        if has_all_colors:
            red_x1 = color_x1["Red"][0]
            yellow_x1 = color_x1["Yellow"][0]
            gray_x1 = color_x1["Gray"][0]
            purple_x1 = color_x1["Purple"][0]
            if red_x1 < yellow_x1 < gray_x1 < purple_x1:
                correct_order = True
                print("Wire colors are in correct x1 order: Red < Yellow < Gray < Purple")
                # ไม่ต้องวาดกรอบผิดปกติ
            else:
                print("Wire colors x1 order is NOT correct!")
                # วาด bounding box เฉพาะสีที่ผิดลำดับ
                order_list = [("Red", red_x1), ("Yellow", yellow_x1), ("Gray", gray_x1), ("Purple", purple_x1)]
                for idx in range(1, len(order_list)):
                    if order_list[idx-1][1] >= order_list[idx][1]:
                        cname = order_list[idx][0]
                        x1, y1, x2, y2 = color_x1[cname]
                        cv2.rectangle(resized, (x1, y1), (x2, y2), (0,0,255), 3)
                        cv2.putText(resized, f"Wrong: {cname}", (x1, y2+20), 
                                    cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0,0,255), 2)
        else:
            print("Not all required wire colors detected!")

        return {
            "processed_image": resized,
            "detected_colors": detected_colors,
            "has_all_colors": has_all_colors,
            "correct_order": correct_order,
            "color_x1": color_x1
        }

def main():
    test = WireDetectionTest()
    
    # ทดสอบทั้ง PCB1 และ PCB2
    test_cases = [
        ("ui_capture_20250902_110418.jpg", (1458,1357,272,155), "PCB1_wire"),
        ("ui_capture_20250902_110418.jpg", (3560,1322,272,155), "PCB2_wire")
    ]
    
    for img_path, coords, name in test_cases:
        print(f"\nTesting {name}...")
        try:
            result = test.process_image(img_path, coords)

            
            print(f"Detected colors: {result['detected_colors']}")
            print(f"Has all 4 colors: {result['has_all_colors']}")
            print(f"Correct color order: {result['correct_order']}")
            
            # บันทึกภาพผลลัพธ์
            cv2.imwrite(f"result_{name}.jpg", result["processed_image"])
            
        except Exception as e:
            print(f"Error processing {name}: {str(e)}")

if __name__ == "__main__":
    main()