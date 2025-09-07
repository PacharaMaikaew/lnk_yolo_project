import serial
import logging
import datetime

class ManualBarcodeScanner:
    """Class for handling manual barcode scanner via serial port"""
    
    def __init__(self, config_manager):
        self.config_manager = config_manager
        self.logger = logging.getLogger(self.__class__.__name__)
        
        # Serial configuration
        self.serial_port = None
        self.serial_baudrate = 9600
        self.serial_timeout = 5
        
    def set_serial_config(self, port='COM9', baudrate=9600, timeout=5):
        """
        กำหนดค่า serial port สำหรับ barcode scanner
        Args:
            port (str): Serial port เช่น 'COM3'
            baudrate (int): Baudrate เช่น 9600
            timeout (int): Timeout วินาที
        """
        self.serial_port = port
        self.serial_baudrate = baudrate
        self.serial_timeout = timeout
        self.logger.info(f"Set serial config: port={port}, baudrate={baudrate}, timeout={timeout}")

    def scan_barcode_from_serial(self, port=None, baudrate=None, timeout=None):
        """
        รับ barcode จาก handheld scanner ผ่าน serial port
        Args:
            port (str): Serial port เช่น 'COM3' (ถ้าไม่ระบุจะใช้ค่าที่ตั้งไว้)
            baudrate (int): Baudrate เช่น 9600
            timeout (int): Timeout วินาที
        Returns:
            Tuple (barcode_data, success)
        """
        # ใช้ค่าที่ตั้งไว้หรือค่าที่ส่งมา
        port = port or self.serial_port
        baudrate = baudrate or self.serial_baudrate
        timeout = timeout or self.serial_timeout
        
        if not port:
            self.logger.error("No serial port configured")
            return None, False
            
        try:
            ser = serial.Serial(port, baudrate, timeout=timeout)
            self.logger.info(f"Waiting for barcode from serial port {port}...")
            
            # อ่านข้อมูลจาก serial port
            barcode_data = ser.readline().decode('utf-8').strip()
            ser.close()
            
            if barcode_data:
                self.logger.info(f"Barcode received from serial: {barcode_data}")
                return barcode_data, True
            else:
                self.logger.warning("No barcode received from serial port.")
                return None, False
                
        except serial.SerialException as e:
            self.logger.error(f"Serial port error: {e}")
            return None, False
        except Exception as e:
            self.logger.error(f"Unexpected error: {e}")
            return None, False

    def scan_barcode_from_handheld(self, barcode_data):
        """
        ประมวลผล barcode ที่รับมาจาก handheld scanner
        Args:
            barcode_data (str): ข้อมูล barcode ที่รับมาจาก handheld
        Returns:
            Tuple (project, project_config, success)
        """
        try:
            # ตรวจสอบ barcode และดึงข้อมูลโปรเจค
            project, project_config = self.config_manager.get_project_from_barcode(barcode_data)
            self.logger.info(f"Barcode from handheld: {barcode_data}, Project: {project}")
            
            return project, project_config, True
            
        except Exception as e:
            self.logger.error(f"Error processing barcode {barcode_data}: {e}")
            return None, None, False

    def wait_for_barcode_input(self, timeout_seconds=30):
        """
        รอรับ barcode จาก serial port ภายในเวลาที่กำหนด
        Args:
            timeout_seconds (int): เวลารอสูงสุดเป็นวินาที
        Returns:
            Tuple (barcode_data, project, project_config, success)
        """
        if not self.serial_port:
            self.logger.error("No serial port configured")
            return None, None, None, False
            
        self.logger.info(f"Waiting for barcode input (timeout: {timeout_seconds}s)...")
        
        try:
            ser = serial.Serial(self.serial_port, self.serial_baudrate, timeout=timeout_seconds)
            
            # อ่านข้อมูลจาก serial port
            barcode_data = ser.readline().decode('utf-8').strip()
            ser.close()
            
            if barcode_data:
                self.logger.info(f"Barcode received: {barcode_data}")
                
                # ประมวลผล barcode
                project, project_config, success = self.scan_barcode_from_handheld(barcode_data)
                
                if success:
                    return barcode_data, project, project_config, True
                else:
                    return barcode_data, None, None, False
            else:
                self.logger.warning("Timeout waiting for barcode input")
                return None, None, None, False
                
        except Exception as e:
            self.logger.error(f"Error waiting for barcode: {e}")
            return None, None, None, False

    def is_serial_available(self):
        """
        ตรวจสอบว่า serial port สามารถใช้งานได้หรือไม่
        Returns:
            bool: True ถ้าใช้งานได้
        """
        if not self.serial_port:
            return False
            
        try:
            ser = serial.Serial(self.serial_port, self.serial_baudrate, timeout=1)
            ser.close()
            return True
        except:
            return False