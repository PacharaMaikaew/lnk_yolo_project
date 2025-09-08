import serial
import serial.tools.list_ports
import time 
import logging
import threading

class ManualBarcodeScanner:
    """Class for handling manual barcode scanner via serial port"""
    
    def __init__(self, config_manager):
        self.config_manager = config_manager
        self.logger = logging.getLogger(self.__class__.__name__)
        
        # Serial configuration
        self.serial_port = None
        self.serial_baudrate = 9600
        self.serial_timeout = 5

        if not self.logger:
            self.logger = logging.getLogger(__name__)
            handler = logging.StreamHandler()
            formatter = logging.Formatter('%(asctime)s %(name)s %(levelname)s %(message)s')
            handler.setFormatter(formatter)
            self.logger.addHandler(handler)
            self.logger.setLevel(logging.INFO)
        
    def set_serial_config(self, port, baudrate, timeout):
        """Set serial configuration"""
        self.serial_port = port
        self.baudrate = baudrate
        self.timeout = timeout
        
        self.logger.info(f"Serial config set: port={port}, baudrate={baudrate}, timeout={timeout}")
        
        # Test the connection
        try:
            import serial
            with serial.Serial(port, baudrate, timeout=1) as test_ser:
                self.logger.info(f"Serial port {port} test connection successful")
                return True
        except Exception as e:
            self.logger.error(f"Serial port {port} test connection failed: {e}")
            return False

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

    def wait_for_barcode_input(self, timeout_seconds=None):
        """
        Wait for barcode input with timeout
        
        Args:
            timeout_seconds: Maximum time to wait for input
            
        Returns:
            Tuple of (barcode_data, project, project_config, success)
        """
        try:
            import serial
            import time
            
            # Open serial connection
            with serial.Serial(
                port=self.serial_port,
                baudrate=self.baudrate,
                timeout=self.timeout,
                bytesize=serial.EIGHTBITS,
                parity=serial.PARITY_NONE,
                stopbits=serial.STOPBITS_ONE
            ) as ser:
                
                # Clear any existing data in buffer
                ser.reset_input_buffer()
                ser.reset_output_buffer()
                
                self.logger.info(f"Waiting for barcode input on {self.serial_port} (timeout: {timeout_seconds}s)")
                
                start_time = time.time()
                
                while (time.time() - start_time) < timeout_seconds:
                    # Check for available data
                    if ser.in_waiting > 0:
                        try:
                            # Read all available data
                            raw_data = ser.read(ser.in_waiting)
                            if raw_data:
                                # Decode the barcode data
                                barcode_text = raw_data.decode('utf-8', errors='ignore').strip()
                                
                                # Remove common scanner suffixes
                                barcode_text = barcode_text.replace('\r', '').replace('\n', '').strip()
                                
                                if barcode_text and len(barcode_text) > 3:
                                    self.logger.info(f"Received barcode: {barcode_text}")
                                    
                                    # Try to get project info
                                    try:
                                        project, project_config = self.config_manager.get_project_from_barcode(barcode_text)
                                        self.logger.info(f"Project found: {project}")
                                        return barcode_text, project, project_config, True
                                    except Exception as e:
                                        self.logger.warning(f"Error getting project info: {e}")
                                        return barcode_text, None, None, True
                                        
                        except Exception as read_error:
                            self.logger.error(f"Error reading from scanner: {read_error}")
                            continue
                    
                    # Short sleep to prevent excessive CPU usage
                    time.sleep(0.05)
                
                # Timeout reached
                self.logger.warning(f"Barcode scan timeout after {timeout_seconds} seconds")
                return None, None, None, False
                
        except Exception as e:
            self.logger.error(f"Error in barcode scanning: {e}")
            return None, None, None, False

    def test_scanner_connection(self):
        """Test scanner connection and configuration"""
        if not self.serial_port:
            self.logger.error("No serial port configured")
            return False
            
        try:
            # Test basic connection
            ser = serial.Serial(
                self.serial_port, 
                self.serial_baudrate, 
                timeout=2,
                bytesize=serial.EIGHTBITS,
                parity=serial.PARITY_NONE,
                stopbits=serial.STOPBITS_ONE
            )
            
            self.logger.info(f"Successfully connected to {self.serial_port}")
            self.logger.info(f"Port settings: {ser.baudrate} baud, timeout={ser.timeout}s")
            
            # Check if there's any existing data
            if ser.in_waiting > 0:
                existing_data = ser.read(ser.in_waiting)
                self.logger.info(f"Found existing data in buffer: {existing_data}")
            
            ser.close()
            return True
            
        except serial.SerialException as e:
            self.logger.error(f"Serial connection failed: {e}")
            return False
        except Exception as e:
            self.logger.error(f"Unexpected error testing connection: {e}")
            return False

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

    def debug_serial_communication(self, duration=10):
        """
        Debug method to monitor serial communication
        Args:
            duration: How long to monitor in seconds
        """
        if not self.serial_port:
            self.logger.error("No serial port configured")
            return
            
        try:
            ser = serial.Serial(
                self.serial_port, 
                self.serial_baudrate, 
                timeout=0.1,
                bytesize=serial.EIGHTBITS,
                parity=serial.PARITY_NONE,
                stopbits=serial.STOPBITS_ONE
            )
            
            self.logger.info(f"=== DEBUG: Monitoring {self.serial_port} for {duration} seconds ===")
            self.logger.info(f"Port settings: {ser.baudrate} baud, {ser.bytesize} bits, {ser.parity} parity, {ser.stopbits} stop bits")
            
            start_time = time.time()
            buffer = b''
            
            while (time.time() - start_time) < duration:
                if ser.in_waiting > 0:
                    chunk = ser.read(ser.in_waiting)
                    buffer += chunk
                    self.logger.info(f"DEBUG: Received {len(chunk)} bytes: {chunk}")
                    self.logger.info(f"DEBUG: As hex: {chunk.hex()}")
                    try:
                        decoded = chunk.decode('utf-8', errors='replace')
                        self.logger.info(f"DEBUG: As text: '{decoded}'")
                    except:
                        self.logger.info("DEBUG: Could not decode as UTF-8")
                
                time.sleep(0.1)
            
            ser.close()
            
            if buffer:
                self.logger.info(f"=== DEBUG: Total buffer content ===")
                self.logger.info(f"Raw bytes: {buffer}")
                self.logger.info(f"Hex: {buffer.hex()}")
                try:
                    decoded = buffer.decode('utf-8', errors='replace')
                    self.logger.info(f"As text: '{decoded}'")
                except:
                    self.logger.info("Could not decode total buffer as UTF-8")
            else:
                self.logger.info("=== DEBUG: No data received ===")
                
        except Exception as e:
            self.logger.error(f"DEBUG: Error monitoring serial: {e}")   
            
