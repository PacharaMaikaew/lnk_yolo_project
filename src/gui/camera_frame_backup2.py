#src/gui/camera_frame.py
import os
import tkinter as tk
from tkinter import ttk, messagebox
import cv2
import numpy as np
import threading
import queue
import time
import logging
import datetime
from PIL import Image, ImageTk
import serial.tools.list_ports

import sys
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from utils import open_file, ensure_dir, get_timestamp_str, format_iso_datetime
from detector import YoloDetectionSystem
from src.crop_image import PCBCropper

class_to_pn = {
    "rubber": "GASKET SPEAKER WALL D6310 E1 (AXC3112642LF)",
    "triangle": "SPEAKER (AXC3137396LF)",
    "curved": "LIGHT GUIDE TOP CHASSIS (AXC3174297LF)",
    "screw": "SCREW TX6 DOME M2x5 8.8 (AXC1026550LF)",
    "black dome": "LENS FRESNEL NCL-10R (AXC2312547LF)",
    "black rectangle": "GASKET MIC BACK D6310 E1 (AXC3113307LF)",
    "speaker": "SENSOR SEN66-SIN-T (AXC3015391LF)"
}

class CameraFrame(ttk.Frame):
    """Frame for displaying camera feed and detection results side-by-side"""
    
    def __init__(self, parent, detector: YoloDetectionSystem):
        super().__init__(parent, padding=10)
        self.parent = parent
        self.detector = detector        
        self.logger = logging.getLogger(self.__class__.__name__)

        # Manual scanner variables
        self.use_manual_scanner = tk.BooleanVar(value=False)
        self.selected_serial_port = tk.StringVar(value="")

        # Switch mode dual PCB
        self.use_dual_pcb_mode = tk.BooleanVar(value=False)

        # Create PCB cropper instance
        self.pcb_cropper = PCBCropper(detector=self.detector)

        # Create horizontal paned window for side-by-side layout
        self.paned_window = ttk.PanedWindow(self, orient=tk.HORIZONTAL)
        self.paned_window.pack(fill="both", expand=True)
        
        # Left panel for camera feed
        self.left_panel = ttk.Frame(self.paned_window)
        
        # Right panel for results
        self.right_panel = ttk.Frame(self.paned_window)
        
        # Add panels to paned window
        self.paned_window.add(self.left_panel, weight=3)  # Camera gets more space
        self.paned_window.add(self.right_panel, weight=1)  # Results panel
        
        # Frame for camera feed
        self.camera_frame = ttk.LabelFrame(self.left_panel, text="Camera Feed", padding=10)
        self.camera_frame.pack(fill="both", expand=True, padx=5, pady=5)
        
        # Camera canvas
        # self.canvas = tk.Canvas(self.camera_frame, bg="black")
        # self.canvas.pack(fill="both", expand=True)
        self.canvas = tk.Canvas(self.camera_frame, bg="black") 
        self.canvas.pack(fill="both", expand=True)  # เปลี่ยน fill="none", expand=False
        
        # Control frame below camera
        self.control_frame = ttk.Frame(self.left_panel, padding=5)
        self.control_frame.pack(fill="x", padx=5, pady=5)
        
        # Create control sections
        self._create_control_sections()
        
        # Results panel content
        self.results_frame = ttk.LabelFrame(self.right_panel, text="Inspection Results", padding=10)
        self.results_frame.pack(fill="both", expand=True, padx=5, pady=5)
        
        # Create results panel content
        self.create_results_panel()
        
        # Setup threading for camera feed
        self.queue = queue.Queue()
        self.thread = None
        self.stop_event = threading.Event()
        
        # Image capture settings
        self.capture_dir = "captures"
        ensure_dir(self.capture_dir)
        
        # Store the latest raw frame
        self.latest_raw_frame = None
        self.latest_detection_results = None
        
        self.last_result_popup = None
        
        # Barcode scanning popup reference
        self.barcode_popup = None
        self.barcode_scan_cancelled = False

    def _create_control_sections(self):
        """Create control sections with scanner mode selection"""
        # Top row - Scanner mode selection
        scanner_frame = ttk.LabelFrame(self.control_frame, text="Scanner Mode", padding=5)
        scanner_frame.pack(fill="x", pady=(0, 5))

        # Manual scanner checkbox
        self.manual_scanner_chk = ttk.Checkbutton(
            scanner_frame, 
            text="Use Manual Scanner (Serial)", 
            variable=self.use_manual_scanner,
            command=self._on_scanner_mode_change
        )
        self.manual_scanner_chk.pack(side="left", padx=5)

        # Serial port selection
        ttk.Label(scanner_frame, text="Port:").pack(side="left", padx=(20, 5))
        self.port_combo = ttk.Combobox(scanner_frame, textvariable=self.selected_serial_port, 
                                    width=10, state="readonly")
        self.port_combo.pack(side="left", padx=5)

        # Refresh ports button
        self.refresh_btn = ttk.Button(scanner_frame, text="Refresh", 
                                    command=self._refresh_serial_ports, width=8)
        self.refresh_btn.pack(side="left", padx=5)

        # Test connection button
        self.test_btn = ttk.Button(scanner_frame, text="Test", 
                                command=self._test_serial_connection, width=8)
        self.test_btn.pack(side="left", padx=5)

        # Connection status
        self.connection_status = ttk.Label(scanner_frame, text="Ready", foreground="blue")
        self.connection_status.pack(side="right", padx=5)

        # Processing Mode frame
        processing_frame = ttk.LabelFrame(self.control_frame, text="Processing Mode (Manual Scanner Only)", padding=5)
        processing_frame.pack(fill="x", pady=(5, 5))

        # Dual PCB mode checkbox
        self.dual_pcb_chk = ttk.Checkbutton(
            processing_frame, 
            text="Enable Dual PCB Processing", 
            variable=self.use_dual_pcb_mode,
            command=self._on_processing_mode_change
        )
        self.dual_pcb_chk.pack(side="left", padx=5)

        # NEW: Dual Serial Mode checkbox (replace button)
        self.use_dual_serial_mode = tk.BooleanVar(value=False)
        self.dual_serial_chk = ttk.Checkbutton(
            processing_frame, 
            text="Enable Dual Serial Mode", 
            variable=self.use_dual_serial_mode,
            command=self._on_dual_serial_mode_change,
            state="enabled"  # Initially enabled
        )
        self.dual_serial_chk.pack(side="left", padx=15)

        # Mode description label
        self.mode_description = ttk.Label(
            processing_frame, 
            text="Standard single image processing", 
            font=('', 9, 'italic'), 
            foreground="gray"
        )
        self.mode_description.pack(side="left", padx=(20, 5))

        # Bottom row - Action buttons
        action_frame = ttk.Frame(self.control_frame)
        action_frame.pack(fill="x", pady=5)
        
        # Start Inspection button (now handles both normal and dual serial modes)
        self.inference_btn = ttk.Button(action_frame, text="Start Inspection", 
                                    command=self.run_inspection_barcode_first)
        self.inference_btn.pack(side="left", padx=5)
        
        # Remove the old dual serial button - it's now a checkbox
        
        # Legacy inference button for backward compatibility
        self.legacy_inference_btn = ttk.Button(action_frame, text="Legacy Inference", 
                                            command=self.run_inference)
        self.legacy_inference_btn.pack(side="left", padx=5)
        
        # Capture button
        self.capture_btn = ttk.Button(action_frame, text="Capture Image", 
                                    command=self.capture_image)
        self.capture_btn.pack(side="left", padx=5)
        
        # Pause button
        self.paused = False
        self.pause_btn = ttk.Button(action_frame, text="Pause Feed", 
                                command=self.toggle_pause)
        self.pause_btn.pack(side="left", padx=5)

        # Initialize serial ports and UI state
        self._refresh_serial_ports()
        self._on_scanner_mode_change()

    def _on_processing_mode_change(self):
        """Handle processing mode change"""
        # Update the description when dual PCB mode changes
        self._update_mode_description()

    def _on_dual_serial_mode_change(self):
        """Handle dual serial mode change"""
        dual_serial_mode = self.use_dual_serial_mode.get()
        
        # Update mode description to show current configuration
        self._update_mode_description()
        
        # Log the mode change
        mode_text = "Dual Serial Mode" if dual_serial_mode else "Standard Mode"
        self.logger.info(f"Dual serial mode changed to: {mode_text}")

    def _update_mode_description(self):
        """Update the mode description label based on current settings"""
        dual_pcb_mode = self.use_dual_pcb_mode.get()
        dual_serial_mode = self.use_dual_serial_mode.get()
        
        if dual_serial_mode:
            description = "Dual Serial Mode: Scan 2 barcodes, map to PCB1 & PCB2, then inspect"
            color = "blue"
        elif dual_pcb_mode:
            description = "Dual PCB Mode: Crop PCB areas (1458,1357,272,155) & (3560,1322,272,155), resize to 240x240, run separate YOLO inference"
            color = "green"
        else:
            description = "Standard single image processing"
            color = "gray"
        
        self.mode_description.config(text=description, foreground=color)

    def _on_scanner_mode_change(self):
        """Handle scanner mode change"""
        manual_mode = self.use_manual_scanner.get()
        
        # Enable/disable serial port controls
        state = "normal" if manual_mode else "disabled"
        self.port_combo.config(state="readonly" if manual_mode else "disabled")
        self.refresh_btn.config(state=state)
        self.test_btn.config(state=state)
        
        # Enable/disable dual PCB mode checkbox (only for manual scanner)
        self.dual_pcb_chk.config(state="normal" if manual_mode else "disabled")
        
        # Enable/disable dual serial checkbox (only for manual scanner)
        if hasattr(self, 'dual_serial_chk'):
            self.dual_serial_chk.config(state="normal" if manual_mode else "disabled")
        
        # Reset modes if switching to camera mode
        if not manual_mode:
            self.use_dual_pcb_mode.set(False)
            self.use_dual_serial_mode.set(False)
            self._update_mode_description()
        
        # Update instruction text
        if manual_mode:
            self.connection_status.config(text="Manual mode selected", foreground="blue")
        else:
            self.connection_status.config(text="Camera mode selected", foreground="blue")

    def _refresh_serial_ports(self):
        """Refresh available serial ports"""
        try:
            ports = serial.tools.list_ports.comports()
            port_list = [port.device for port in ports]
            
            self.port_combo['values'] = port_list
            
            if port_list:
                if not self.selected_serial_port.get() or self.selected_serial_port.get() not in port_list:
                    self.selected_serial_port.set(port_list[0])
                self.connection_status.config(text=f"{len(port_list)} ports found", foreground="green")
            else:
                self.selected_serial_port.set("")
                self.connection_status.config(text="No ports found", foreground="orange")
                
        except Exception as e:
            self.logger.error(f"Error refreshing serial ports: {e}")
            self.connection_status.config(text="Error scanning ports", foreground="red")

    def _test_serial_connection(self):
        """Test connection to selected serial port"""
        if not self.selected_serial_port.get():
            messagebox.showwarning("No Port Selected", "Please select a serial port first.")
            return

        try:
            # Test connection
            import serial
            with serial.Serial(self.selected_serial_port.get(), 9600, timeout=1) as ser:
                self.connection_status.config(text="Connection OK", foreground="green")
                messagebox.showinfo("Connection Test", f"Successfully connected to {self.selected_serial_port.get()}")
                
        except Exception as e:
            self.connection_status.config(text="Connection failed", foreground="red")
            messagebox.showerror("Connection Test Failed", f"Failed to connect to {self.selected_serial_port.get()}:\n{str(e)}")

    def _on_scanner_mode_change(self):
        """Handle scanner mode change"""
        manual_mode = self.use_manual_scanner.get()
        
        # Enable/disable serial port controls
        state = "normal" if manual_mode else "disabled"
        self.port_combo.config(state="readonly" if manual_mode else "disabled")
        self.refresh_btn.config(state=state)
        self.test_btn.config(state=state)
        
        # Update instruction text
        if manual_mode:
            self.connection_status.config(text="Manual mode selected", foreground="blue")
        else:
            self.connection_status.config(text="Camera mode selected", foreground="blue")
    
    def create_results_panel(self):
        """Create the results panel with detailed information"""
        # Create a frame with a scrollbar
        result_frame = ttk.Frame(self.results_frame)
        result_frame.pack(fill="both", expand=True)
        
        # Add scrollbar
        scrollbar = ttk.Scrollbar(result_frame, orient="vertical")
        scrollbar.pack(side="right", fill="y")
        
        # Create a canvas for scrolling
        self.result_canvas = tk.Canvas(result_frame, yscrollcommand=scrollbar.set, highlightthickness=0)
        self.result_canvas.pack(side="left", fill="both", expand=True)
        scrollbar.config(command=self.result_canvas.yview)
        
        # Create a frame inside the canvas for content
        self.result_content = ttk.Frame(self.result_canvas)
        self.result_window = self.result_canvas.create_window((0, 0), window=self.result_content, anchor="nw")
        
        # Configure scroll region when frame size changes
        self.result_content.bind("<Configure>", self._on_frame_configure)
        self.result_canvas.bind("<Configure>", self._on_canvas_configure)
        
        # Status frame at the top (use tk.Frame instead of ttk.Frame for background color)
        self.status_frame = tk.Frame(self.result_content, padx=5, pady=5)
        self.status_frame.pack(fill="x", pady=5)
        
        # Create a result indicator (initially empty) - use tk.Label for background color
        self.result_indicator = tk.Label(self.status_frame, text="No Inspection Run", 
                                        font=('', 16, 'bold'), fg="gray", 
                                        anchor="center")
        self.result_indicator.pack(fill="x", pady=10)
        
        # Basic information section
        self.info_frame = ttk.LabelFrame(self.result_content, text="Inspection Details", padding=10)
        self.info_frame.pack(fill="x", pady=5)
        
        # Time
        ttk.Label(self.info_frame, text="Time:").grid(row=0, column=0, sticky="w", padx=5, pady=2)
        self.time_var = tk.StringVar(value="--")
        ttk.Label(self.info_frame, textvariable=self.time_var).grid(row=0, column=1, sticky="w", padx=5, pady=2)
        
        # Barcode
        ttk.Label(self.info_frame, text="Barcode:").grid(row=1, column=0, sticky="w", padx=5, pady=2)
        self.barcode_var = tk.StringVar(value="--")
        ttk.Label(self.info_frame, textvariable=self.barcode_var).grid(row=1, column=1, sticky="w", padx=5, pady=2)
        
        # Project
        ttk.Label(self.info_frame, text="Project:").grid(row=2, column=0, sticky="w", padx=5, pady=2)
        self.project_var = tk.StringVar(value="--")
        ttk.Label(self.info_frame, textvariable=self.project_var).grid(row=2, column=1, sticky="w", padx=5, pady=2)
        
        # Configure the info frame columns
        self.info_frame.columnconfigure(0, weight=1)
        self.info_frame.columnconfigure(1, weight=2)
        
        # Component counts section
        self.counts_frame = ttk.LabelFrame(self.result_content, text="Component Counts", padding=10)
        self.counts_frame.pack(fill="x", pady=5)
        
        # Configure the counts frame columns
        self.counts_frame.columnconfigure(0, weight=1)
        self.counts_frame.columnconfigure(1, weight=1)
        
        # Add placeholder text to ensure the frame shows up
        ttk.Label(self.counts_frame, text="No inspection data").grid(row=0, column=0, columnspan=2, padx=5, pady=10)
        
        # Color validation section (initially created but not packed)
        self.color_frame = ttk.LabelFrame(self.result_content, text="Color Validation", padding=10)
        
        # Configure the color frame columns
        self.color_frame.columnconfigure(0, weight=1)
        self.color_frame.columnconfigure(1, weight=1)
        
        # Add placeholder text to ensure the frame is properly configured
        ttk.Label(self.color_frame, text="No color validation data").grid(row=0, column=0, columnspan=2, padx=5, pady=10)
        
        # Image section
        self.image_frame = ttk.LabelFrame(self.result_content, text="Last Inspection Image", padding=10)
        self.image_frame.pack(fill="x", pady=5)
        
        # Image display
        self.image_label = ttk.Label(self.image_frame, text="No inspection image available")
        self.image_label.pack(fill="both", expand=True, pady=10)
        
        # View image button (initially disabled)
        self.view_image_btn = ttk.Button(self.image_frame, text="View Full Image", 
                                        command=self.view_last_image, state="disabled")
        self.view_image_btn.pack(pady=5)
        
        # Initialize last_image_path to None
        self.last_image_path = None
    
    def _on_frame_configure(self, event):
        """Update scroll region when the inner frame changes size"""
        self.result_canvas.configure(scrollregion=self.result_canvas.bbox("all"))
    
    def _on_canvas_configure(self, event):
        """Resize the inner frame when the canvas changes size"""
        self.result_canvas.itemconfig(self.result_window, width=event.width)
    
    def start(self):
        """Start camera feed"""
        if self.thread is None:
            self.stop_event.clear()
            self.thread = threading.Thread(target=self.update_feed)
            self.thread.daemon = True
            self.thread.start()
            self.check_queue()
    
    def stop(self):
        """Stop camera feed"""
        if self.thread is not None:
            self.stop_event.set()
            self.thread.join()
            self.thread = None
    
    def update_feed(self):
        """Background thread for updating camera feed (raw feed only, no inference)"""
        try:
            while not self.stop_event.is_set():
                if not self.paused:
                    # Get raw frame without processing
                    frame_full = self.detector.picam2.capture_array()
                    
                    # Resize frame
                    resize_shape = self.detector.resize_shape
                    frame = cv2.resize(frame_full, resize_shape)
                    
                    # Convert to RGB for Tkinter
                    frame = cv2.cvtColor(frame, cv2.COLOR_RGBA2BGR)
                    frame_rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                    
                    # Store the latest frame for inference
                    self.latest_raw_frame = frame
                    self.latest_frame_full = frame_full

                    # Put in queue for main thread to display
                    self.queue.put((frame_rgb, None))
                
                # Sleep to control frame rate
                time.sleep(0.03)  # ~30 FPS
        except Exception as e:
            self.logger.error(f"Error in camera feed thread: {e}")
    
    def check_queue(self):
        """Check queue for new frames"""
        try:
            # Get all queued frames, display only the latest
            latest_frame = None
            latest_results = None
            
            while not self.queue.empty():
                latest_frame, latest_results = self.queue.get_nowait()
            
            if latest_frame is not None:
                # Resize to fit canvas
                canvas_width = self.canvas.winfo_width()
                canvas_height = self.canvas.winfo_height()
                
                if canvas_width > 1 and canvas_height > 1:
                    # Aspect ratio preserving resize
                    h, w = latest_frame.shape[:2]
                    ratio = min(canvas_width / w, canvas_height / h)
                    new_size = (int(w * ratio), int(h * ratio))
                    
                    resized = cv2.resize(latest_frame, new_size)
                    
                    # Convert to PhotoImage
                    img = Image.fromarray(resized)
                    self.photo = ImageTk.PhotoImage(image=img)
                    
                    # Update canvas
                    self.canvas.create_image(canvas_width // 2, canvas_height // 2, 
                                           image=self.photo, anchor=tk.CENTER)
                
                # Update results panel if we have results
                if latest_results:
                    self.update_results_panel(latest_results)
                    self.latest_detection_results = latest_results
            
        except Exception as e:
            self.logger.error(f"Error in GUI update: {e}")
        
        # Schedule next check
        if not self.stop_event.is_set():
            self.parent.after(30, self.check_queue)

    def create_barcode_scanning_popup(self):
        """Create popup that shows barcode scanning in progress"""
        # Create popup window
        popup = tk.Toplevel(self)
        popup.title("Scanning Barcode")
        
        # Adjust size based on scanner mode
        if self.use_manual_scanner.get():
            popup.geometry("500x400")  # เพิ่มความสูงเพื่อรองรับข้อมูลเพิ่มเติม
        else:
            popup.geometry("400x200")
        
        popup.resizable(False, False)
        
        # Make it appear on top
        popup.transient(self.parent)
        popup.grab_set()
        
        # Center in screen
        popup.update_idletasks()
        screen_width = popup.winfo_screenwidth()
        screen_height = popup.winfo_screenheight()
        x = (screen_width - popup.winfo_width()) // 2
        y = (screen_height - popup.winfo_height()) // 2
        popup.geometry(f"+{x}+{y}")
        
        # Add content
        ttk.Label(popup, text="Scanning for Barcode...", font=('', 14, 'bold')).pack(pady=15)
        
        # Scanner mode indicator
        scanner_mode = "Manual Scanner (Serial)" if self.use_manual_scanner.get() else "Camera Scanner"
        self.scanner_mode_var = tk.StringVar(value=f"Mode: {scanner_mode}")
        ttk.Label(popup, textvariable=self.scanner_mode_var, font=('', 10, 'italic')).pack(pady=5)
        
        # Show processing mode for manual scanner
        if self.use_manual_scanner.get():
            # Show current processing mode
            if self.use_dual_serial_mode.get():
                processing_mode = "Dual Serial Mode"
                processing_color = "blue"
                processing_desc = "Will prompt for 2 barcode scans after this scan"
            elif self.use_dual_pcb_mode.get():
                processing_mode = "Dual PCB Processing"
                processing_color = "green" 
                processing_desc = "Will crop and process 2 PCB areas"
            else:
                processing_mode = "Standard Processing"
                processing_color = "black"
                processing_desc = "Standard single image processing"
            
            ttk.Label(popup, text=f"Processing: {processing_mode}", 
                    font=('', 10, 'bold'), foreground=processing_color).pack(pady=2)
            
            # Show processing description
            ttk.Label(popup, text=processing_desc, 
                    font=('', 9), foreground="gray").pack(pady=2)
            
            # Show serial port info
            port_info = f"Serial Port: {self.selected_serial_port.get()}"
            ttk.Label(popup, text=port_info, font=('', 10), foreground="blue").pack(pady=2)
            
            # Show PCB coordinates if dual PCB mode (not dual serial)
            if self.use_dual_pcb_mode.get() and not self.use_dual_serial_mode.get():
                coord_info = "PCB1: (1458,1357,272,155) | PCB2: (3560,1322,272,155)"
                ttk.Label(popup, text=coord_info, font=('', 8), foreground="gray").pack(pady=2)
        
        # Progress bar with time indication
        self.barcode_progress = ttk.Progressbar(popup, mode="determinate", length=350)
        self.barcode_progress.pack(pady=10, padx=20)
        
        # Time remaining label
        if self.use_manual_scanner.get():
            if self.use_dual_serial_mode.get():
                timeout_time = "Step 1: Single barcode scan first"
            else:
                timeout_time = "No timeout - waiting for scan..."
        else:
            timeout_time = "10 seconds remaining"
        
        self.time_remaining_var = tk.StringVar(value=timeout_time)
        ttk.Label(popup, textvariable=self.time_remaining_var, font=('', 11)).pack(pady=5)
        
        # Barcode display section (for manual scanner)
        if self.use_manual_scanner.get():
            # Frame for barcode display
            barcode_frame = ttk.LabelFrame(popup, text="Barcode Data", padding=5)
            barcode_frame.pack(fill="x", padx=20, pady=10)
            
            # Status label
            self.barcode_status_var = tk.StringVar(value="Initializing scanner...")
            barcode_status_label = ttk.Label(barcode_frame, textvariable=self.barcode_status_var, 
                                        font=('', 9, 'italic'), foreground="blue")
            barcode_status_label.pack(anchor="w")
            
            # Entry to show scanned barcode
            self.barcode_display_var = tk.StringVar(value="")
            barcode_entry = ttk.Entry(barcode_frame, textvariable=self.barcode_display_var, 
                                    state="readonly", font=('Courier', 10), width=45)
            barcode_entry.pack(fill="x", pady=(5, 0))
        
        # Instructions based on scanner mode
        if self.use_manual_scanner.get():
            if self.use_dual_serial_mode.get():
                instruction_text = ("Please scan the first barcode using the handheld scanner.\n"
                                "After this scan, you'll be prompted to scan 2 more barcodes for PCB mapping.")
            else:
                processing_desc = "crop PCB areas and run separate inference" if self.use_dual_pcb_mode.get() else "standard single image processing"
                instruction_text = f"Please scan the barcode using the handheld scanner.\nWill use {processing_desc}."
        else:
            instruction_text = "Please ensure the barcode is visible and clearly positioned in the camera view."
        
        ttk.Label(popup, text=instruction_text, wraplength=450, justify='center', font=('', 10)).pack(pady=10)
        
        # Cancel button
        cancel_btn = ttk.Button(popup, text="Cancel Inspection", command=self.cancel_barcode_scan)
        cancel_btn.pack(pady=10)
        
        # Prevent closing with the X button
        popup.protocol("WM_DELETE_WINDOW", self.cancel_barcode_scan)
        
        # Update UI
        popup.update()
        
        return popup

    def update_barcode_display(self, barcode_data, status_text="Barcode received"):
        """Update barcode display in popup (for manual scanner)"""
        if self.barcode_popup and hasattr(self, 'barcode_display_var'):
            self.barcode_display_var.set(barcode_data)
            if hasattr(self, 'barcode_status_var'):
                self.barcode_status_var.set(status_text)
            
            # Update popup
            self.barcode_popup.update()

    def cancel_barcode_scan(self):
        """Cancel the barcode scanning process"""
        self.barcode_scan_cancelled = True
        if self.barcode_popup:
            self.barcode_popup.destroy()
            self.barcode_popup = None

    # def update_barcode_progress(self, progress_percent):
    #     """Update barcode scanning progress"""
    #     if self.barcode_popup and hasattr(self, 'barcode_progress'):
    #         self.barcode_progress['value'] = progress_percent
            
    #         # Update time remaining based on scanner mode
    #         if self.use_manual_scanner.get():
    #             # For manual scanner, show different messages based on progress
    #             if progress_percent < 20:
    #                 time_left = int(30 * (100 - progress_percent) / 100)
    #                 self.time_remaining_var.set(f"Waiting for scanner input... ({time_left}s)")
    #             elif progress_percent < 80:
    #                 self.time_remaining_var.set("Processing barcode...")
    #             else:
    #                 self.time_remaining_var.set("Completing inspection...")
    #         else:
    #             # Original camera scanner time calculation
    #             time_left = int(10 * (100 - progress_percent) / 100)
    #             self.time_remaining_var.set(f"{time_left} seconds remaining")
            
    #         # Update popup
    #         self.barcode_popup.update()

    def update_barcode_progress(self, progress_percent):
        """Update barcode scanning progress"""
        if self.barcode_popup and hasattr(self, 'barcode_progress'):
            self.barcode_progress['value'] = progress_percent
            
            # Update popup
            if self.barcode_popup:
                try:
                    self.barcode_popup.update()
                except:
                    pass

    def show_barcode_failure_popup(self):
        """Show popup when barcode scanning fails"""
        # Create popup window
        popup = tk.Toplevel(self)
        popup.title("Barcode Scan Failed")
        popup.geometry("640x480")
        popup.resizable(False, False)
        
        # Center in screen
        popup.update_idletasks()
        screen_width = popup.winfo_screenwidth()
        screen_height = popup.winfo_screenheight()
        x = (screen_width - popup.winfo_width()) // 2
        y = (screen_height - popup.winfo_height()) // 2
        popup.geometry(f"+{x}+{y}")
        
        # Error header with red background
        header_frame = tk.Frame(popup, bg="#ffe6e6", height=80)  # Light red
        header_frame.pack(fill='x', pady=0)
        
        error_label = tk.Label(header_frame, text="BARCODE SCAN FAILED", 
                            font=('', 18, 'bold'), fg="red", bg="#ffe6e6")
        error_label.pack(pady=20)
        
        # Content frame
        content_frame = ttk.Frame(popup, padding=20)
        content_frame.pack(fill='both', expand=True)
        
        # Error message based on scanner mode
        if self.use_manual_scanner.get():
            error_text = ("Manual barcode scan was cancelled or failed.\n\n"
                        "Please check:\n"
                        f"• Scanner is connected to {self.selected_serial_port.get()}\n"
                        "• Scanner is powered on and functional\n"
                        "• Barcode is scannable and not damaged\n"
                        "• Serial port configuration is correct")
        else:
            error_text = ("Failed to read barcode within the timeout period.\n\n"
                        "Please ensure:\n"
                        "• The barcode is clearly visible\n"
                        "• The barcode is not damaged or obscured\n"
                        "• The camera has a clear view of the barcode")
        
        ttk.Label(content_frame, text=error_text, wraplength=550, justify='left').pack(pady=10)
        
        # Button frame
        button_frame = ttk.Frame(content_frame)
        button_frame.pack(fill='x', pady=10)
        
        # Retry button
        ttk.Button(button_frame, text="Retry Scan", 
                command=lambda: (popup.destroy(), self.run_inspection_barcode_first())).pack(side='left', padx=5)
        
        # Switch mode button (if using manual scanner)
        if self.use_manual_scanner.get():
            ttk.Button(button_frame, text="Use Camera Instead", 
                    command=lambda: (self.use_manual_scanner.set(False), self._on_scanner_mode_change(), 
                                    popup.destroy(), self.run_inspection_barcode_first())).pack(side='left', padx=5)
        
        # Close button
        ttk.Button(button_frame, text="Close", command=popup.destroy).pack(side='right', padx=5)
        
        # Focus on popup
        popup.focus_set()
        
        return popup
    
    def create_dual_serial_scanning_popup(self):
        """Create popup for scanning 2 serial barcodes before dual PCB inspection"""
        # Create popup window
        popup = tk.Toplevel(self)
        popup.title("Dual Serial Barcode Scanning")
        popup.geometry("600x500")
        popup.resizable(False, False)
        
        # Make it appear on top
        popup.transient(self.parent)
        popup.grab_set()
        
        # Center in screen
        popup.update_idletasks()
        screen_width = popup.winfo_screenwidth()
        screen_height = popup.winfo_screenheight()
        x = (screen_width - popup.winfo_width()) // 2
        y = (screen_height - popup.winfo_height()) // 2
        popup.geometry(f"+{x}+{y}")
        
        # Header
        header_frame = tk.Frame(popup, bg="#e6f3ff", relief='raised', bd=2)
        header_frame.pack(fill='x', pady=(0, 10))
        
        tk.Label(header_frame, text="Dual PCB Serial Scanning", 
                font=('Arial', 16, 'bold'), bg="#e6f3ff", fg="#003366").pack(pady=15)
        
        # Content frame
        content_frame = ttk.Frame(popup, padding=20)
        content_frame.pack(fill='both', expand=True)
        
        # Instructions
        instruction_text = ("This mode will scan 2 serial barcodes and map them to PCB1 and PCB2.\n"
                        "Please scan the barcodes in order: PCB1 first, then PCB2.")
        ttk.Label(content_frame, text=instruction_text, wraplength=550, justify='center', 
                font=('', 11)).pack(pady=(0, 20))
        
        # PCB1 Frame
        pcb1_frame = ttk.LabelFrame(content_frame, text="PCB1 Barcode", padding=10)
        pcb1_frame.pack(fill='x', pady=(0, 10))
        
        # PCB1 Status
        self.pcb1_status_var = tk.StringVar(value="Ready to scan...")
        pcb1_status_label = ttk.Label(pcb1_frame, textvariable=self.pcb1_status_var, 
                                    font=('', 10, 'italic'), foreground="blue")
        pcb1_status_label.pack(anchor="w")
        
        # PCB1 Barcode display
        self.pcb1_barcode_var = tk.StringVar(value="")
        pcb1_entry = ttk.Entry(pcb1_frame, textvariable=self.pcb1_barcode_var, 
                            state="readonly", font=('Courier', 12), width=50)
        pcb1_entry.pack(fill="x", pady=(5, 0))
        
        # PCB1 Progress
        self.pcb1_progress = ttk.Progressbar(pcb1_frame, mode="indeterminate", length=500)
        self.pcb1_progress.pack(fill="x", pady=(10, 0))
        
        # PCB2 Frame
        pcb2_frame = ttk.LabelFrame(content_frame, text="PCB2 Barcode", padding=10)
        pcb2_frame.pack(fill='x', pady=(10, 0))
        
        # PCB2 Status
        self.pcb2_status_var = tk.StringVar(value="Waiting for PCB1...")
        pcb2_status_label = ttk.Label(pcb2_frame, textvariable=self.pcb2_status_var, 
                                    font=('', 10, 'italic'), foreground="gray")
        pcb2_status_label.pack(anchor="w")
        
        # PCB2 Barcode display
        self.pcb2_barcode_var = tk.StringVar(value="")
        pcb2_entry = ttk.Entry(pcb2_frame, textvariable=self.pcb2_barcode_var, 
                            state="readonly", font=('Courier', 12), width=50)
        pcb2_entry.pack(fill="x", pady=(5, 0))
        
        # PCB2 Progress
        self.pcb2_progress = ttk.Progressbar(pcb2_frame, mode="indeterminate", length=500)
        self.pcb2_progress.pack(fill="x", pady=(10, 0))
        
        # Overall Progress Frame
        progress_frame = ttk.LabelFrame(content_frame, text="Overall Progress", padding=10)
        progress_frame.pack(fill='x', pady=(20, 10))
        
        self.dual_scan_status_var = tk.StringVar(value="Step 1/3: Scan PCB1 barcode")
        ttk.Label(progress_frame, textvariable=self.dual_scan_status_var, 
                font=('', 11, 'bold')).pack()
        
        self.dual_scan_progress = ttk.Progressbar(progress_frame, mode="determinate", length=500)
        self.dual_scan_progress.pack(fill="x", pady=(10, 0))
        
        # Button frame
        button_frame = ttk.Frame(content_frame)
        button_frame.pack(fill='x', pady=(20, 0))
        
        # Cancel button
        cancel_btn = ttk.Button(button_frame, text="Cancel Scanning", 
                            command=self.cancel_dual_serial_scan)
        cancel_btn.pack(side='right', padx=5)
        
        # Start scanning button (for testing)
        if not self.use_manual_scanner.get():
            start_btn = ttk.Button(button_frame, text="Start Camera Scan", 
                                command=self.start_dual_camera_scan)
            start_btn.pack(side='left', padx=5)
        
        # Prevent closing with the X button
        popup.protocol("WM_DELETE_WINDOW", self.cancel_dual_serial_scan)
        
        # Store scan results
        self.dual_scan_results = {
            'pcb1_barcode': None,
            'pcb2_barcode': None,
            'pcb1_project': None,
            'pcb2_project': None,
            'pcb1_config': None,
            'pcb2_config': None,
            'scan_cancelled': False
        }
        
        # Initialize progress
        self.dual_scan_progress['value'] = 0
        
        return popup

    def update_dual_scan_progress(self, step, pcb_name=None, barcode_data=None, status_text=None):
        """Update dual scan progress and UI"""
        if not hasattr(self, 'dual_serial_popup') or not self.dual_serial_popup:
            return
        
        try:
            if step == 1:  # PCB1 scanning
                if pcb_name == 'pcb1':
                    if barcode_data:
                        self.pcb1_barcode_var.set(barcode_data)
                        self.pcb1_status_var.set("✓ Barcode received")
                        self.pcb1_progress.stop()
                        self.pcb1_progress.config(mode="determinate")
                        self.pcb1_progress['value'] = 100
                        
                        # Move to PCB2
                        self.pcb2_status_var.set("Ready to scan PCB2...")
                        self.pcb2_progress.start(10)
                        
                        self.dual_scan_status_var.set("Step 2/3: Scan PCB2 barcode")
                        self.dual_scan_progress['value'] = 33
                    elif status_text:
                        self.pcb1_status_var.set(status_text)
            
            elif step == 2:  # PCB2 scanning
                if pcb_name == 'pcb2':
                    if barcode_data:
                        self.pcb2_barcode_var.set(barcode_data)
                        self.pcb2_status_var.set("✓ Barcode received")
                        self.pcb2_progress.stop()
                        self.pcb2_progress.config(mode="determinate")
                        self.pcb2_progress['value'] = 100
                        
                        self.dual_scan_status_var.set("Step 3/3: Processing inspection...")
                        self.dual_scan_progress['value'] = 66
                    elif status_text:
                        self.pcb2_status_var.set(status_text)
            
            elif step == 3:  # Processing
                self.dual_scan_status_var.set("Processing dual PCB inspection...")
                self.dual_scan_progress['value'] = 100
            
            # Update popup
            self.dual_serial_popup.update()
            
        except Exception as e:
            self.logger.error(f"Error updating dual scan progress: {e}")

    def cancel_dual_serial_scan(self):
        """Cancel the dual serial scanning process"""
        self.dual_scan_results['scan_cancelled'] = True
        if hasattr(self, 'dual_serial_popup') and self.dual_serial_popup:
            self.dual_serial_popup.destroy()
            self.dual_serial_popup = None

    def start_dual_camera_scan(self):
        """Start dual camera barcode scanning (fallback method)"""
        # This is a placeholder for camera-based dual scanning
        # You can implement camera barcode scanning here if needed
        messagebox.showinfo("Camera Scan", "Camera-based dual scanning not implemented yet.\nPlease use manual scanner mode.")

    def run_dual_serial_inspection(self):
        """Run inspection with dual serial barcode scanning"""
        try:
            # Close any existing result popup
            if self.last_result_popup:
                self.last_result_popup.destroy()
        except Exception as err:
            self.logger.error(f'Destroy popup found exception {repr(err)}')
        
        try:
            if self.latest_raw_frame is None:
                messagebox.showinfo("Inspection", "No frame available for inspection")
                return
            
            # Check if manual scanner is selected
            if not self.use_manual_scanner.get():
                messagebox.showwarning("Manual Scanner Required", 
                                    "Dual serial scanning requires manual scanner mode.\nPlease enable manual scanner first.")
                return
            
            if not self.selected_serial_port.get():
                messagebox.showwarning("No Serial Port", "Please select a serial port for manual scanner.")
                return
            
            # Reset scan results
            self.dual_scan_results = {
                'pcb1_barcode': None,
                'pcb2_barcode': None,
                'pcb1_project': None,
                'pcb2_project': None,
                'pcb1_config': None,
                'pcb2_config': None,
                'scan_cancelled': False
            }
            
            # Create and show dual serial scanning popup
            self.dual_serial_popup = self.create_dual_serial_scanning_popup()
            
            # Start scanning task
            def run_dual_serial_scan_task():
                try:
                    # Configure serial scanner
                    self.detector.manual_scanner.set_serial_config(
                        port=self.selected_serial_port.get(),
                        baudrate=9600,
                        timeout=0.1
                    )
                    
                    # Scan PCB1
                    self.logger.info("Starting PCB1 barcode scan...")
                    self.after(10, lambda: self.update_dual_scan_progress(1, status_text="Scanning PCB1..."))
                    
                    # Fix: Handle the return value properly
                    pcb1_barcode = self.scan_single_barcode_for_pcb("pcb1")
                    if self.dual_scan_results['scan_cancelled'] or not pcb1_barcode:
                        if not self.dual_scan_results['scan_cancelled']:
                            self.after(10, lambda: self.complete_dual_serial_scan_error("Failed to scan PCB1 barcode"))
                        return
                    
                    # Store PCB1 results
                    self.dual_scan_results['pcb1_barcode'] = pcb1_barcode
                    try:
                        # Get project info for PCB1
                        pcb1_project, pcb1_config = self.detector.config_manager.get_project_from_barcode(pcb1_barcode)
                        self.dual_scan_results['pcb1_project'] = pcb1_project
                        self.dual_scan_results['pcb1_config'] = pcb1_config
                    except:
                        self.dual_scan_results['pcb1_project'] = "Unknown"
                        self.dual_scan_results['pcb1_config'] = {}
                    
                    self.after(10, lambda: self.update_dual_scan_progress(1, 'pcb1', pcb1_barcode))
                    
                    # Small delay between scans
                    time.sleep(1)
                    
                    # Scan PCB2
                    self.logger.info("Starting PCB2 barcode scan...")
                    self.after(10, lambda: self.update_dual_scan_progress(2, status_text="Scanning PCB2..."))
                    
                    # Fix: Handle the return value properly
                    pcb2_barcode = self.scan_single_barcode_for_pcb("pcb2")
                    if self.dual_scan_results['scan_cancelled'] or not pcb2_barcode:
                        if not self.dual_scan_results['scan_cancelled']:
                            self.after(10, lambda: self.complete_dual_serial_scan_error("Failed to scan PCB2 barcode"))
                        return
                    
                    # Store PCB2 results
                    self.dual_scan_results['pcb2_barcode'] = pcb2_barcode
                    try:
                        # Get project info for PCB2
                        pcb2_project, pcb2_config = self.detector.config_manager.get_project_from_barcode(pcb2_barcode)
                        self.dual_scan_results['pcb2_project'] = pcb2_project
                        self.dual_scan_results['pcb2_config'] = pcb2_config
                    except:
                        self.dual_scan_results['pcb2_project'] = "Unknown"
                        self.dual_scan_results['pcb2_config'] = {}
                    
                    self.after(10, lambda: self.update_dual_scan_progress(2, 'pcb2', pcb2_barcode))
                    
                    # Process dual PCB inspection with mapped serials
                    self.after(10, lambda: self.update_dual_scan_progress(3))
                    
                    # Run dual PCB inspection with serial mapping
                    processed_frame, detection_results = self.process_dual_pcb_with_serial_mapping(
                        self.latest_frame_full,
                        self.dual_scan_results
                    )
                    
                    if self.dual_scan_results['scan_cancelled']:
                        return
                    
                    # Schedule UI updates
                    if detection_results:
                        self.after(10, lambda f=processed_frame, r=detection_results: 
                                self.complete_dual_serial_scan_success(f, r))
                    else:
                        self.after(10, lambda: self.complete_dual_serial_scan_error("Failed to process dual PCB inspection"))
                    
                except Exception as e:
                    self.logger.error(f"Error in dual serial scan task: {e}")
                    if not self.dual_scan_results['scan_cancelled']:
                        error_msg = str(e)
                        self.after(10, lambda msg=error_msg: self.complete_dual_serial_scan_error(msg))
            
            # Start scanning thread
            threading.Thread(target=run_dual_serial_scan_task, daemon=True).start()
            
        except Exception as e:
            messagebox.showerror("Inspection Error", f"Error starting dual serial inspection: {e}")

    def log_individual_pcb_results(self, detection_results, image_path):
        """Log separate database records for each PCB in dual inspection"""
        
        pcb_results = detection_results.get('pcb_results', {})
        pcb_mapping = detection_results.get('pcb_mapping', {})
        
        for pcb_name in ['pcb1', 'pcb2']:
            if pcb_name in pcb_results and pcb_name in pcb_mapping:
                pcb_result = pcb_results[pcb_name]
                pcb_info = pcb_mapping[pcb_name]
                
                # Create component counts in expected format
                component_counts = {}
                for component, count in pcb_result.get('detected_counts', {}).items():
                    component_counts[component] = {
                        'expected': 1,  # Each PCB expects 1 of each wire color
                        'actual': count
                    }
                
                # Log individual inspection
                self.detector.db_logger.log_inspection(
                    barcode=pcb_info.get('barcode'),
                    project=pcb_info.get('project', 'LNK Wire Detection Project'),
                    valid=pcb_result.get('order_valid', False),
                    color_name=None,
                    color_valid=True,
                    component_counts=component_counts,
                    hsv_values={},
                    image_path=f"{image_path}_{pcb_name}" if image_path else None,
                    notes=f"Dual inspection - {pcb_name.upper()}"
                )
                
                self.logger.info(f"Logged individual result for {pcb_name}: {pcb_info.get('barcode')}")
    
    def scan_single_barcode_for_pcb(self, pcb_name):
        """Scan a single barcode for specified PCB"""
        try:
            import serial  # Ensure import is available locally
            
            with serial.Serial(
                port=self.selected_serial_port.get(),
                baudrate=9600,
                timeout=0.1,
                bytesize=serial.EIGHTBITS,
                parity=serial.PARITY_NONE,
                stopbits=serial.STOPBITS_ONE
            ) as ser:
                
                start_time = time.time()
                timeout = 30  # 30 seconds timeout for each PCB
                
                while (time.time() - start_time) < timeout:
                    if self.dual_scan_results.get('scan_cancelled'):
                        return None
                    
                    # Try to read from serial
                    if ser.in_waiting > 0:
                        try:
                            line = ser.readline().decode('utf-8').strip()
                            if line:
                                self.logger.info(f"Received {pcb_name} barcode: {line}")
                                
                                # Get project configuration from barcode
                                project, project_config = self.detector.config_manager.get_project_from_barcode(line)
                                
                                # If no project found, check unknown_barcode_handling
                                if not project or not project_config:
                                    # Check if barcode contains known prefixes
                                    for prefix, mapped_project in self.detector.config_manager.config.get('unknown_barcode_handling', {}).items():
                                        if prefix in line:
                                            project = mapped_project
                                            # Get project config by name
                                            all_projects = self.detector.config_manager.config.get('projects', {})
                                            project_config = all_projects.get(project, {})
                                            break
                                    
                                    # If still no project, set default based on barcode pattern
                                    if not project:
                                        if 'LNK' in line.upper():
                                            project = "LNK Wire Detection Project"
                                            project_config = self.detector.config_manager.config.get('projects', {}).get(project, {})
                                        elif 'AXC' in line.upper() or any(char.isdigit() for char in line):
                                            project = "AXC Component Detection"
                                            project_config = self.detector.config_manager.config.get('projects', {}).get(project, {})
                                        else:
                                            project = "Unknown Project"
                                            project_config = {
                                                'customer': 'Unknown',
                                                'type': 'component_detection'
                                            }
                                
                                self.logger.info(f"{pcb_name} mapped to project: {project}")
                                return line  # Return only the barcode string, not a tuple
                                
                        except Exception as decode_error:
                            self.logger.error(f"Error decoding {pcb_name} barcode: {decode_error}")
                            continue
                    
                    # Update progress
                    elapsed = time.time() - start_time
                    progress = (elapsed / timeout) * 100
                    
                    # Update UI on main thread
                    def update_ui():
                        self.update_dual_scan_progress(
                            step=1 if pcb_name == 'pcb1' else 2, 
                            pcb_name=pcb_name,
                            status_text=f"Scanning {pcb_name.upper()}... ({int(timeout - elapsed)}s)"
                        )
                    self.parent.after(0, update_ui)
                    
                    time.sleep(0.1)
                
                # Timeout reached
                self.logger.warning(f"Timeout scanning {pcb_name}")
                return None
                
        except Exception as e:
            self.logger.error(f"Error scanning {pcb_name} barcode: {e}")
            raise e

    def process_dual_pcb_with_serial_mapping(self, full_image, scan_results):
        """Process dual PCB inspection with serial mapping"""
        try:
            # Create combined project info with serial mapping
            combined_project_config = {
                'customer': 'Dual_Serial',
                'type': 'dual_serial_detection',
                'dual_pcb': True,
                'pcb_mapping': {
                    'pcb1': {
                        'barcode': scan_results['pcb1_barcode'],
                        'project': scan_results['pcb1_project'],
                        'config': scan_results['pcb1_config']
                    },
                    'pcb2': {
                        'barcode': scan_results['pcb2_barcode'],
                        'project': scan_results['pcb2_project'],
                        'config': scan_results['pcb2_config']
                    }
                }
            }
            
            # Determine primary customer type from PCB1 or use most common
            primary_customer = 'AXC'  # default
            if scan_results['pcb1_config']:
                primary_customer = scan_results['pcb1_config'].get('customer', 'AXC')
            
            combined_project_config['primary_customer'] = primary_customer
            
            # Use the appropriate detection method based on customer
            if primary_customer == 'LNK':
                # LNK wire detection with serial mapping
                # เปลี่ยนจาก:
                # processed_frame, detection_results = self.detector.process_dual_pcb_wire_detection_with_mapping(
                #     full_image, scan_results, combined_project_config
                # )
                
                # เป็น:
                processed_frame, detection_results = self.detector.process_dual_pcb_with_serial_mapping(
                    full_image, scan_results
                )
            else:
                # Standard dual PCB detection with serial mapping
                # เปลี่ยนจาก:
                # processed_frame, detection_results = self.detector.process_dual_pcb_standard_detection_with_mapping(
                #     full_image, scan_results, combined_project_config
                # )
                
                # เป็น:
                processed_frame, detection_results = self.detector.process_dual_pcb_with_serial_mapping(
                    full_image, scan_results
                )
            return processed_frame, detection_results
            
        except Exception as e:
            self.logger.error(f"Error in dual PCB processing with serial mapping: {e}")
            return full_image, None

    def complete_dual_serial_scan_success(self, processed_frame, detection_results):
        """Complete successful dual serial scan and inspection"""
        try:
            # Close dual serial popup
            if hasattr(self, 'dual_serial_popup') and self.dual_serial_popup:
                self.dual_serial_popup.destroy()
                self.dual_serial_popup = None
            
            # Convert frame for display
            frame_rgb = cv2.cvtColor(processed_frame, cv2.COLOR_BGR2RGB)
            
            # Put in queue for display
            self.queue.put((frame_rgb, detection_results))
            
            # Save detection results
            image_path = self.detector.save_inspection_image(processed_frame, detection_results, self.latest_frame_full)
            self.last_image_path = image_path
            
            # ✅ ADD THE NEW METHOD CALL HERE
            # Log individual PCB results to database
            self.log_individual_pcb_results(detection_results, image_path)
            
            # Show dual serial results popup
            self.show_dual_serial_result_popup(detection_results, image_path)
            
            self.latest_detection_results = detection_results
            
        except Exception as e:
            self.logger.error(f"Error completing dual serial scan: {e}")
            messagebox.showerror("Error", f"Error completing dual serial inspection: {e}")

    def complete_dual_serial_scan_failure(self):
        """Complete failed dual serial scan"""
        try:
            if hasattr(self, 'dual_serial_popup') and self.dual_serial_popup:
                self.dual_serial_popup.destroy()
                self.dual_serial_popup = None
            
            messagebox.showerror("Dual Serial Scan Failed", 
                            "Failed to complete dual serial scanning.\nPlease try again.")
            
        except Exception as e:
            self.logger.error(f"Error handling dual serial scan failure: {e}")

    def complete_dual_serial_scan_error(self, error_msg):
        """Complete dual serial scan with error"""
        try:
            if hasattr(self, 'dual_serial_popup') and self.dual_serial_popup:
                self.dual_serial_popup.destroy()
                self.dual_serial_popup = None
            
            messagebox.showerror("Dual Serial Scan Error", f"Error during dual serial scanning: {error_msg}")
            
        except Exception as e:
            self.logger.error(f"Error handling dual serial scan error: {e}")

