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
        self.canvas = tk.Canvas(self.camera_frame, bg="black")
        self.canvas.pack(fill="both", expand=True)
        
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

        # Bottom row - Action buttons
        action_frame = ttk.Frame(self.control_frame)
        action_frame.pack(fill="x", pady=5)
        
        # Run Inference button (now labeled as "Start Inspection")
        self.inference_btn = ttk.Button(action_frame, text="Start Inspection", 
                                       command=self.run_inspection_barcode_first)
        self.inference_btn.pack(side="left", padx=5)
        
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
            popup.geometry("500x320")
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
        
        # Show serial port info for manual scanner
        if self.use_manual_scanner.get():
            port_info = f"Serial Port: {self.selected_serial_port.get()}"
            ttk.Label(popup, text=port_info, font=('', 10), foreground="blue").pack(pady=2)
        
        # Progress bar with time indication
        self.barcode_progress = ttk.Progressbar(popup, mode="determinate", length=350)
        self.barcode_progress.pack(pady=10, padx=20)
        
        # Time remaining label - different for manual vs camera
        if self.use_manual_scanner.get():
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
            
            # Entry to show scanned barcode (read-only)
            self.barcode_display_var = tk.StringVar(value="")
            barcode_entry = ttk.Entry(barcode_frame, textvariable=self.barcode_display_var, 
                                    state="readonly", font=('Courier', 10), width=45)
            barcode_entry.pack(fill="x", pady=(5, 0))
        
        # Instructions based on scanner mode
        if self.use_manual_scanner.get():
            instruction_text = "Please scan the barcode using the handheld scanner.\nNo timeout - scanner will wait indefinitely until scan or cancel."
        else:
            instruction_text = "Please ensure the barcode is visible and clearly positioned in the camera view."
        
        ttk.Label(popup, text=instruction_text, wraplength=450, justify='center', font=('', 10)).pack(pady=10)
        
        # Cancel button
        cancel_btn = ttk.Button(popup, text="Cancel Inspection", command=self.cancel_barcode_scan)
        cancel_btn.pack(pady=10)
        
        # Prevent closing with the X button - redirect to cancel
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

    def run_inspection_barcode_first(self):
        """Run inspection with barcode-first approach (support manual scanner or camera)"""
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
            
            # Reset cancel flag
            self.barcode_scan_cancelled = False
            
            # Create and show barcode scanning popup
            self.barcode_popup = self.create_barcode_scanning_popup()
            
            # Create a background task to run barcode scanning and update UI after
            def run_barcode_scan_task():
                try:
                    # Check if manual scanner is enabled
                    if self.use_manual_scanner.get():
                        # === MANUAL SCANNER MODE (NO TIMEOUT) ===
                        try:
                            # Update popup to show manual scanner mode
                            if self.barcode_popup and hasattr(self, 'time_remaining_var'):
                                self.after(10, lambda: self.time_remaining_var.set("Ready for scanner input..."))
                            
                            # Configure manual scanner
                            self.detector.manual_scanner.set_serial_config(
                                port=self.selected_serial_port.get(),
                                baudrate=9600,
                                timeout=0.1  # Very short timeout for non-blocking reads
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
                                    timeout=0.1,  # Very short timeout for non-blocking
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
                                progress_counter = 10  # Start from 10%
                                while not self.barcode_scan_cancelled:
                                    # Animate progress bar to show activity (cycle between 10-90%)
                                    progress_counter += 2
                                    if progress_counter > 90:
                                        progress_counter = 10
                                    self.after(1, lambda p=progress_counter: self.update_barcode_progress(p))
                                    self.after(1, lambda: self.time_remaining_var.set("Waiting for scan... (no timeout)"))
                                    
                                    # Try to read data immediately when available
                                    if ser.in_waiting > 0:
                                        try:
                                            # Read all available data
                                            raw_data = ser.read(ser.in_waiting)
                                            if raw_data:
                                                # Decode the barcode data
                                                barcode_text = raw_data.decode('utf-8', errors='ignore').strip()
                                                
                                                # Remove common scanner suffixes (CR, LF, etc.)
                                                barcode_text = barcode_text.replace('\r', '').replace('\n', '').strip()
                                                
                                                if barcode_text and len(barcode_text) > 3:  # Valid barcode minimum length
                                                    barcode_data = barcode_text
                                                    scan_success = True
                                                    
                                                    # Try to get project info (use default if not found)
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
                                    
                                    # Very short sleep to prevent excessive CPU usage
                                    time.sleep(0.05)  # 50ms
                                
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
                                
                                # Update progress to completion
                                self.after(1, lambda: self.update_barcode_progress(100))
                                self.after(1, lambda: self.time_remaining_var.set("Processing..."))
                                
                                # Use default project if not found
                                if not project:
                                    project = "AXC"
                                    project_config = {
                                        "customer": "AXC",
                                        "description": "Default AXC Project"
                                    }
                                    self.logger.warning(f"Using default project for barcode: {barcode_data}")
                                
                                # Process with manual barcode using the latest frame
                                processed_frame, detection_results = self.detector.process_frame(self.latest_raw_frame)
                                
                                # Add barcode information to results
                                detection_results['barcode'] = barcode_data
                                detection_results['project'] = project
                                detection_results['project_config'] = project_config
                                detection_results['barcode_source'] = 'manual_scanner'
                                
                                success = True
                                
                            else:
                                # This should only happen if cancelled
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
                            # Fix: Capture the error message properly for lambda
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
                        # Progress callback for camera barcode scanning
                        def progress_callback(progress):
                            if not self.barcode_scan_cancelled:
                                self.after(10, lambda p=progress: self.update_barcode_progress(p))
                        
                        # Use the original barcode-first method
                        processed_frame, detection_results, success = self.detector.process_frame_barcode_first(
                            input_frame=None,  # Let it capture its own frames for barcode scanning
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
            
            # Run barcode scanning in a separate thread to avoid freezing the UI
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
            
            # Show results popup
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
        
        customer = 'AXC'
        # Update component counts
        # First clear existing component frames
        for widget in self.counts_frame.winfo_children():
            widget.destroy()
        if customer == 'LDL':
                
            row = 0
            for component, count in results['detected_counts'].items():
                project_config = results.get('project_config', {})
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
                expected = required_counts[component]
                
                ttk.Label(self.counts_frame, text=f"{class_to_pn[component].upper()}:").grid(
                    row=row, column=0, sticky="w", padx=5, pady=2)
                
                count_text = f"{count}/{expected}"
                count_color = "green" if count >= expected else "red"
                count_label = ttk.Label(self.counts_frame, text=count_text, foreground=count_color)
                count_label.grid(row=row, column=1, sticky="w", padx=5, pady=2)
                row += 1
        # Configure grid for the counts frame so labels align properly
        self.counts_frame.columnconfigure(0, weight=1)
        self.counts_frame.columnconfigure(1, weight=1)
        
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
        
        # Determine overall result
        color_valid = results['color_valid'] if results['project_color'] is not None else True
        overall_valid = results['is_valid'] and color_valid
        
        # Create popup window
        popup = tk.Toplevel(self)
        popup.title("Inspection Result")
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
                project_config = results.get('project_config', {})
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
                project_config = results.get('project_config', {})
                expected = required_counts[component]
                
                ttk.Label(content_frame, text=f"{class_to_pn[component].upper()}:").grid(
                    row=row, column=0, sticky='w', padx=5, pady=2)
                
                count_text = f"{count}/{expected}"
                count_color = "green" if count >= expected else "red"
                count_label = ttk.Label(content_frame, text=count_text, foreground=count_color)
                count_label.grid(row=row, column=1, sticky='w', padx=5, pady=2)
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