# Update the show_dual_serial_result_popup method to remove header and summary sections

    def show_dual_serial_result_popup(self, results, image_path=None):
        """Show popup with dual serial inspection results - simplified without header and summary"""
        if not results:
            self.logger.error("No results to display")
            return
        
        # Get overall result
        overall_valid = results.get('is_valid', False)
        customer = results.get('customer', 'Dual_Serial')
        detection_method = results.get('detection_method', 'dual_serial_detection')
        
        # Create popup window (smaller since we removed sections)
        popup = tk.Toplevel(self)
        popup.title(f"Inspection Result")
        popup.geometry("640x420")  # Reduced height
        popup.resizable(True, True)
        
        # Center in screen
        popup.update_idletasks()
        screen_width = popup.winfo_screenwidth()
        screen_height = popup.winfo_screenheight()
        x = (screen_width - popup.winfo_width()) // 2
        y = (screen_height - popup.winfo_height()) // 2
        popup.geometry(f"+{x}+{y}")
        
        # Create main frame with scrollable area
        main_frame = ttk.Frame(popup)
        main_frame.pack(fill='both', expand=True, padx=10, pady=10)
        
        # Canvas and scrollbar for scrollable content
        canvas = tk.Canvas(main_frame)
        scrollbar = ttk.Scrollbar(main_frame, orient="vertical", command=canvas.yview)
        scrollable_frame = ttk.Frame(canvas)
        
        scrollable_frame.bind(
            "<Configure>",
            lambda e: canvas.configure(scrollregion=canvas.bbox("all"))
        )
        
        canvas.create_window((0, 0), window=scrollable_frame, anchor="nw")
        canvas.configure(yscrollcommand=scrollbar.set)
        
        # Pack canvas and scrollbar
        canvas.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")
        
        # PCB Details Frame - Start directly with individual PCB results
        pcb_details_frame = ttk.LabelFrame(scrollable_frame, text="Individual PCB Results", padding=15)
        pcb_details_frame.pack(fill='both', expand=True, pady=(0, 15))
        
        # Get PCB mapping and results
        pcb_mapping = results.get('pcb_mapping', {})
        pcb_results = results.get('pcb_results', {})
        
        # Create side-by-side PCB frames
        for i, pcb_name in enumerate(['pcb1', 'pcb2']):
            pcb_data = pcb_mapping.get(pcb_name, {})
            pcb_result = pcb_results.get(pcb_name)
            
            # Create main PCB frame
            pcb_main_frame = ttk.LabelFrame(pcb_details_frame, text=f"{pcb_name.upper()} Details", padding=10)
            pcb_main_frame.grid(row=0, column=i, padx=10, pady=5, sticky='nsew')
            
            if pcb_result and pcb_data:
                # === PCB HEADER INFO ===
                header_info_frame = ttk.Frame(pcb_main_frame)
                header_info_frame.pack(fill='x', pady=(0, 10))
                
                # PCB Serial (prominent display)
                serial_frame = tk.Frame(header_info_frame, bg="#f8f9fa", relief='raised', bd=1)
                serial_frame.pack(fill='x', pady=(0, 5))
                
                tk.Label(serial_frame, text="Serial Number:", font=('', 9, 'bold'), 
                        bg="#f8f9fa").pack(anchor='w', padx=5, pady=2)
                
                serial_text = pcb_data.get('barcode', 'Unknown')
                # Truncate long serials for display
                if len(serial_text) > 30:
                    display_serial = serial_text[:27] + "..."
                else:
                    display_serial = serial_text
                
                tk.Label(serial_frame, text=display_serial, font=('Courier', 10, 'bold'), 
                        bg="#f8f9fa", fg="blue").pack(anchor='w', padx=5, pady=2)
                
                # === PCB BASIC INFO ===
                info_frame = ttk.LabelFrame(pcb_main_frame, text="PCB Information", padding=5)
                info_frame.pack(fill='x', pady=(0, 10))
                
                # Get correct project and customer info
                pcb_project = pcb_data.get('project', 'Unknown')
                pcb_customer = pcb_data.get('config', {}).get('customer', 'Unknown')
                
                # If still unknown, try to derive from barcode or use defaults
                if pcb_project == 'Unknown' or pcb_customer == 'Unknown':
                    barcode = pcb_data.get('barcode', '')
                    if 'LNK' in barcode.upper():
                        pcb_project = "LNK Wire Detection Project" if pcb_project == 'Unknown' else pcb_project
                        pcb_customer = "LNK" if pcb_customer == 'Unknown' else pcb_customer
                    elif 'AXC' in barcode.upper() or any(char.isdigit() for char in barcode):
                        pcb_project = "AXC Component Detection" if pcb_project == 'Unknown' else pcb_project
                        pcb_customer = "AXC" if pcb_customer == 'Unknown' else pcb_customer
                
                pcb_info = [
                    ("Scan Time:", format_iso_datetime(pcb_result.get('timestamp', results['timestamp']))),
                    ("Project:", pcb_project),
                    ("Customer:", pcb_customer),
                    ("Objects Found:", str(pcb_result.get('total_objects', 0)))
                ]
                
                for j, (label, value) in enumerate(pcb_info):
                    ttk.Label(info_frame, text=label, font=('', 8, 'bold')).grid(
                        row=j, column=0, sticky='w', padx=3, pady=1)
                    ttk.Label(info_frame, text=value, font=('', 8)).grid(
                        row=j, column=1, sticky='w', padx=3, pady=1)
                
                info_frame.grid_columnconfigure(1, weight=1)
                
                # === PCB STATUS ===
                status_frame = ttk.Frame(pcb_main_frame)
                status_frame.pack(fill='x', pady=(0, 10))
                
                # Determine PCB status based on detection method
                if detection_method == 'dual_serial_wire_detection':
                    pcb_valid = pcb_result.get('order_valid', False)
                    status_text = "PASS" if pcb_valid else "FAIL"
                    status_color = "green" if pcb_valid else "red"
                    status_bg = "#e6ffe6" if pcb_valid else "#ffe6e6"
                else:
                    object_count = pcb_result.get('total_objects', 0)
                    pcb_valid = object_count > 0
                    status_text = "PASS" if pcb_valid else "FAIL"
                    status_color = "green" if pcb_valid else "red"
                    status_bg = "#e6ffe6" if pcb_valid else "#ffe6e6"
                
                status_label_frame = tk.Frame(status_frame, bg=status_bg, relief='raised', bd=2)
                status_label_frame.pack(fill='x')
                
                tk.Label(status_label_frame, text=f"PCB Status: {status_text}", 
                        font=('Arial', 11, 'bold'), fg=status_color, bg=status_bg).pack(pady=5)
                
                # === PCB IMAGE ===
                image_frame = ttk.LabelFrame(pcb_main_frame, text="PCB Image", padding=5)
                image_frame.pack(fill='x', pady=(0, 10))
                
                # Try to display PCB image
                pcb_image = None
                if 'processed_image' in pcb_result and pcb_result['processed_image'] is not None:
                    pcb_image = pcb_result['processed_image']
                elif 'original_crop' in pcb_result and pcb_result['original_crop'] is not None:
                    pcb_image = pcb_result['original_crop']
                elif 'resized_crop' in pcb_result and pcb_result['resized_crop'] is not None:
                    pcb_image = pcb_result['resized_crop']
                
                if pcb_image is not None:
                    try:
                        # Convert image for display
                        if len(pcb_image.shape) == 3 and pcb_image.shape[2] == 3:
                            img_rgb = cv2.cvtColor(pcb_image, cv2.COLOR_BGR2RGB)
                        else:
                            img_rgb = pcb_image
                        
                        # Resize for display (maintain aspect ratio, max 180x120)
                        h, w = img_rgb.shape[:2]
                        max_w, max_h = 180, 120
                        if h > max_h or w > max_w:
                            ratio = min(max_w / w, max_h / h)
                            new_w = int(w * ratio)
                            new_h = int(h * ratio)
                            img_resized = cv2.resize(img_rgb, (new_w, new_h))
                        else:
                            img_resized = img_rgb
                        
                        # Convert to PIL and display
                        pil_image = Image.fromarray(img_resized)
                        photo = ImageTk.PhotoImage(pil_image)
                        
                        img_label = tk.Label(image_frame, image=photo)
                        img_label.image = photo  # Keep reference
                        img_label.pack()
                        
                        # Add image info
                        img_info = f"Size: {pcb_image.shape[1]}x{pcb_image.shape[0]}"
                        ttk.Label(image_frame, text=img_info, font=('', 7), foreground="gray").pack()
                        
                    except Exception as e:
                        self.logger.error(f"Error displaying {pcb_name} image: {e}")
                        error_label = tk.Label(image_frame, text="Image error", fg="red", font=('', 8))
                        error_label.pack()
                else:
                    no_image_label = tk.Label(image_frame, text="No image available", fg="gray", font=('', 8))
                    no_image_label.pack()
                
                # === COMPONENT COUNTS ===
                counts_frame = ttk.LabelFrame(pcb_main_frame, text="Component Counts", padding=5)
                counts_frame.pack(fill='both', expand=True)
                
                detected_counts = pcb_result.get('detected_counts', {})
                
                if detected_counts:
                    # Create treeview for better display of components
                    tree_frame = ttk.Frame(counts_frame)
                    tree_frame.pack(fill='both', expand=True)
                    
                    # Component treeview
                    tree = ttk.Treeview(tree_frame, columns=('count',), show='tree headings', height=6)
                    tree.heading('#0', text='Component', anchor='w')
                    tree.heading('count', text='Count', anchor='center')
                    tree.column('#0', width=120, anchor='w')
                    tree.column('count', width=50, anchor='center')
                    
                    # Add components to tree
                    for component, count in detected_counts.items():
                        # Use friendly names for components
                        if component in class_to_pn:
                            display_name = class_to_pn[component]
                            tree.insert('', 'end', text=display_name, values=(count,))
                        else:
                            tree.insert('', 'end', text=component.title(), values=(count,))
                    
                    tree.pack(fill='both', expand=True)
                    
                    # Add scrollbar for tree
                    tree_scroll = ttk.Scrollbar(tree_frame, orient="vertical", command=tree.yview)
                    tree_scroll.pack(side="right", fill="y")
                    tree.configure(yscrollcommand=tree_scroll.set)
                    
                    # Summary info
                    total_components = sum(detected_counts.values())
                    summary_text = f"Total: {total_components} components"
                    ttk.Label(counts_frame, text=summary_text, font=('', 8, 'italic'), 
                            foreground="blue").pack(pady=(5, 0))
                    
                    # Show wire sequence validation if wire detection
                    if detection_method == 'dual_serial_wire_detection':
                        wire_validation = pcb_result.get('wire_validation', {})
                        sequence_correct = wire_validation.get('sequence_correct', False)
                        sequence_text = f"Wire Sequence: {'OK' if sequence_correct else 'NG'}"
                        sequence_color = "green" if sequence_correct else "red"
                        ttk.Label(counts_frame, text=sequence_text, font=('', 8, 'bold'), 
                                foreground=sequence_color).pack(pady=(2, 0))
                    
                else:
                    ttk.Label(counts_frame, text="No components detected", 
                            foreground="gray").pack(pady=10)
                
            else:
                # PCB processing failed or no data
                error_frame = ttk.Frame(pcb_main_frame)
                error_frame.pack(fill='both', expand=True, padx=20, pady=20)
                
                error_label = tk.Label(error_frame, text=f"{pcb_name.upper()}\nProcessing Failed", 
                                    fg="red", font=('Arial', 14, 'bold'))
                error_label.pack(pady=20)
                
                if not pcb_data:
                    ttk.Label(error_frame, text="No serial barcode data available").pack()
                else:
                    ttk.Label(error_frame, text="Detection processing failed").pack()
        
        # Configure PCB details grid
        pcb_details_frame.grid_columnconfigure(0, weight=1)
        pcb_details_frame.grid_columnconfigure(1, weight=1)
        
        # === SIMPLIFIED BUTTONS (removed export) ===
        button_frame = ttk.Frame(scrollable_frame)
        button_frame.pack(fill='x', pady=(15, 0))
        
        # Close button only
        close_btn = ttk.Button(button_frame, text="Close", command=popup.destroy, width=15)
        close_btn.pack(side='right', padx=5)
        
        # View image button (if available)
        if image_path and os.path.exists(image_path):
            view_img_btn = ttk.Button(button_frame, text="View Full Image", 
                                    command=lambda: open_file(image_path), width=15)
            view_img_btn.pack(side='right', padx=5)
        
        self.last_result_popup = popup
        
        # Focus on popup
        popup.focus_set()
        
        # Make popup modal
        popup.transient(self)
        popup.grab_set()

    def process_dual_pcb_inspection(self, full_image, barcode_data, project, project_config):
        """Process dual PCB inspection using detector methods"""
        try:
            # ตรวจสอบ customer type
            customer = project_config.get('customer', 'AXC') if project_config else 'AXC'
            dual_pcb_enabled = project_config.get('dual_pcb', False) if project_config else False
            
            # สำหรับ LNK หรือถ้าเปิด dual PCB mode
            if customer == 'LNK' or (dual_pcb_enabled and self.use_dual_pcb_mode.get()):
                # ใช้ wire detection method จาก detector
                self.logger.info(f"Using dual PCB wire detection for customer: {customer}")
                return self.detector.process_dual_pcb_wire_detection(
                    full_image, barcode_data, project, project_config
                )
            else:
                # ใช้ standard detection method จาก detector
                self.logger.info(f"Using standard dual PCB detection for customer: {customer}")
                return self.detector.process_dual_pcb_standard_detection(
                    full_image, barcode_data, project, project_config
                )
        except Exception as e:
            self.logger.error(f"Error in dual PCB inspection: {e}")
            return full_image, None

    def run_inspection_barcode_first(self):
        """Run inspection with barcode-first approach - now supports dual serial mode"""
        try:
            # Close any existing result popup
            if self.last_result_popup:
                self.last_result_popup.destroy()
        except Exception as err:
            self.logger.error(f'Destroy popup found exception {repr(err)}')
        
        try:
            if self.latest_raw_frame is None:
                messagebox.showinfo("Inspection", "No frame available for inspection")
                return
            
            # Check if manual scanner is selected but no port is chosen
            if self.use_manual_scanner.get() and not self.selected_serial_port.get():
                messagebox.showwarning("No Serial Port", "Please select a serial port for manual scanner.")
                return
            
            # Check if dual serial mode is enabled
            if self.use_dual_serial_mode.get():
                # Use dual serial inspection mode
                self.logger.info("Starting dual serial inspection mode")
                self.run_dual_serial_inspection()
                return
            
            # Continue with standard inspection mode
            self.logger.info("Starting standard inspection mode")
            
            # Reset cancel flag
            self.barcode_scan_cancelled = False
            
            # Create and show barcode scanning popup
            self.barcode_popup = self.create_barcode_scanning_popup()
            
            # Create a background task to run barcode scanning and update UI after
            def run_barcode_scan_task():
                try:
                    # Check if manual scanner is enabled
                    if self.use_manual_scanner.get():
                        # === MANUAL SCANNER MODE ===
                        try:
                            # Update popup to show manual scanner mode
                            if self.barcode_popup and hasattr(self, 'time_remaining_var'):
                                processing_mode = "Dual PCB Processing" if self.use_dual_pcb_mode.get() else "Standard Processing"
                                self.after(10, lambda: self.time_remaining_var.set(f"Ready for scanner input... ({processing_mode})"))
                            
                            # Configure manual scanner
                            self.detector.manual_scanner.set_serial_config(
                                port=self.selected_serial_port.get(),
                                baudrate=9600,
                                timeout=0.1
                            )
                            
                            # Update progress to show we're ready
                            self.after(10, lambda: self.update_barcode_progress(5))
                            
                            # Wait indefinitely for barcode (no timeout)
                            barcode_data = None
                            project = None
                            project_config = None
                            scan_success = False
                            
                            # Pre-open serial connection to reduce latency
                            try:
                                import serial
                                ser = serial.Serial(
                                    port=self.selected_serial_port.get(),
                                    baudrate=9600,
                                    timeout=0.1,
                                    bytesize=serial.EIGHTBITS,
                                    parity=serial.PARITY_NONE,
                                    stopbits=serial.STOPBITS_ONE
                                )
                                # Clear any existing data in buffer
                                ser.reset_input_buffer()
                                ser.reset_output_buffer()
                                
                                self.after(10, lambda: self.update_barcode_display("", "Scanner ready - Please scan now"))
                                self.after(10, lambda: self.update_barcode_progress(10))
                                
                                # Wait indefinitely until barcode is received or cancelled
                                progress_counter = 10
                                while not self.barcode_scan_cancelled:
                                    # Animate progress bar to show activity
                                    progress_counter += 2
                                    if progress_counter > 90:
                                        progress_counter = 10  # Fix: Complete this line
                                    
                                    self.after(1, lambda p=progress_counter: self.update_barcode_progress(p))
                                    
                                    processing_mode = "Dual PCB" if self.use_dual_pcb_mode.get() else "Standard"
                                    self.after(1, lambda mode=processing_mode: self.time_remaining_var.set(f"Waiting for scan... ({mode} mode)"))
                                    
                                    # Try to read data immediately when available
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
                                                    barcode_data = barcode_text
                                                    scan_success = True
                                                    
                                                    # Try to get project info
                                                    try:
                                                        project_info = self.detector.config_manager.get_project_info(barcode_data)
                                                        project = project_info.get('project')
                                                        project_config = project_info
                                                    except:
                                                        project = None
                                                        project_config = None
                                                    
                                                    break
                                        except Exception as read_error:
                                            self.logger.error(f"Error reading from scanner: {read_error}")
                                            continue
                                    
                                    # Very short sleep
                                    time.sleep(0.05)
                                
                                ser.close()
                                
                            except Exception as serial_error:
                                self.logger.error(f"Serial connection error: {serial_error}")
                                raise serial_error
                            
                            # Check if scan was cancelled
                            if self.barcode_scan_cancelled:
                                return
                            
                            if scan_success and barcode_data:
                                # Show barcode immediately
                                self.after(1, lambda bd=barcode_data: self.update_barcode_display(bd, "Barcode received!"))
                                
                                # Update progress to show processing
                                self.after(1, lambda: self.update_barcode_progress(100))
                                
                                # Use default project if not found
                                if not project:
                                    project = "AXC"
                                    project_config = {
                                        "customer": "AXC",
                                        "description": "Default AXC Project"
                                    }
                                    self.logger.warning(f"Using default project for barcode: {barcode_data}")
                                
                                # เลือกโหมด processing ตามการตั้งค่า
                                if self.use_dual_pcb_mode.get():
                                    # === DUAL PCB PROCESSING MODE ===
                                    self.after(1, lambda: self.time_remaining_var.set("Processing dual PCB areas..."))
                                    
                                    processed_frame, detection_results = self.process_dual_pcb_inspection(
                                        self.latest_frame_full,  # ใช้ภาพเต็มขนาด
                                        barcode_data,
                                        project,
                                        project_config
                                    )
                                    
                                    success = detection_results is not None
                                    
                                else:
                                    # === STANDARD PROCESSING MODE ===
                                    self.after(1, lambda: self.time_remaining_var.set("Processing standard inspection..."))
                                    
                                    # Process with manual barcode using the latest frame (โหมดเดิม)
                                    processed_frame, detection_results = self.detector.process_frame(self.latest_raw_frame)
                                    
                                    # Add barcode information to results
                                    detection_results['barcode'] = barcode_data
                                    detection_results['project'] = project
                                    detection_results['project_config'] = project_config
                                    detection_results['barcode_source'] = 'manual_scanner'
                                    detection_results['detection_method'] = 'standard_processing'
                                    
                                    success = True
                                    
                            else:
                                success = False
                                detection_results = {
                                    'timestamp': datetime.datetime.now().isoformat(),
                                    'barcode': None,
                                    'barcode_scan_failed': True,
                                    'error_message': 'Barcode scan was cancelled'
                                }
                                processed_frame = None
                                
                        except Exception as manual_error:
                            self.logger.error(f"Manual scanner error: {manual_error}")
                            error_msg = f"Error: {str(manual_error)}"
                            self.after(1, lambda msg=error_msg: self.update_barcode_display("", msg))
                            
                            success = False
                            detection_results = {
                                'timestamp': datetime.datetime.now().isoformat(),
                                'barcode': None,
                                'barcode_scan_failed': True,
                                'error_message': f'Manual scanner error: {str(manual_error)}'
                            }
                            processed_frame = None
                            
                    else:
                        # === CAMERA BARCODE MODE (Original with timeout) ===
                        def progress_callback(progress):
                            if not self.barcode_scan_cancelled:
                                self.after(10, lambda p=progress: self.update_barcode_progress(p))
                        
                        # Use the original barcode-first method
                        processed_frame, detection_results, success = self.detector.process_frame_barcode_first(
                            input_frame=None,
                            barcode_timeout=10,
                            progress_callback=progress_callback
                        )
                    
                    # Check if scan was cancelled during processing
                    if self.barcode_scan_cancelled:
                        return
                    
                    # Schedule UI updates immediately (on main thread)
                    if success:
                        # Barcode found, inspection completed
                        self.after(10, lambda f=processed_frame, r=detection_results: self.complete_barcode_scan_success(f, r))
                    else:
                        # Barcode scan failed
                        self.after(10, lambda r=detection_results: self.complete_barcode_scan_failure(r))
                    
                except Exception as e:
                    # Close barcode popup and show error
                    self.logger.error(f"Error in barcode scan task: {e}")
                    if not self.barcode_scan_cancelled:
                        error_msg = str(e)
                        self.after(10, lambda msg=error_msg: self.complete_barcode_scan_error(msg))
            
            # Run barcode scanning in a separate thread
            threading.Thread(target=run_barcode_scan_task, daemon=True).start()
                
        except Exception as e:
            messagebox.showerror("Inspection Error", f"Error starting inspection: {e}")
            return None

    def complete_barcode_scan_success(self, processed_frame, detection_results):
        """Complete successful barcode scan and inspection"""
        try:
            # Close barcode popup
            if self.barcode_popup:
                self.barcode_popup.destroy()
                self.barcode_popup = None
            
            # Convert frame for display
            frame_rgb = cv2.cvtColor(processed_frame, cv2.COLOR_BGR2RGB)
            
            # Put in queue for display
            self.queue.put((frame_rgb, detection_results))
            
            # Save detection results if logging is enabled
            image_path = self.detector.save_inspection_image(processed_frame, detection_results, self.latest_frame_full)
            
            # Store the image path for later use
            self.last_image_path = image_path
            
            # Log to database if logger is enabled
            if self.detector.db_logger:
                self.detector.log_inspection_result(detection_results, image_path)
            
            # Show appropriate results popup based on detection method
            detection_method = detection_results.get('detection_method', '')
            customer = detection_results.get('customer', 'AXC')
            
            # แก้ไขเงื่อนไขการแสดง popup
            if (detection_method == 'dual_pcb_wire_detection' or 
                customer == 'LNK' or 
                'dual_pcb' in detection_method):
                self.show_dual_pcb_result_popup(detection_results, image_path)
            else:
                self.show_result_popup(detection_results, image_path)
            
            self.latest_detection_results = detection_results
            
        except Exception as e:
            self.logger.error(f"Error completing barcode scan: {e}")
            messagebox.showerror("Error", f"Error completing inspection: {e}")

    def complete_barcode_scan_failure(self, detection_results):
        """Complete failed barcode scan"""
        try:
            # Close barcode popup
            if self.barcode_popup:
                self.barcode_popup.destroy()
                self.barcode_popup = None
            
            # Show barcode failure popup
            self.show_barcode_failure_popup()
            
        except Exception as e:
            self.logger.error(f"Error handling barcode scan failure: {e}")
            messagebox.showerror("Error", f"Error handling barcode scan failure: {e}")

    def complete_barcode_scan_error(self, error_msg):
        """Complete barcode scan with error"""
        try:
            # Close barcode popup
            if self.barcode_popup:
                self.barcode_popup.destroy()
                self.barcode_popup = None
            
            # Show error message
            messagebox.showerror("Inspection Error", f"Error during barcode scanning: {error_msg}")
            
        except Exception as e:
            self.logger.error(f"Error handling barcode scan error: {e}")

    def run_inference(self):
        """Run inference on the latest frame with popup indicators (Legacy method)"""
        try:
            if self.last_result_popup:
                self.last_result_popup.destroy()
        except Exception as err:
            self.logger.error(f'Destroy popup found exception {repr(err)}')
        try:
            if self.latest_raw_frame is None:
                messagebox.showinfo("Inference", "No frame available for inference")
                return
            
            # Create and show working popup
            working_popup = self.create_working_popup()
            
            # Create a background task to run inference and update UI after
            def run_inference_task():
                try:
                    # Process frame with detector
                    processed_frame, detection_results = self.detector.process_frame(self.latest_raw_frame)
                    
                    self.logger.info('finished process_frame')
                    # Convert to RGB for Tkinter
                    frame_rgb = cv2.cvtColor(processed_frame, cv2.COLOR_BGR2RGB)
                    
                    # Put in queue for display
                    self.queue.put((frame_rgb, detection_results))
                    
                    # Save detection results if logging is enabled
                    image_path = self.detector.save_inspection_image(processed_frame, detection_results, self.latest_frame_full)
                    
                    del self.latest_raw_frame
                    # Store the image path for later use
                    self.last_image_path = image_path
                    
                    # Log to database if logger is enabled
                    if self.detector.db_logger:
                        self.detector.log_inspection_result(detection_results, image_path)
                    
                    # Schedule UI updates (on main thread)
                    # First destroy working popup
                    self.after(100, lambda: self.safe_destroy(working_popup))
                    # Then show results popup
                    self.after(200, lambda: self.show_result_popup(detection_results, image_path))
                    
                    self.latest_detection_results = detection_results
                    return detection_results
                    
                except Exception as e:
                    # Close working popup and show error
                    err_msg = f"Error running inference: {e}"
                    self.logger.error(err_msg)
                    self.after(100, lambda: self.safe_destroy(working_popup))
                    self.after(200, lambda msg=err_msg: messagebox.showerror("Inference Error", msg))
                    return None
            
            # Run inference in a separate thread to avoid freezing the UI
            threading.Thread(target=run_inference_task, daemon=True).start()
                
        except Exception as e:
            messagebox.showerror("Inference Error", f"Error starting inference: {e}")
            return None
    
    def update_results_panel(self, results):
        """Update the side panel with inspection results"""
        if not results:
            return
            
        # Format timestamp
        timestamp = format_iso_datetime(results['timestamp'])
        self.time_var.set(timestamp)
        
        # Barcode
        self.barcode_var.set(results['barcode'] or "Not detected")
        
        # Project
        self.project_var.set(results['project'] or "Unknown")
        
        # Determine overall result
        color_valid = results['color_valid'] if results['project_color'] is not None else True
        overall_valid = results['is_valid'] and color_valid
        
        # Update result indicator (using bg for tk.Label)
        if overall_valid:
            self.result_indicator.config(text="PASS", fg="green", bg="#e6ffe6")
            self.status_frame.config(bg="#e6ffe6")  # Light green
        else:
            self.result_indicator.config(text="FAIL", fg="red", bg="#ffe6e6")
            self.status_frame.config(bg="#ffe6e6")  # Light red
        
        # Get customer from results (fix the hardcoded issue)
        customer = results.get('customer', 'AXC')  # ✅ Get from results with AXC as fallback
        project_config = results.get('project_config', {})
        
        # Update component counts
        # First clear existing component frames
        for widget in self.counts_frame.winfo_children():
            widget.destroy()
            
        if customer == 'LDL':
            row = 0
            for component, count in results['detected_counts'].items():
                expected = project_config.get("spacer_count", 3) if component == 'spacer' else (
                    results['project_color'] is not None if component == 'sticker' else 
                    project_config.get("label_count", 2))
                
                ttk.Label(self.counts_frame, text=f"{component.capitalize()}:").grid(
                    row=row, column=0, sticky="w", padx=5, pady=2)
                
                count_text = f"{count}/{expected}"
                count_color = "green" if count >= expected else "red"
                count_label = ttk.Label(self.counts_frame, text=count_text, foreground=count_color)
                count_label.grid(row=row, column=1, sticky="w", padx=5, pady=2)
                
                row += 1
                
        elif customer == 'AXC':
            required_counts = {
                "rubber": 1,
                "triangle": 1,
                "curved": 4,
                "screw": 4,
                "black dome": 1,
                "black rectangle": 1,
                "speaker": 1
            }
            row = 0
            for component, count in results['detected_counts'].items():
                expected = required_counts.get(component, 0)
                
                ttk.Label(self.counts_frame, text=f"{class_to_pn.get(component, component).upper()}:").grid(
                    row=row, column=0, sticky="w", padx=5, pady=2)
                
                count_text = f"{count}/{expected}"
                count_color = "green" if count >= expected else "red"
                count_label = ttk.Label(self.counts_frame, text=count_text, foreground=count_color)
                count_label.grid(row=row, column=1, sticky="w", padx=5, pady=2)
                row += 1
                
        elif customer == 'LNK':
            # LNK wire detection display
            wire_validation = results.get('wire_validation_summary', {})
            required_colors = ['Red', 'Yellow', 'Grey', 'Purple']
            
            row = 0
            for color in required_colors:
                count = results['detected_counts'].get(color, 0)
                expected = 2  # LNK expects 2 of each color (dual PCB)
                
                ttk.Label(self.counts_frame, text=f"{color} Wires:").grid(
                    row=row, column=0, sticky="w", padx=5, pady=2)
                
                count_text = f"{count}/{expected}"
                count_color = "green" if count >= expected else "red"
                count_label = ttk.Label(self.counts_frame, text=count_text, foreground=count_color)
                count_label.grid(row=row, column=1, sticky="w", padx=5, pady=2)
                row += 1
            
            # Add wire sequence status
            row += 1
            ttk.Label(self.counts_frame, text="Wire Sequence:").grid(
                row=row, column=0, sticky="w", padx=5, pady=2)
            
            both_valid = wire_validation.get('both_valid', False)
            sequence_text = "OK" if both_valid else "NG"
            sequence_color = "green" if both_valid else "red"
            sequence_label = ttk.Label(self.counts_frame, text=sequence_text, foreground=sequence_color)
            sequence_label.grid(row=row, column=1, sticky="w", padx=5, pady=2)
    
        # Color validation
        if results['project_color'] is not None:
            # Show color frame if not already visible
            if not self.color_frame.winfo_manager():
                self.color_frame.pack(fill="x", pady=5, after=self.counts_frame)
                
            # Clear existing widgets
            for widget in self.color_frame.winfo_children():
                widget.destroy()
                
            # Add color info
            ttk.Label(self.color_frame, text="Expected:").grid(row=0, column=0, sticky="w", padx=5, pady=2)
            ttk.Label(self.color_frame, text=results['project_color']).grid(
                row=0, column=1, sticky="w", padx=5, pady=2)
            
            ttk.Label(self.color_frame, text="Detected:").grid(row=1, column=0, sticky="w", padx=5, pady=2)
            ttk.Label(self.color_frame, text=results['color_name'] or "Not detected").grid(
                row=1, column=1, sticky="w", padx=5, pady=2)
            
            ttk.Label(self.color_frame, text="Status:").grid(row=2, column=0, sticky="w", padx=5, pady=2)
            color_status = "OK" if results['color_valid'] else "NG"
            color_label = ttk.Label(self.color_frame, 
                                  text=color_status,
                                  foreground="green" if results['color_valid'] else "red")
            color_label.grid(row=2, column=1, sticky="w", padx=5, pady=2)
            
            # Configure grid for the color frame
            self.color_frame.columnconfigure(0, weight=1)
            self.color_frame.columnconfigure(1, weight=1)
        else:
            # Hide color frame
            if self.color_frame.winfo_manager():
                self.color_frame.pack_forget()
        
        # Update image if available
        if hasattr(self, 'last_image_path') and self.last_image_path and os.path.exists(self.last_image_path):
            # Load and display thumbnail
            try:
                img = Image.open(self.last_image_path)
                img.thumbnail((200, 150))  # Create small thumbnail
                photo = ImageTk.PhotoImage(img)
                
                # Update image label
                self.image_label.config(image=photo, text="")
                self.image_label.image = photo  # Keep reference
                
                # Enable view button
                self.view_image_btn.config(state="normal")
            except Exception as e:
                self.logger.error(f"Error loading thumbnail: {e}")
                self.image_label.config(image="", text=f"Error loading image: {e}")
        else:
            # No image available
            self.image_label.config(image="", text="No inspection image available")
            self.view_image_btn.config(state="disabled")
        
        # Make sure the scrollbar updates
        self.result_content.update_idletasks()
        self.result_canvas.configure(scrollregion=self.result_canvas.bbox("all"))

    def view_last_image(self):
        """Open the last captured image"""
        if hasattr(self, 'last_image_path') and self.last_image_path and os.path.exists(self.last_image_path):
            open_file(self.last_image_path)
    
    def create_working_popup(self):
        """Create a popup that shows the system is working"""
        # Create popup window
        popup = tk.Toplevel(self)
        popup.title("Processing")
        popup.geometry("300x150")
        popup.resizable(False, False)
        
        # Make it appear on top
        popup.transient(self.parent)
        popup.grab_set()
        
        # Center in screen
        popup.update_idletasks()
        screen_width = popup.winfo_screenwidth()
        screen_height = popup.winfo_screenheight()
        x = (screen_width - popup.winfo_width()) // 2
        y = (screen_height - popup.winfo_height()) // 2
        popup.geometry(f"+{x}+{y}")
        
        # Add a label
        lbl = ttk.Label(popup, text="Running Inspection...", font=('', 12, 'bold'))
        lbl.pack(pady=10)
        
        # Add a progress bar
        progress = ttk.Progressbar(popup, mode="indeterminate", length=200)
        progress.pack(pady=10, padx=20)
        progress.start(10)
        
        # Add a message
        msg = ttk.Label(popup, text="Please wait while the system analyzes the image.")
        msg.pack(pady=10)
        
        # Prevent closing with the X button
        popup.protocol("WM_DELETE_WINDOW", lambda: None)
        
        # Update UI
        popup.update()
        
        return popup
    
    def show_result_popup(self, results, image_path=None):
        """Show a popup with inspection results"""
        if not results:
            return
        
        # Get customer from results (fix the hardcoded issue)
        customer = results.get('customer', 'AXC')  # ✅ Get from results with AXC as fallback
        project_config = results.get('project_config', {})
        
        # Determine overall result
        color_valid = results['color_valid'] if results['project_color'] is not None else True
        overall_valid = results['is_valid'] and color_valid
        
        # Create popup window
        popup = tk.Toplevel(self)
        popup.title(f"{customer} Inspection Result")  # ✅ Show actual customer
        popup.geometry("520x600")
        popup.resizable(False, False)
        
        # Center in screen
        popup.update_idletasks()
        screen_width = popup.winfo_screenwidth()
        screen_height = popup.winfo_screenheight()
        x = (screen_width - popup.winfo_width()) #// 2
        y = (screen_height - popup.winfo_height()) #// 2
        popup.geometry(f"+{x}+{y}")
        
        # Result heading
        if overall_valid:
            bg_color = "#e6ffe6"  # Light green
            result_text = "PASS"
            fg_color = "green"
        else:
            bg_color = "#ffe6e6"  # Light red
            result_text = "FAIL"
            fg_color = "red"
        
        # Create header frame with background color
        header_frame = tk.Frame(popup, bg=bg_color, height=80)
        header_frame.pack(fill='x', pady=0)
        
        # Result label
        result_label = tk.Label(header_frame, text=result_text, 
                               font=('', 36, 'bold'), fg=fg_color, bg=bg_color)
        result_label.pack(pady=15)
        
        # Content frame
        content_frame = ttk.Frame(popup, padding=15)
        content_frame.pack(fill='both', expand=True)
        
        # Basic info
        ttk.Label(content_frame, text="Inspection Details:", font=('', 12, 'bold')).grid(
            row=0, column=0, columnspan=2, sticky='w', pady=(0, 10))
        
        row = 1
        
        # Timestamp
        ttk.Label(content_frame, text="Time:").grid(row=row, column=0, sticky='w', padx=5, pady=2)
        timestamp = format_iso_datetime(results['timestamp'])
        ttk.Label(content_frame, text=timestamp).grid(row=row, column=1, sticky='w', padx=5, pady=2)
        
        row += 1
        # Barcode
        ttk.Label(content_frame, text="Barcode:").grid(row=row, column=0, sticky='w', padx=5, pady=2)
        ttk.Label(content_frame, text=results['barcode'] or "Not detected").grid(
            row=row, column=1, sticky='w', padx=5, pady=2)
            
        row += 1
        # Project
        ttk.Label(content_frame, text="Project:").grid(row=row, column=0, sticky='w', padx=5, pady=2)
        ttk.Label(content_frame, text=results['project'] or "Unknown").grid(
            row=row, column=1, sticky='w', padx=5, pady=2)
        
        # Component counts
        row += 1
        ttk.Separator(content_frame, orient='horizontal').grid(
            row=row, column=0, columnspan=2, sticky='ew', pady=10)
        
        row += 1
        ttk.Label(content_frame, text="Component Counts:", font=('', 11, 'bold')).grid(
            row=row, column=0, columnspan=2, sticky='w', pady=(0, 5))
        
        # Add components
        customer = 'AXC'
        if customer == 'LDL':
            for component, count in results['detected_counts'].items():
                row += 1
                expected = project_config.get("spacer_count", 3) if component == 'spacer' else (
                    results['project_color'] is not None if component == 'sticker' else 
                    project_config.get("label_count", 2))
                
                ttk.Label(content_frame, text=f"{component.capitalize()}:").grid(
                    row=row, column=0, sticky='w', padx=5, pady=2)
                
                count_text = f"{count}/{expected}"
                count_color = "green" if count >= expected else "red"
                count_label = ttk.Label(content_frame, text=count_text, foreground=count_color)
                count_label.grid(row=row, column=1, sticky='w', padx=5, pady=2)
                
        elif customer == 'AXC':
            required_counts = {
                "rubber": 1,
                "triangle": 1,
                "curved": 4,
                "screw": 4,
                "black dome": 1,
                "black rectangle": 1,
                "speaker": 1
            }
            for component, count in results['detected_counts'].items():
                row += 1
                expected = required_counts.get(component, 0)
                
                ttk.Label(content_frame, text=f"{class_to_pn.get(component, component).upper()}:").grid(
                    row=row, column=0, sticky='w', padx=5, pady=2)
                
                count_text = f"{count}/{expected}"
                count_color = "green" if count >= expected else "red"
                count_label = ttk.Label(content_frame, text=count_text, foreground=count_color)
                count_label.grid(row=row, column=1, sticky='w', padx=5, pady=2)
                
        elif customer == 'LNK':
            # LNK wire detection display
            wire_validation = results.get('wire_validation_summary', {})
            required_colors = ['Red', 'Yellow', 'Grey', 'Purple']
            
            for color in required_colors:
                row += 1
                count = results['detected_counts'].get(color, 0)
                expected = 2  # LNK expects 2 of each color (dual PCB)
                
                ttk.Label(content_frame, text=f"{color} Wires:").grid(
                    row=row, column=0, sticky='w', padx=5, pady=2)
                
                count_text = f"{count}/{expected}"
                count_color = "green" if count >= expected else "red"
                count_label = ttk.Label(content_frame, text=count_text, foreground=count_color)
                count_label.grid(row=row, column=1, sticky='w', padx=5, pady=2)
            
            # Add wire sequence validation
            row += 1
            ttk.Separator(content_frame, orient='horizontal').grid(
                row=row, column=0, columnspan=2, sticky='ew', pady=10)
            
            row += 1
            ttk.Label(content_frame, text="Wire Sequence Validation:", font=('', 11, 'bold')).grid(
                row=row, column=0, columnspan=2, sticky='w', pady=(0, 5))
            
            row += 1
            ttk.Label(content_frame, text="PCB1 Sequence:").grid(row=row, column=0, sticky='w', padx=5, pady=2)
            pcb1_valid = wire_validation.get('pcb1_valid', False)
            pcb1_text = "OK" if pcb1_valid else "NG"
            pcb1_color = "green" if pcb1_valid else "red"
            ttk.Label(content_frame, text=pcb1_text, foreground=pcb1_color).grid(
                row=row, column=1, sticky='w', padx=5, pady=2)
            
            row += 1
            ttk.Label(content_frame, text="PCB2 Sequence:").grid(row=row, column=0, sticky='w', padx=5, pady=2)
            pcb2_valid = wire_validation.get('pcb2_valid', False)
            pcb2_text = "OK" if pcb2_valid else "NG"
            pcb2_color = "green" if pcb2_valid else "red"
            ttk.Label(content_frame, text=pcb2_text, foreground=pcb2_color).grid(
                row=row, column=1, sticky='w', padx=5, pady=2)
            
        # Color validation if applicable
        if results['project_color'] is not None:
            row += 1
            ttk.Separator(content_frame, orient='horizontal').grid(
                row=row, column=0, columnspan=2, sticky='ew', pady=10)
            
            row += 1
            ttk.Label(content_frame, text="Color Validation:", font=('', 11, 'bold')).grid(
                row=row, column=0, columnspan=2, sticky='w', pady=(0, 5))
            
            row += 1
            ttk.Label(content_frame, text="Expected:").grid(row=row, column=0, sticky='w', padx=5, pady=2)
            ttk.Label(content_frame, text=results['project_color']).grid(
                row=row, column=1, sticky='w', padx=5, pady=2)
            
            row += 1
            ttk.Label(content_frame, text="Detected:").grid(row=row, column=0, sticky='w', padx=5, pady=2)
            ttk.Label(content_frame, text=results['color_name'] or "Not detected").grid(
                row=row, column=1, sticky='w', padx=5, pady=2)
            
            row += 1
            ttk.Label(content_frame, text="Status:").grid(row=row, column=0, sticky='w', padx=5, pady=2)
            color_status = "OK" if results['color_valid'] else "NG"
            color_label = ttk.Label(content_frame, 
                                  text=color_status,
                                  foreground="green" if results['color_valid'] else "red")
            color_label.grid(row=row, column=1, sticky='w', padx=5, pady=2)
        
        # Close button at the bottom
        button_frame = ttk.Frame(popup)
        button_frame.pack(fill='x', padx=15, pady=15)
        
        close_btn = ttk.Button(button_frame, text="Close", command=popup.destroy, width=15)
        close_btn.pack(side='right', padx=5)
        
        # If we have an image path, add a button to view it
        if image_path and os.path.exists(image_path):
            view_img_btn = ttk.Button(button_frame, text="View Image", 
                                    command=lambda: open_file(image_path), width=15)
            view_img_btn.pack(side='right', padx=5)
        self.last_result_popup = popup
        
        # Focus on popup
        popup.focus_set()

    def show_dual_pcb_result_popup(self, results, image_path=None):
        """Show popup with dual PCB inspection results - enhanced for LNK"""
        if not results:
            return
        
        # ตรวจสอบ customer และ detection method
        customer = results.get('customer', 'AXC')
        is_wire_detection = (
            results.get('detection_method') == 'dual_pcb_wire_detection' or 
            customer == 'LNK'
        )
        
        # Determine overall result
        overall_valid = results.get('is_valid', False)
        
        # Create popup window
        popup_title = f"Dual PCB {customer} "
        if is_wire_detection:
            popup_title += "Wire Detection Result"
        else:
            popup_title += "Inspection Result"
        
        popup = tk.Toplevel(self)
        popup.title(popup_title)
        popup.geometry("900x800")  # เพิ่มขนาดให้รองรับภาพ PCB
        popup.resizable(False, False)
        
        # Create main frame with scrollable area
        main_frame = ttk.Frame(popup)
        main_frame.pack(fill='both', expand=True, padx=10, pady=10)
        
        # Canvas and scrollbar for scrollable content
        canvas = tk.Canvas(main_frame)
        scrollbar = ttk.Scrollbar(main_frame, orient="vertical", command=canvas.yview)
        scrollable_frame = ttk.Frame(canvas)
        
        scrollable_frame.bind(
            "<Configure>",
            lambda e: canvas.configure(scrollregion=canvas.bbox("all"))
        )
        
        canvas.create_window((0, 0), window=scrollable_frame, anchor="nw")
        canvas.configure(yscrollcommand=scrollbar.set)
        
        # Pack canvas and scrollbar
        canvas.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")
        
        # Overall result header
        result_color = "#d4edda" if overall_valid else "#f8d7da"
        result_text_color = "#155724" if overall_valid else "#721c24"
        result_text = "PASS" if overall_valid else "FAIL"
        
        header_frame = tk.Frame(scrollable_frame, bg=result_color, relief='raised', bd=2)
        header_frame.pack(fill='x', pady=(0, 10))
        
        tk.Label(header_frame, text=result_text, font=('Arial', 20, 'bold'),
                bg=result_color, fg=result_text_color).pack(pady=10)
        
        # Overview information
        overview_frame = ttk.LabelFrame(scrollable_frame, text="Inspection Overview", padding=10)
        overview_frame.pack(fill='x', pady=(0, 10))
        
        row = 0
        # Basic info
        ttk.Label(overview_frame, text="Time:").grid(row=row, column=0, sticky='w', padx=5, pady=2)
        ttk.Label(overview_frame, text=format_iso_datetime(results['timestamp'])).grid(
            row=row, column=1, sticky='w', padx=5, pady=2)
        
        row += 1
        ttk.Label(overview_frame, text="Barcode:").grid(row=row, column=0, sticky='w', padx=5, pady=2)
        ttk.Label(overview_frame, text=results['barcode'] or "Not detected").grid(
            row=row, column=1, sticky='w', padx=5, pady=2)
        
        row += 1
        ttk.Label(overview_frame, text="Project:").grid(row=row, column=0, sticky='w', padx=5, pady=2)
        ttk.Label(overview_frame, text=results['project'] or "Unknown").grid(
            row=row, column=1, sticky='w', padx=5, pady=2)
        
        row += 1
        ttk.Label(overview_frame, text="Customer:").grid(row=row, column=0, sticky='w', padx=5, pady=2)
        ttk.Label(overview_frame, text=customer).grid(row=row, column=1, sticky='w', padx=5, pady=2)
        
        # PCB Images Frame
        pcb_images_frame = ttk.LabelFrame(scrollable_frame, text="PCB Crop Images", padding=10)
        pcb_images_frame.pack(fill='x', pady=(0, 10))
        
        # Display PCB crop images
        pcb_results = results.get('pcb_results', {})
        col = 0
        for pcb_name in ['pcb1', 'pcb2']:
            pcb_result = pcb_results.get(pcb_name)
            if pcb_result:
                # Create frame for this PCB
                pcb_frame = ttk.Frame(pcb_images_frame)
                pcb_frame.grid(row=0, column=col, padx=10, pady=5, sticky='nsew')
                
                # PCB title
                status = "OK" if pcb_result.get('order_valid', False) else "NG"
                status_color = "green" if pcb_result.get('order_valid', False) else "red"
                
                title_label = tk.Label(pcb_frame, text=f"{pcb_name.upper()} - {status}", 
                                    font=('Arial', 12, 'bold'), fg=status_color)
                title_label.pack(pady=(0, 5))
                
                # Try to get processed image first, then original crop
                pcb_image = None
                if 'processed_image' in pcb_result and pcb_result['processed_image'] is not None:
                    pcb_image = pcb_result['processed_image']
                elif 'original_crop' in pcb_result and pcb_result['original_crop'] is not None:
                    pcb_image = pcb_result['original_crop']
                
                if pcb_image is not None:
                    try:
                        # Convert from BGR to RGB for display
                        if len(pcb_image.shape) == 3:
                            pcb_image_rgb = cv2.cvtColor(pcb_image, cv2.COLOR_BGR2RGB)
                        else:
                            pcb_image_rgb = pcb_image
                        
                        # Resize for display (maintain aspect ratio)
                        display_size = (200, 200)
                        h, w = pcb_image_rgb.shape[:2]
                        aspect = w / h
                        
                        if aspect > 1:
                            new_w = display_size[0]
                            new_h = int(new_w / aspect)
                        else:
                            new_h = display_size[1]
                            new_w = int(new_h * aspect)
                        
                        pcb_image_resized = cv2.resize(pcb_image_rgb, (new_w, new_h))
                        
                        # Convert to PIL and then to PhotoImage
                        pil_image = Image.fromarray(pcb_image_resized)
                        photo = ImageTk.PhotoImage(pil_image)
                        
                        # Create label to display image
                        image_label = tk.Label(pcb_frame, image=photo)
                        image_label.image = photo  # Keep a reference
                        image_label.pack()
                        
                        # Add object count info
                        object_count = pcb_result.get('total_objects', 0)
                        count_label = tk.Label(pcb_frame, text=f"Objects: {object_count}")
                        count_label.pack(pady=(5, 0))
                        
                    except Exception as e:
                        self.logger.error(f"Error displaying {pcb_name} image: {e}")
                        error_label = tk.Label(pcb_frame, text="Image display error", fg="red")
                        error_label.pack()
                else:
                    # No image available
                    no_image_label = tk.Label(pcb_frame, text="No image available", fg="gray")
                    no_image_label.pack()
                
                col += 1
        
        # Configure grid weights for proper alignment
        pcb_images_frame.grid_columnconfigure(0, weight=1)
        pcb_images_frame.grid_columnconfigure(1, weight=1)
        
        # Component counts or wire detection results
        if customer == 'LNK' or is_wire_detection:
            # Wire detection results
            wire_frame = ttk.LabelFrame(scrollable_frame, text="Wire Detection Results", padding=10)
            wire_frame.pack(fill='x', pady=(0, 10))
            
            wire_validation = results.get('wire_validation_summary', {})
            
            # Wire counts
            wire_row = 0
            required_colors = ['Red', 'Yellow', 'Grey', 'Purple']
            for color in required_colors:
                count = results['detected_counts'].get(color, 0)
                expected = 2  # LNK expects 2 of each color (dual PCB)
                
                ttk.Label(wire_frame, text=f"{color} Wires:").grid(
                    row=wire_row, column=0, sticky='w', padx=5, pady=2)
                
                count_text = f"{count}/{expected}"
                count_color = "green" if count >= expected else "red"
                count_label = tk.Label(wire_frame, text=count_text, fg=count_color)
                count_label.grid(row=wire_row, column=1, sticky='w', padx=5, pady=2)
                wire_row += 1
            
            # Wire sequence validation
            wire_row += 1
            ttk.Separator(wire_frame, orient='horizontal').grid(
                row=wire_row, column=0, columnspan=2, sticky='ew', pady=10)
            
            wire_row += 1
            ttk.Label(wire_frame, text="Wire Sequence Validation:", font=('', 11, 'bold')).grid(
                row=wire_row, column=0, columnspan=2, sticky='w', pady=(0, 5))
            
            wire_row += 1
            ttk.Label(wire_frame, text="PCB1 Sequence:").grid(row=wire_row, column=0, sticky='w', padx=5, pady=2)
            pcb1_valid = wire_validation.get('pcb1_valid', False)
            pcb1_text = "OK" if pcb1_valid else "NG"
            pcb1_color = "green" if pcb1_valid else "red"
            tk.Label(wire_frame, text=pcb1_text, fg=pcb1_color).grid(
                row=wire_row, column=1, sticky='w', padx=5, pady=2)
            
            wire_row += 1
            ttk.Label(wire_frame, text="PCB2 Sequence:").grid(row=wire_row, column=0, sticky='w', padx=5, pady=2)
            pcb2_valid = wire_validation.get('pcb2_valid', False)
            pcb2_text = "OK" if pcb2_valid else "NG"
            pcb2_color = "green" if pcb2_valid else "red"
            tk.Label(wire_frame, text=pcb2_text, fg=pcb2_color).grid(
                row=wire_row, column=1, sticky='w', padx=5, pady=2)
            
        else:
            # Standard component detection results
            counts_frame = ttk.LabelFrame(scrollable_frame, text="Component Counts", padding=10)
            counts_frame.pack(fill='x', pady=(0, 10))
            
            required_counts = {
                "rubber": 1, "triangle": 1, "curved": 4, "screw": 4,
                "black dome": 1, "black rectangle": 1, "speaker": 1
            }
            
            count_row = 0
            for component, count in results['detected_counts'].items():
                expected = required_counts.get(component, 0)
                
                ttk.Label(counts_frame, text=f"{component.upper()}:").grid(
                    row=count_row, column=0, sticky='w', padx=5, pady=2)
                
                count_text = f"{count}/{expected}"
                count_color = "green" if count >= expected else "red"
                count_label = tk.Label(counts_frame, text=count_text, fg=count_color)
                count_label.grid(row=count_row, column=1, sticky='w', padx=5, pady=2)
                count_row += 1
        
        # Close button
        button_frame = ttk.Frame(scrollable_frame)
        button_frame.pack(fill='x', pady=(10, 0))
        
        ttk.Button(button_frame, text="Close", command=popup.destroy).pack(side='right', padx=5)
        
        # Make popup modal
        popup.transient(self)
        popup.grab_set()
        
        # Center the popup
        popup.update_idletasks()
        x = (popup.winfo_screenwidth() // 2) - (popup.winfo_width() // 2)
        y = (popup.winfo_screenheight() // 2) - (popup.winfo_height() // 2)
        popup.geometry(f"+{x}+{y}")
    
    def safe_destroy(self, popup):
        try:
            popup.destroy()
        except Exception as e:
            self.logger.error(f"Exception destroying popup: {e}")
    def toggle_pause(self):
        """Toggle pause state"""
        self.paused = not self.paused
        self.pause_btn.config(text="Resume Feed" if self.paused else "Pause Feed")
    
    def capture_image(self):
        """Capture current frame"""
        try:
            if hasattr(self, 'photo') and self.photo:
                # Get current timestamp
                timestamp = get_timestamp_str()
                
                # Create filename
                filename = f"capture_{timestamp}.jpg"
                filepath = os.path.join(self.capture_dir, filename)
                
                # Save the image
                img = ImageTk.getimage(self.photo)
                img_rgb = img.convert('RGB')
                img_rgb.save(filepath)
                
                messagebox.showinfo("Capture Saved", f"Image saved to {filepath}")
        except Exception as e:
            messagebox.showerror("Error", f"Failed to capture image: {e}")