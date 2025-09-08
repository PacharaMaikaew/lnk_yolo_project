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

        # Auto-configure mode variables (from config.json)
        self.use_dual_pcb_mode = tk.BooleanVar(value=False)
        self.use_dual_serial_mode = tk.BooleanVar(value=False)
        self.current_project_name = None
        self.current_project_config = None

        # ✅ ADD MISSING VARIABLE: Project name display variable
        self.project_name_var = tk.StringVar(value="No Project Selected")

        # ✅ ADD MISSING: Mode description label
        self.mode_description = None  # Will be created in setup_ui

        # Create PCB cropper instance
        self.pcb_cropper = PCBCropper(detector=self.detector)

        # ✅ ADD: Automatic migration of single PCB projects
        try:
            migration_result = self.detector.config_manager.migrate_single_pcb_projects_to_dual_structure()
            if migration_result:
                self.logger.info("Successfully migrated single PCB projects to dual structure")
        except Exception as e:
            self.logger.warning(f"Could not perform project migration: {e}")

         # ✅ Initialize PCB cropper with coordinates from config
        try:
            default_coords = self.detector.config_manager.get_pcb_coordinates()
            for pcb_name, coords in default_coords.items():
                self.pcb_cropper.set_pcb_crop_coordinates(pcb_name, coords)
            self.logger.info(f"Initialized PCB cropper with coordinates: {default_coords}")
        except Exception as e:
            self.logger.warning(f"Could not initialize PCB cropper coordinates: {e}")

    # ✅ ADD: Try to load a default project if available
        try:
            projects = self.detector.config_manager.get_all_projects()
            if projects:
                # Use first available project as default
                default_project_name = list(projects.keys())[0]
                default_project_config = projects[default_project_name]
                self.auto_configure_processing_mode(default_project_name, default_project_config)
                self.logger.info(f"Auto-loaded default project: {default_project_name}")
        except Exception as e:
            self.logger.warning(f"Could not load default project: {e}")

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

        
        # ✅ NEW: Project Status frame (auto-configured based on project)
        project_frame = ttk.LabelFrame(self.control_frame, text="Project Configuration (Auto)", padding=5)
        project_frame.pack(fill="x", pady=(5, 5))

        # Project name display
        self.project_name_var = tk.StringVar(value="No project selected")
        ttk.Label(project_frame, text="Project:").pack(side="left", padx=5)
        project_label = ttk.Label(project_frame, textvariable=self.project_name_var, 
                                font=('', 10, 'bold'), foreground="blue")
        project_label.pack(side="left", padx=5)

        # Mode description label (auto-updated based on project config)
        self.mode_description = ttk.Label(
            project_frame, 
            text="Select a project in Configuration tab to auto-configure modes", 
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

    def auto_configure_processing_mode(self, project_name, project_config):
        """Auto-configure processing mode based on project configuration"""
        try:
            self.current_project_name = project_name
            self.current_project_config = project_config
            
            # ✅ SAFE UPDATE: Only update if widget exists
            if hasattr(self, 'project_name_var'):
                self.project_name_var.set(project_name)
            else:
                self.logger.warning("project_name_var not initialized yet")
            
            # Get PCB configuration from project
            pcb1_enabled = project_config.get('pcb1_enabled', True)
            pcb2_enabled = project_config.get('pcb2_enabled', True)
            dual_pcb = project_config.get('dual_pcb', False)
            dual_serial_support = project_config.get('dual_serial_support', False)
            customer = project_config.get('customer', 'AXC')
            
            # ✅ FORCE dual_pcb=true for single PCB projects
            if (pcb1_enabled and not pcb2_enabled) or (not pcb1_enabled and pcb2_enabled):
                if not dual_pcb:
                    self.logger.warning(f"Project {project_name} is single PCB but dual_pcb=false. Auto-correcting...")
                    dual_pcb = True
                    dual_serial_support = False
                    
                    # Update the project config
                    project_config['dual_pcb'] = True
                    project_config['dual_serial_support'] = False
                    self.detector.config_manager.update_project_full(project_name, project_config)
            
            # Auto-configure modes based on project settings
            self.use_dual_pcb_mode.set(dual_pcb)
            self.use_dual_serial_mode.set(dual_serial_support)
            
            # ✅ UPDATE PCB CROPPER WITH PROJECT COORDINATES
            pcb_coordinates = project_config.get('pcb_coordinates', {})
            if pcb_coordinates:
                for pcb_name, coords in pcb_coordinates.items():
                    if isinstance(coords, list) and len(coords) == 4:
                        self.pcb_cropper.set_pcb_crop_coordinates(pcb_name, tuple(coords))
                        self.logger.info(f"Set {pcb_name} coordinates to {coords} from project {project_name}")
            
            # Update mode description if method exists
            if hasattr(self, '_update_mode_description_from_project'):
                self._update_mode_description_from_project(project_config)
            
            self.logger.info(f"Auto-configured modes for project {project_name}: "
                        f"dual_pcb={dual_pcb}, dual_serial={dual_serial_support}, "
                        f"pcb1_enabled={pcb1_enabled}, pcb2_enabled={pcb2_enabled}")
            
        except Exception as e:
            self.logger.error(f"Error auto-configuring processing mode: {e}")
            import traceback
            self.logger.error(f"Full traceback: {traceback.format_exc()}")    

    def _update_mode_description_from_project(self, project_config):
        """Update the mode description based on project configuration"""
        try:
            pcb1_enabled = project_config.get('pcb1_enabled', True)
            pcb2_enabled = project_config.get('pcb2_enabled', True)
            dual_pcb = project_config.get('dual_pcb', False)
            dual_serial_support = project_config.get('dual_serial_support', False)
            customer = project_config.get('customer', 'AXC')
            
            if dual_serial_support and pcb1_enabled and pcb2_enabled:
                description = f"Dual Serial Mode ({customer}): Scan 2 barcodes, inspect both PCBs"
                color = "blue"
            elif dual_pcb and pcb1_enabled and pcb2_enabled:
                description = f"Dual PCB Mode ({customer}): Inspect both PCB1 and PCB2 with same barcode"
                color = "green"
            elif dual_pcb and pcb1_enabled and not pcb2_enabled:
                description = f"PCB1 Only Mode ({customer}): Inspect PCB1 area only"
                color = "orange"
            elif dual_pcb and not pcb1_enabled and pcb2_enabled:
                description = f"PCB2 Only Mode ({customer}): Inspect PCB2 area only"
                color = "orange"
            else:
                description = f"Standard Mode ({customer}): Single image processing"
                color = "gray"
            
            self.mode_description.config(text=description, foreground=color)
            
        except Exception as e:
            self.logger.error(f"Error updating mode description: {e}")
            self.mode_description.config(text="Error loading project configuration", foreground="red")

    def validate_and_update_pcb_coordinates(self, project_name=None):
        """Validate and update PCB coordinates for the current project"""
        try:
            if project_name is None:
                project_name = self.current_project_name
            
            if project_name:
                # Get coordinates from config for this project
                pcb_coordinates = self.detector.config_manager.get_pcb_coordinates(project_name)
                
                # Update PCB cropper
                for pcb_name, coords in pcb_coordinates.items():
                    self.pcb_cropper.set_pcb_crop_coordinates(pcb_name, coords)
                
                self.logger.info(f"Updated PCB coordinates for project {project_name}: {pcb_coordinates}")
                return True
            else:
                self.logger.warning("No project name available for coordinate validation")
                return False
                
        except Exception as e:
            self.logger.error(f"Error validating PCB coordinates: {e}")
            return False    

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
                    # Capture frame
                    frame_full = self.detector.picam2.capture_array()
                    frame = cv2.resize(frame_full, self.detector.resize_shape)
                    
                    # Store latest frames
                    self.latest_raw_frame = frame
                    self.latest_frame_full = frame_full  # Add this line
                    
                    # Convert for display
                    if frame.shape[2] == 4:
                        frame = cv2.cvtColor(frame, cv2.COLOR_RGBA2BGR)
                    frame_rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                    
                    # Put in queue for display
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
        try:
            if self.barcode_popup and hasattr(self, 'barcode_progress'):
                # Check if widget still exists
                if self.barcode_progress.winfo_exists():
                    self.barcode_progress['value'] = progress_percent
                    
                    # Update popup
                    if self.barcode_popup.winfo_exists():
                        self.barcode_popup.update()
        except Exception as e:
            self.logger.error(f"Error updating barcode progress: {e}")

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
        """Process dual PCB inspection with serial mapping using PCBCropper"""
        try:
            # Update PCB cropper coordinates if we have project info
            if scan_results.get('pcb1_config') and scan_results['pcb1_config'].get('pcb_coordinates'):
                pcb_coords = scan_results['pcb1_config']['pcb_coordinates']
                for pcb_name, coords in pcb_coords.items():
                    if isinstance(coords, list) and len(coords) == 4:
                        self.pcb_cropper.set_pcb_crop_coordinates(pcb_name, tuple(coords))
            
            # Extract both PCB areas using PCB cropper
            pcb_areas = self.pcb_cropper.extract_dual_pcb_areas(full_image, crop_only=False)
            
            # Create scan results structure for detector
            processed_scan_results = {
                'pcb1_barcode': scan_results['pcb1_barcode'],
                'pcb2_barcode': scan_results['pcb2_barcode'],
                'pcb1_project': scan_results['pcb1_project'],
                'pcb2_project': scan_results['pcb2_project'],
                'pcb1_config': scan_results['pcb1_config'],
                'pcb2_config': scan_results['pcb2_config'],
                'scan_mode': 'dual_serial',
                'pcb_areas': pcb_areas  # Add the cropped areas
            }
            
            # Use detector's dual PCB processing
            processed_frame, detection_results = self.detector.process_dual_pcb_with_serial_mapping(
                full_image, processed_scan_results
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
    def show_dual_serial_result_popup(self, detection_results, image_path=None):
        """Show dual serial inspection results - Fixed PCB info display"""
        try:
            # Get customer from detection results
            customer = self._get_customer_from_detection_results(detection_results)
            
            # Check if this is wire detection
            is_wire_detection = 'wire_validation_summary' in detection_results
            
            # Create the popup window
            popup = tk.Toplevel(self)
            popup.title(f"Dual PCB Inspection Results - {customer}")
            popup.geometry("1200x800")
            popup.resizable(True, True)
            popup.transient(self.parent)
            popup.grab_set()
            
            # Center the popup
            popup.update_idletasks()
            screen_width = popup.winfo_screenwidth()
            screen_height = popup.winfo_screenheight()
            x = (screen_width - popup.winfo_width()) // 2
            y = (screen_height - popup.winfo_height()) // 2
            popup.geometry(f"+{x}+{y}")
            
            # Main frame with padding
            main_frame = ttk.Frame(popup, padding=20)
            main_frame.pack(fill='both', expand=True)
            
            # ===== HEADER SECTION =====
            header_frame = tk.Frame(main_frame)
            header_frame.pack(fill='x', pady=(0, 20))
            
            # Overall status
            is_valid = detection_results.get('is_valid', False)
            status_color = "green" if is_valid else "red"
            status_bg = "#e6ffe6" if is_valid else "#ffe6e6"
            status_text = "PASS" if is_valid else "FAIL"
            
            # Status banner
            status_banner = tk.Frame(header_frame, bg=status_bg, relief='raised', bd=2)
            status_banner.pack(fill='x', pady=(0, 10))
            
            tk.Label(status_banner, text=f"OVERALL STATUS: {status_text}", 
                    font=('Arial', 18, 'bold'), fg=status_color, bg=status_bg).pack(pady=15)
            
            # General Information Section
            info_frame = ttk.LabelFrame(header_frame, text="Inspection Information", padding=10)
            info_frame.pack(fill='x', pady=(10, 0))
            
            # Create 2x3 grid for information
            info_data = [
                ("Time:", format_iso_datetime(detection_results.get('timestamp', ''))),
                ("Project:", detection_results.get('project', 'Unknown')),
                ("Customer:", customer),
                ("Detection Method:", detection_results.get('detection_method', 'Unknown')),
                ("Processing Mode:", "Wire Detection" if is_wire_detection else "Component Detection"),
                ("PCBs Processed:", str(detection_results.get('pcb_areas_processed', 0)))
            ]
            
            for i, (label, value) in enumerate(info_data):
                row = i // 3
                col = (i % 3) * 2
                
                ttk.Label(info_frame, text=label, font=('Arial', 10, 'bold')).grid(
                    row=row, column=col, sticky='w', padx=(5, 10), pady=5)
                ttk.Label(info_frame, text=value, font=('Arial', 10)).grid(
                    row=row, column=col+1, sticky='w', padx=(0, 20), pady=5)
            
            # Configure grid weights
            for i in range(6):
                info_frame.grid_columnconfigure(i, weight=1)
            
            # ===== PCB RESULTS SECTION =====
            pcb_container = ttk.Frame(main_frame)
            pcb_container.pack(fill='both', expand=True, pady=(20, 0))
            
            # Get PCB results
            pcb_results = detection_results.get('pcb_results', {})
            pcb_mapping = detection_results.get('pcb_mapping', {})
            
            # Create side-by-side PCB frames
            pcb1_frame = ttk.LabelFrame(pcb_container, text="PCB1 Results", padding=15)
            pcb1_frame.pack(side='left', fill='both', expand=True, padx=(0, 10))
            
            pcb2_frame = ttk.LabelFrame(pcb_container, text="PCB2 Results", padding=15)
            pcb2_frame.pack(side='right', fill='both', expand=True, padx=(10, 0))
            
            # Process each PCB
            for pcb_name, frame in [('pcb1', pcb1_frame), ('pcb2', pcb2_frame)]:
                pcb_result = pcb_results.get(pcb_name, {})
                pcb_info = pcb_mapping.get(pcb_name, {})
                
                # PCB Header with status
                pcb_header = tk.Frame(frame)
                pcb_header.pack(fill='x', pady=(0, 15))
                
                # Check if marked as NG
                is_marked_ng = pcb_result.get('marked_as_ng', False)
                
                if is_marked_ng:
                    pcb_status = "NOT INSPECTED"
                    pcb_color = "red"
                    pcb_bg = "#ffe6e6"
                else:
                    pcb_valid = pcb_result.get('order_valid', pcb_result.get('is_valid', False))
                    pcb_status = "PASS" if pcb_valid else "FAIL"
                    pcb_color = "green" if pcb_valid else "red"
                    pcb_bg = "#e6ffe6" if pcb_valid else "#ffe6e6"
                
                status_frame = tk.Frame(pcb_header, bg=pcb_bg, relief='ridge', bd=2)
                status_frame.pack(fill='x')
                
                tk.Label(status_frame, text=f"{pcb_name.upper()}: {pcb_status}", 
                        font=('Arial', 14, 'bold'), fg=pcb_color, bg=pcb_bg).pack(pady=8)
                
                # ✅ FIXED: PCB Information with proper data extraction
                pcb_info_frame = ttk.LabelFrame(frame, text="PCB Information", padding=10)
                pcb_info_frame.pack(fill='x', pady=(0, 15))
                
                # ✅ Extract PCB info from multiple sources with proper fallbacks
                pcb_serial = self._get_pcb_serial_number(pcb_info, pcb_result, pcb_name)
                pcb_project = self._get_pcb_project_name(pcb_info, pcb_result, pcb_name)
                pcb_customer = self._get_pcb_customer(pcb_info, pcb_result, customer)
                detection_method = pcb_result.get('detection_method', 'N/A')
                
                # PCB specific info with extracted data
                pcb_data = [
                    ("Serial Number:", pcb_serial),
                    ("Project:", pcb_project),
                    ("Customer:", pcb_customer),
                    ("Detection Method:", detection_method),
                    ("Objects Found:", str(pcb_result.get('total_objects', 0)))
                ]
                
                for i, (label, value) in enumerate(pcb_data):
                    ttk.Label(pcb_info_frame, text=label, font=('Arial', 9, 'bold')).grid(
                        row=i, column=0, sticky='w', padx=5, pady=2)
                    ttk.Label(pcb_info_frame, text=value, font=('Arial', 9)).grid(
                        row=i, column=1, sticky='w', padx=(10, 5), pady=2)
                
                # PCB Image
                image_frame = ttk.LabelFrame(frame, text="PCB Image", padding=10)
                image_frame.pack(fill='x', pady=(0, 15))
                
                if not is_marked_ng:
                    processed_image = pcb_result.get('processed_image')
                    if processed_image is not None:
                        try:
                            # Convert image for display
                            if len(processed_image.shape) == 3 and processed_image.shape[2] == 3:
                                rgb_image = cv2.cvtColor(processed_image, cv2.COLOR_BGR2RGB)
                            else:
                                rgb_image = processed_image
                            
                            # Resize to fixed size for consistent display
                            pil_image = Image.fromarray(rgb_image)
                            pil_image = pil_image.resize((200, 200), Image.Resampling.LANCZOS)
                            photo = ImageTk.PhotoImage(pil_image)
                            
                            image_label = tk.Label(image_frame, image=photo)
                            image_label.image = photo  # Keep reference
                            image_label.pack()
                            
                            tk.Label(image_frame, text="Size: 200x200", font=('Arial', 8)).pack(pady=(5, 0))
                            
                        except Exception as e:
                            tk.Label(image_frame, text=f"Image Error: {str(e)}", 
                                    fg="red", font=('Arial', 10)).pack(pady=20)
                    else:
                        tk.Label(image_frame, text="No image available", 
                                fg="gray", font=('Arial', 10)).pack(pady=20)
                else:
                    # Show NG placeholder
                    ng_label = tk.Label(image_frame, text="NOT INSPECTED", 
                                    font=('Arial', 14, 'bold'), fg="red")
                    ng_label.pack(pady=30)
                    
                    tk.Label(image_frame, text=pcb_result.get('ng_reason', 'PCB not selected'), 
                            font=('Arial', 9), fg="gray").pack()
                
                # Detection Results
                if not is_marked_ng:
                    results_frame = ttk.LabelFrame(frame, text="Detection Results", padding=10)
                    results_frame.pack(fill='both', expand=True)
                    
                    if is_wire_detection:
                        # Wire detection results
                        detected_counts = pcb_result.get('detected_counts', {})
                        wire_validation = pcb_result.get('wire_validation', {})
                        
                        # Wire colors
                        wire_colors = ['Red', 'Yellow', 'Grey', 'Purple']
                        for i, color in enumerate(wire_colors):
                            count = detected_counts.get(color, 0)
                            ttk.Label(results_frame, text=f"{color}:", font=('Arial', 9)).grid(
                                row=i, column=0, sticky='w', padx=5, pady=2)
                            
                            count_color = "green" if count > 0 else "red"
                            count_label = tk.Label(results_frame, text=str(count), 
                                                font=('Arial', 9), fg=count_color)
                            count_label.grid(row=i, column=1, sticky='w', padx=5, pady=2)
                        
                        # Wire sequence validation
                        ttk.Separator(results_frame, orient='horizontal').grid(
                            row=len(wire_colors), column=0, columnspan=2, sticky='ew', pady=(10, 5))
                        
                        sequence_row = len(wire_colors) + 1
                        ttk.Label(results_frame, text="Sequence:", font=('Arial', 9, 'bold')).grid(
                            row=sequence_row, column=0, sticky='w', padx=5, pady=2)
                        
                        sequence_correct = wire_validation.get('sequence_correct', False)
                        sequence_text = "OK" if sequence_correct else "NG"
                        sequence_color = "green" if sequence_correct else "red"
                        
                        tk.Label(results_frame, text=sequence_text, font=('Arial', 9, 'bold'), 
                                fg=sequence_color).grid(row=sequence_row, column=1, sticky='w', padx=5, pady=2)
                        
                    else:
                        # Component detection results
                        detected_counts = pcb_result.get('detected_counts', {})
                        
                        row = 0
                        for component, count in detected_counts.items():
                            ttk.Label(results_frame, text=f"{component}:", font=('Arial', 9)).grid(
                                row=row, column=0, sticky='w', padx=5, pady=2)
                            
                            count_color = "green" if count > 0 else "red"
                            count_label = tk.Label(results_frame, text=str(count), 
                                                font=('Arial', 9), fg=count_color)
                            count_label.grid(row=row, column=1, sticky='w', padx=5, pady=2)
                            row += 1
                else:
                    # Empty results for NG PCB
                    results_frame = ttk.LabelFrame(frame, text="Detection Results", padding=10)
                    results_frame.pack(fill='both', expand=True)
                    
                    tk.Label(results_frame, text="No results available", 
                            font=('Arial', 10), fg="gray").pack(pady=20)
            
            # ===== BOTTOM BUTTONS =====
            button_frame = ttk.Frame(main_frame)
            button_frame.pack(fill='x', pady=(20, 0))
            
            # Save Results button
            ttk.Button(button_frame, text="Save Results", 
                    command=lambda: self._save_inspection_results(detection_results)).pack(side='left', padx=5)
            
            # View Full Image button
            if image_path:
                ttk.Button(button_frame, text="View Full Image", 
                        command=lambda: self._view_full_inspection_image(image_path)).pack(side='left', padx=5)
            
            # Export Report button
            ttk.Button(button_frame, text="Export Report", 
                    command=lambda: self._export_inspection_report(detection_results)).pack(side='left', padx=5)
            
            # Close button
            ttk.Button(button_frame, text="Close", 
                    command=popup.destroy).pack(side='right', padx=5)
            
            # Store reference
            self.last_result_popup = popup
            
            # Focus on popup
            popup.focus_set()
            
        except Exception as e:
            self.logger.error(f"Error showing dual serial result popup: {e}")
            import traceback
            self.logger.error(f"Full traceback: {traceback.format_exc()}")
            messagebox.showerror("Error", f"Error displaying results: {e}")

    def _get_pcb_serial_number(self, pcb_info, pcb_result, pcb_name):
        """Extract PCB serial number from multiple sources"""
        try:
            # Priority 1: Direct barcode from PCB mapping
            serial = pcb_info.get('barcode')
            if serial and serial != 'Unknown':
                return serial
            
            # Priority 2: Serial barcode from PCB result
            serial = pcb_result.get('serial_barcode')
            if serial and serial != 'Unknown':
                return serial
            
            # Priority 3: Barcode from PCB result
            serial = pcb_result.get('barcode')
            if serial and serial != 'Unknown':
                return serial
            
            # Priority 4: Check if marked as NG
            if pcb_result.get('marked_as_ng', False):
                return "NG - Not Inspected"
            
            # Fallback
            return "N/A"
            
        except Exception as e:
            self.logger.error(f"Error extracting PCB serial for {pcb_name}: {e}")
            return "N/A"    

    def _get_pcb_project_name(self, pcb_info, pcb_result, pcb_name):
        """Extract PCB project name from multiple sources"""
        try:
            # Priority 1: Project from PCB mapping
            project = pcb_info.get('project')
            if project and project != 'Unknown':
                return project
            
            # Priority 2: Project from PCB result
            project = pcb_result.get('project')
            if project and project != 'Unknown':
                return project
            
            # Priority 3: Check if marked as NG
            if pcb_result.get('marked_as_ng', False):
                return "Not Inspected"
            
            # Fallback
            return "N/A"
            
        except Exception as e:
            self.logger.error(f"Error extracting PCB project for {pcb_name}: {e}")
            return "N/A"  

    def _get_pcb_customer(self, pcb_info, pcb_result, default_customer):
        """Extract PCB customer from multiple sources"""
        try:
            # Priority 1: Customer from PCB config
            pcb_config = pcb_info.get('config', {})
            customer = pcb_config.get('customer')
            if customer:
                return customer
            
            # Priority 2: Customer from PCB project config
            project_config = pcb_result.get('project_config', {})
            customer = project_config.get('customer')
            if customer:
                return customer
            
            # Priority 3: Default customer passed in
            if default_customer and default_customer != 'Dual_Serial':
                return default_customer
            
            # Priority 4: Infer from project name
            project = pcb_result.get('project', '')
            if 'LNK' in project.upper():
                return 'LNK'
            elif 'AXC' in project.upper():
                return 'AXC'
            elif 'LDL' in project.upper():
                return 'LDL'
            
            # Fallback
            return "N/A"
            
        except Exception as e:
            self.logger.error(f"Error extracting PCB customer: {e}")
            return "N/A"         

    def _get_customer_from_detection_results(self, detection_results):
        """Extract customer name from detection results with proper fallback logic"""
        try:
            # Method 1: Direct customer field (highest priority)
            customer = detection_results.get('customer')
            if customer and customer != 'Dual_Serial':
                return customer
            
            # Method 2: From project config (second priority) 
            project_config = detection_results.get('project_config', {})
            if project_config and project_config.get('customer'):
                return project_config['customer']
            
            # Method 3: From PCB mapping (third priority)
            pcb_mapping = detection_results.get('pcb_mapping', {})
            for pcb_name in ['pcb1', 'pcb2']:
                pcb_info = pcb_mapping.get(pcb_name, {})
                pcb_config = pcb_info.get('config', {})
                if pcb_config and pcb_config.get('customer'):
                    return pcb_config['customer']
            
            # Method 4: From individual PCB results (fourth priority)
            pcb_results = detection_results.get('pcb_results', {})
            for pcb_name in ['pcb1', 'pcb2']:
                pcb_result = pcb_results.get(pcb_name, {})
                pcb_project_config = pcb_result.get('project_config', {})
                if pcb_project_config and pcb_project_config.get('customer'):
                    return pcb_project_config['customer']
            
            # Method 5: Infer from detection method or project name
            detection_method = detection_results.get('detection_method', '')
            project = detection_results.get('project', '')
            
            if 'wire' in detection_method.lower() or 'lnk' in project.lower():
                return 'LNK'
            elif 'axc' in project.lower():
                return 'AXC'
            elif 'ldl' in project.lower():
                return 'LDL'
            
            # Fallback: Default to AXC
            self.logger.warning("Could not determine customer from detection results, defaulting to AXC")
            return 'AXC'
            
        except Exception as e:
            self.logger.error(f"Error extracting customer from detection results: {e}")
            return 'AXC'  # Safe fallback   

    def _save_inspection_results(self, detection_results):
        """Save inspection results to file"""
        try:
            timestamp = get_timestamp_str()
            filename = f"inspection_results_{timestamp}.json"
            
            # Create results directory if it doesn't exist
            results_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "results")
            ensure_dir(results_dir)
            
            filepath = os.path.join(results_dir, filename)
            
            # Save results as JSON
            import json
            with open(filepath, 'w') as f:
                # Convert numpy arrays to lists for JSON serialization
                serializable_results = self._make_serializable(detection_results.copy())
                json.dump(serializable_results, f, indent=2)
            
            messagebox.showinfo("Save Results", f"Results saved to:\n{filepath}")
            
        except Exception as e:
            self.logger.error(f"Error saving inspection results: {e}")
            messagebox.showerror("Error", f"Failed to save results: {e}")   

    def _view_full_inspection_image(self, image_path):
        """View the full inspection image"""
        try:
            if image_path and os.path.exists(image_path):
                open_file(image_path)
            else:
                messagebox.showwarning("Image Not Found", "Inspection image not available")
        except Exception as e:
            self.logger.error(f"Error viewing inspection image: {e}")
            messagebox.showerror("Error", f"Failed to open image: {e}")

    def _export_inspection_report(self, detection_results):
        """Export inspection report as text file"""
        try:
            timestamp = get_timestamp_str()
            filename = f"inspection_report_{timestamp}.txt"
            
            # Create results directory if it doesn't exist
            results_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "results")
            ensure_dir(results_dir)
            
            filepath = os.path.join(results_dir, filename)
            
            # Generate report content
            report_content = self._generate_inspection_report(detection_results)
            
            # Save report
            with open(filepath, 'w') as f:
                f.write(report_content)
            
            messagebox.showinfo("Export Report", f"Report exported to:\n{filepath}")
            
            # Ask if user wants to open the report
            if messagebox.askyesno("Open Report", "Would you like to open the report file?"):
                open_file(filepath)
            
        except Exception as e:
            self.logger.error(f"Error exporting inspection report: {e}")
            messagebox.showerror("Error", f"Failed to export report: {e}")

    def _generate_inspection_report(self, detection_results):
        """Generate text report content"""
        try:
            report_lines = []
            report_lines.append("=" * 60)
            report_lines.append("DUAL PCB INSPECTION REPORT")
            report_lines.append("=" * 60)
            report_lines.append("")
            
            # General Information
            report_lines.append("GENERAL INFORMATION:")
            report_lines.append("-" * 30)
            report_lines.append(f"Time: {format_iso_datetime(detection_results.get('timestamp', ''))}")
            report_lines.append(f"Project: {detection_results.get('project', 'Unknown')}")
            report_lines.append(f"Customer: {detection_results.get('customer', 'Unknown')}")
            report_lines.append(f"Detection Method: {detection_results.get('detection_method', 'Unknown')}")
            report_lines.append(f"Overall Status: {'PASS' if detection_results.get('is_valid', False) else 'FAIL'}")
            report_lines.append("")
            
            # PCB Results
            pcb_results = detection_results.get('pcb_results', {})
            pcb_mapping = detection_results.get('pcb_mapping', {})
            
            for pcb_name in ['pcb1', 'pcb2']:
                pcb_result = pcb_results.get(pcb_name, {})
                pcb_info = pcb_mapping.get(pcb_name, {})
                
                report_lines.append(f"{pcb_name.upper()} RESULTS:")
                report_lines.append("-" * 30)
                
                # PCB Info
                report_lines.append(f"Serial Number: {pcb_info.get('barcode', 'N/A')}")
                report_lines.append(f"Project: {pcb_info.get('project', 'N/A')}")
                
                # Check if marked as NG
                if pcb_result.get('marked_as_ng', False):
                    report_lines.append("Status: NOT INSPECTED")
                    report_lines.append(f"Reason: {pcb_result.get('ng_reason', 'PCB not selected')}")
                else:
                    pcb_valid = pcb_result.get('order_valid', pcb_result.get('is_valid', False))
                    report_lines.append(f"Status: {'PASS' if pcb_valid else 'FAIL'}")
                    report_lines.append(f"Objects Found: {pcb_result.get('total_objects', 0)}")
                    
                    # Detection counts
                    detected_counts = pcb_result.get('detected_counts', {})
                    if detected_counts:
                        report_lines.append("Detection Counts:")
                        for item, count in detected_counts.items():
                            report_lines.append(f"  {item}: {count}")
                    
                    # Wire validation if applicable
                    wire_validation = pcb_result.get('wire_validation', {})
                    if wire_validation:
                        sequence_correct = wire_validation.get('sequence_correct', False)
                        report_lines.append(f"Wire Sequence: {'OK' if sequence_correct else 'NG'}")
                
                report_lines.append("")
            
            # Summary
            report_lines.append("INSPECTION SUMMARY:")
            report_lines.append("-" * 30)
            report_lines.append(f"Total PCBs Processed: {detection_results.get('pcb_areas_processed', 0)}")
            report_lines.append(f"Total Objects Detected: {detection_results.get('total_objects_detected', 0)}")
            
            if 'wire_validation_summary' in detection_results:
                wire_summary = detection_results['wire_validation_summary']
                report_lines.append(f"PCB1 Wire Valid: {wire_summary.get('pcb1_valid', False)}")
                report_lines.append(f"PCB2 Wire Valid: {wire_summary.get('pcb2_valid', False)}")
                report_lines.append(f"Both PCBs Valid: {wire_summary.get('both_valid', False)}")
            
            report_lines.append("")
            report_lines.append("=" * 60)
            report_lines.append("End of Report")
            report_lines.append("=" * 60)
            
            return "\n".join(report_lines)
            
        except Exception as e:
            self.logger.error(f"Error generating inspection report: {e}")
            return f"Error generating report: {e}"

    def _make_serializable(self, obj):
        """Convert numpy arrays and other non-serializable objects to serializable format"""
        import numpy as np
        
        if isinstance(obj, dict):
            return {key: self._make_serializable(value) for key, value in obj.items()}
        elif isinstance(obj, list):
            return [self._make_serializable(item) for item in obj]
        elif isinstance(obj, np.ndarray):
            return obj.tolist()
        elif hasattr(obj, 'tolist'):  # Handle other numpy types
            return obj.tolist()
        else:
            return obj


    def _create_wire_detection_results(self, parent_frame, pcb_result, pcb_name):
        """Create wire detection results display - Fixed padding issue"""
        # ✅ FIX: Use ttk.LabelFrame with padding
        wire_frame = ttk.LabelFrame(parent_frame, text=f"{pcb_name.upper()} Wire Detection", padding=10)
        wire_frame.pack(fill='both', expand=True)
        
        # Wire validation info
        wire_validation = pcb_result.get('wire_validation', {})
        sequence_correct = wire_validation.get('sequence_correct', False)
        has_all_colors = wire_validation.get('has_all_colors', False)
        
        # Status
        status_text = "PASS" if (sequence_correct and has_all_colors) else "FAIL"
        status_color = "green" if (sequence_correct and has_all_colors) else "red"
        tk.Label(wire_frame, text=f"Wire Status: {status_text}", 
                font=('Arial', 14, 'bold'), fg=status_color).pack(pady=5)
        
        # Wire counts - ✅ FIX: Use ttk.LabelFrame with padding
        counts_frame = ttk.LabelFrame(wire_frame, text="Wire Colors Detected", padding=10)
        counts_frame.pack(fill='x', pady=10)
        
        # Create table for wire colors
        headers = ['Wire Color', 'Count']
        tree = ttk.Treeview(counts_frame, columns=headers, show='headings', height=4)
        
        for header in headers:
            tree.heading(header, text=header)
            tree.column(header, width=120, anchor='center')
        
        # Add wire color data
        detected_counts = pcb_result.get('detected_counts', {})
        wire_colors = ['Red', 'Yellow', 'Grey', 'Purple']
        for color in wire_colors:
            count = detected_counts.get(color, 0)
            tree.insert('', 'end', values=(color, count))
        
        tree.pack(fill='x')
        
        # Validation details - ✅ FIX: Use ttk.LabelFrame with padding
        validation_frame = ttk.LabelFrame(wire_frame, text="Validation Details", padding=10)
        validation_frame.pack(fill='x', pady=10)
        
        tk.Label(validation_frame, text=f"All Colors Detected: {'✓' if has_all_colors else '✗'}", 
                fg='green' if has_all_colors else 'red').pack(anchor='w')
        tk.Label(validation_frame, text=f"Sequence Correct: {'✓' if sequence_correct else '✗'}", 
                fg='green' if sequence_correct else 'red').pack(anchor='w')
        tk.Label(validation_frame, text="Required Sequence: Red < Yellow < Grey < Purple", 
                font=('Arial', 9, 'italic')).pack(anchor='w', pady=5)


    def _create_component_detection_results(self, parent_frame, pcb_result, pcb_name):
        """Create component detection results display - Fixed padding issue"""
        # ✅ FIX: Use ttk.LabelFrame with padding
        comp_frame = ttk.LabelFrame(parent_frame, text=f"{pcb_name.upper()} Component Detection", padding=10)
        comp_frame.pack(fill='both', expand=True)
        
        # Status
        is_valid = pcb_result.get('is_valid', False)
        status_text = "PASS" if is_valid else "FAIL"
        status_color = "green" if is_valid else "red"
        tk.Label(comp_frame, text=f"Component Status: {status_text}", 
                font=('Arial', 14, 'bold'), fg=status_color).pack(pady=5)
        
        # Component counts - ✅ FIX: Use ttk.LabelFrame with padding
        counts_frame = ttk.LabelFrame(comp_frame, text="Component Counts", padding=10)
        counts_frame.pack(fill='x', pady=10)
        
        # Create table for components
        headers = ['Component', 'Count']
        tree = ttk.Treeview(counts_frame, columns=headers, show='headings', height=6)
        
        for header in headers:
            tree.heading(header, text=header)
            tree.column(header, width=150, anchor='center')
        
        # Add component data
        detected_counts = pcb_result.get('detected_counts', {})
        for component, count in detected_counts.items():
            tree.insert('', 'end', values=(component, count))
        
        tree.pack(fill='x')
        
        # Missing components if any
        missing_components = pcb_result.get('missing_components', [])
        if missing_components:
            # ✅ FIX: Use ttk.LabelFrame with padding
            missing_frame = ttk.LabelFrame(comp_frame, text="Missing Components", padding=10)
            missing_frame.pack(fill='x', pady=10)
            
            for component in missing_components:
                tk.Label(missing_frame, text=f"• {component}", fg='red').pack(anchor='w')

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
        """Run inspection with barcode-first approach - Updated for single PCB dual mode"""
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
            
            # ✅ FIX: Get current project inspection mode from config manager
            if self.current_project_name:
                # Use current project if available
                inspection_mode = self.detector.config_manager.get_project_inspection_mode(self.current_project_name)
            else:
                # Use default project or auto-detect from current settings
                inspection_mode = self._get_default_inspection_mode()
            
            mode = inspection_mode['mode']
            
            self.logger.info(f"Starting inspection in mode: {mode}")
            self.logger.info(f"Mode description: {inspection_mode['description']}")
            
            # ✅ UPDATED ROUTING: Handle new single PCB dual modes
            if mode == 'dual_pcb_dual_serial':
                # 2 barcodes, 2 PCBs
                self.logger.info("Routing to dual serial inspection (2 barcodes, 2 PCBs)")
                self.run_dual_serial_inspection()
            elif mode == 'dual_pcb_single_serial':
                # 1 barcode, 2 PCBs
                self.logger.info("Routing to dual PCB single serial inspection (1 barcode, 2 PCBs)")
                self.run_dual_pcb_single_serial_inspection()
            elif mode in ['pcb1_only_dual', 'pcb2_only_dual']:
                # ✅ NEW: Single PCB with dual structure
                self.logger.info(f"Routing to single PCB dual mode ({mode})")
                self.run_single_pcb_dual_mode_inspection(mode)
            else:
                # Standard single PCB mode (legacy)
                self.logger.info("Routing to standard inspection (legacy)")
                self.run_standard_inspection()
                
        except Exception as e:
            self.logger.error(f"Error starting inspection: {e}")
            messagebox.showerror("Inspection Error", f"Error starting inspection: {e}")
            return None
        
    def _get_default_inspection_mode(self):
        """Get default inspection mode when no project is selected"""
        try:
            # Check current UI settings to determine mode
            dual_pcb = self.use_dual_pcb_mode.get()
            dual_serial = self.use_dual_serial_mode.get()
            
            if dual_serial:
                mode = "dual_pcb_dual_serial"
                description = "Dual Serial Mode: Scan 2 barcodes, inspect both PCBs"
                scan_count = 2
            elif dual_pcb:
                mode = "dual_pcb_single_serial"
                description = "Dual PCB Mode: Inspect both PCB areas with same barcode"
                scan_count = 1
            else:
                mode = "single_pcb"
                description = "Standard single PCB mode"
                scan_count = 1
            
            return {
                'mode': mode,
                'description': description,
                'scan_count': scan_count,
                'dual_pcb': dual_pcb,
                'dual_serial': dual_serial,
                'pcb1_enabled': True,
                'pcb2_enabled': True,
                'customer': 'AXC',
                'project_name': 'Default'
            }
            
        except Exception as e:
            self.logger.error(f"Error getting default inspection mode: {e}")
            return {
                'mode': 'single_pcb',
                'description': 'Standard single PCB mode (fallback)',
                'scan_count': 1,
                'dual_pcb': False,
                'dual_serial': False,
                'pcb1_enabled': True,
                'pcb2_enabled': True,
                'customer': 'AXC',
                'project_name': 'Default'
            }
        
    def run_single_pcb_dual_mode_inspection(self, mode):
        """Run inspection for single PCB in dual mode structure - NEW METHOD"""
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
            
            # Determine which PCB is active
            active_pcb = 'pcb1' if mode == 'pcb1_only_dual' else 'pcb2'
            inactive_pcb = 'pcb2' if mode == 'pcb1_only_dual' else 'pcb1'
            
            self.logger.info(f"Starting single PCB dual mode inspection: {active_pcb} active, {inactive_pcb} marked as NG")
            
            # Reset cancel flag
            self.barcode_scan_cancelled = False
            
            # Create and show specialized barcode scanning popup for single PCB dual mode
            self.barcode_popup = self.create_single_pcb_dual_scanning_popup(active_pcb, inactive_pcb)
            
            # Create a background task to run barcode scanning and update UI after
            def run_single_pcb_dual_scan_task():
                try:
                    # Check if manual scanner is enabled
                    if self.use_manual_scanner.get():
                        # === MANUAL SCANNER MODE ===
                        try:
                            # Update popup to show manual scanner mode
                            if self.barcode_popup and hasattr(self, 'time_remaining_var'):
                                self.after(10, lambda: self.time_remaining_var.set(f"Ready for {active_pcb.upper()} scanner input..."))
                            
                            # Configure manual scanner
                            self.detector.manual_scanner.set_serial_config(
                                port=self.selected_serial_port.get(),
                                baudrate=9600,
                                timeout=0.1
                            )
                            
                            # Wait for barcode scan
                            barcode_data, project, project_config, scan_success = self.detector.manual_scanner.wait_for_barcode_input(30)
                            
                            # Check if scan was cancelled
                            if self.barcode_scan_cancelled:
                                return
                            
                            if scan_success and barcode_data:
                                # Show barcode immediately
                                self.after(1, lambda bd=barcode_data: self.update_barcode_display(bd, f"{active_pcb.upper()} barcode received!"))
                                
                                # Use default project if not found
                                if not project:
                                    project = "Default_Project"
                                    project_config = {
                                        "customer": "AXC",
                                        "description": "Default Project"
                                    }
                                
                                # Auto-configure processing mode based on project
                                self.auto_configure_processing_mode(project, project_config)
                                
                                # Process single PCB in dual mode structure
                                self.after(1, lambda: self.time_remaining_var.set(f"Processing {active_pcb.upper()}, marking {inactive_pcb.upper()} as NG..."))
                                
                                processed_frame, detection_results = self.process_single_pcb_dual_mode(
                                    self.latest_frame_full,
                                    barcode_data,
                                    project,
                                    project_config,
                                    active_pcb,
                                    inactive_pcb
                                )
                                
                                success = detection_results is not None
                                    
                            else:
                                success = False
                                detection_results = {
                                    'timestamp': datetime.datetime.now().isoformat(),
                                    'barcode': None,
                                    'barcode_scan_failed': True,
                                    'error_message': 'Barcode scan failed or timed out'
                                }
                                processed_frame = None
                                
                        except Exception as manual_error:
                            self.logger.error(f"Manual scanner error: {manual_error}")
                            success = False
                            detection_results = {
                                'timestamp': datetime.datetime.now().isoformat(),
                                'barcode': None,
                                'barcode_scan_failed': True,
                                'error_message': f'Manual scanner error: {str(manual_error)}'
                            }
                            processed_frame = None
                            
                    else:
                        # === CAMERA BARCODE MODE ===
                        def progress_callback(progress):
                            if not self.barcode_scan_cancelled:
                                self.after(10, lambda p=progress: self.update_barcode_progress(p))
                        
                        # Use the camera barcode method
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
                        # Show dual PCB results (with one PCB marked as NG)
                        self.after(10, lambda f=processed_frame, r=detection_results: self.complete_single_pcb_dual_scan_success(f, r))
                    else:
                        # Barcode scan failed
                        self.after(10, lambda r=detection_results: self.complete_barcode_scan_failure(r))
                    
                except Exception as e:
                    # Close barcode popup and show error
                    self.logger.error(f"Error in single PCB dual scan task: {e}")
                    if not self.barcode_scan_cancelled:
                        error_msg = str(e)
                        self.after(10, lambda msg=error_msg: self.complete_barcode_scan_error(msg))
            
            # Run barcode scanning in a separate thread
            threading.Thread(target=run_single_pcb_dual_scan_task, daemon=True).start()
                
        except Exception as e:
            messagebox.showerror("Inspection Error", f"Error starting single PCB dual mode inspection: {e}")
            return None

    def create_single_pcb_dual_scanning_popup(self, active_pcb, inactive_pcb):
        """Create popup for single PCB dual mode scanning - NEW METHOD"""
        # Create popup window
        popup = tk.Toplevel(self)
        popup.title("Single PCB Dual Mode Scanning")
        popup.geometry("550x350")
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
        header_frame = tk.Frame(popup, bg="#fff3cd", relief='raised', bd=2)
        header_frame.pack(fill='x', pady=(0, 10))
        
        tk.Label(header_frame, text=f"{active_pcb.upper()} Only Dual Mode", 
                font=('Arial', 16, 'bold'), bg="#fff3cd", fg="#856404").pack(pady=15)
        
        # Content frame
        content_frame = ttk.Frame(popup, padding=20)
        content_frame.pack(fill='both', expand=True)
        
        # Instructions
        instruction_text = (f"This mode will scan 1 barcode for {active_pcb.upper()} and automatically mark {inactive_pcb.upper()} as NG.\n"
                        f"The result will show in dual PCB format with {inactive_pcb.upper()} marked as not inspected.")
        ttk.Label(content_frame, text=instruction_text, wraplength=500, justify='center', 
                font=('', 11)).pack(pady=(0, 20))
        
        # Active PCB Frame
        active_frame = ttk.LabelFrame(content_frame, text=f"{active_pcb.upper()} - Active", padding=10)
        active_frame.pack(fill='x', pady=(0, 10))
        
        # Active PCB Status
        self.active_pcb_status_var = tk.StringVar(value="Ready to scan...")
        active_status_label = ttk.Label(active_frame, textvariable=self.active_pcb_status_var, 
                                    font=('', 10, 'italic'), foreground="blue")
        active_status_label.pack(anchor="w")
        
        # Active PCB Barcode display
        self.active_pcb_barcode_var = tk.StringVar(value="")
        active_entry = ttk.Entry(active_frame, textvariable=self.active_pcb_barcode_var, 
                            state="readonly", font=('Courier', 12), width=50)
        active_entry.pack(fill="x", pady=(5, 0))
        
        # Inactive PCB Frame
        inactive_frame = ttk.LabelFrame(content_frame, text=f"{inactive_pcb.upper()} - Marked as NG", padding=10)
        inactive_frame.pack(fill='x', pady=(10, 0))
        
        # Inactive PCB Status
        inactive_status_label = ttk.Label(inactive_frame, text="Will be marked as NG (not inspected)", 
                                        font=('', 10, 'italic'), foreground="red")
        inactive_status_label.pack(anchor="w")
        
        # Progress bar
        self.single_dual_progress = ttk.Progressbar(content_frame, mode="determinate", length=500)
        self.single_dual_progress.pack(fill="x", pady=(20, 10))
        
        # Time remaining label
        self.time_remaining_var = tk.StringVar(value="Ready for scanner input...")
        ttk.Label(content_frame, textvariable=self.time_remaining_var, font=('', 11)).pack(pady=5)
        
        # Button frame
        button_frame = ttk.Frame(content_frame)
        button_frame.pack(fill='x', pady=(20, 0))
        
        # Cancel button
        cancel_btn = ttk.Button(button_frame, text="Cancel Scanning", 
                            command=self.cancel_barcode_scan)
        cancel_btn.pack(side='right', padx=5)
        
        # Prevent closing with the X button
        popup.protocol("WM_DELETE_WINDOW", self.cancel_barcode_scan)
        
        return popup
    

    def process_single_pcb_dual_mode(self, full_image, barcode_data, project, project_config, active_pcb, inactive_pcb):
        """Process single PCB in dual mode structure with proper customer detection"""
        try:
            # Get customer from project config
            customer = project_config.get('customer', 'AXC')
            project_type = project_config.get('type', 'component_detection')
            
            self.logger.info(f"Processing single PCB dual mode: customer={customer}, type={project_type}, active_pcb={active_pcb}")
            
            # Get PCB coordinates from config manager
            current_project = self.current_project_name or project
            pcb_coordinates = self.detector.config_manager.get_pcb_coordinates(current_project)
            
            # Update PCB cropper with coordinates from config
            if pcb_coordinates:
                for pcb, coords in pcb_coordinates.items():
                    self.pcb_cropper.set_pcb_crop_coordinates(pcb, coords)
            
            # ✅ CUSTOMER-SPECIFIC PROCESSING: Use wire detection for LNK
            if customer == 'LNK' and 'wire' in project_type.lower():
                # Use wire detection processing for LNK
                self.logger.info(f"Using wire detection for LNK customer in {active_pcb}")
                
                # Get coordinates for active PCB
                coords = self.pcb_cropper.get_pcb_crop_coordinates(active_pcb)
                if not coords:
                    raise ValueError(f"No coordinates found for {active_pcb}")
                
                # Use detector's wire detection method for single PCB area
                active_pcb_result = self.detector.process_single_pcb_area_with_prediction(
                    full_image, coords, active_pcb, barcode_data, project, project_config
                )
                
                if not active_pcb_result:
                    raise ValueError(f"Wire detection failed for {active_pcb}")
                    
            else:
                # Use standard component detection for AXC/LDL
                self.logger.info(f"Using standard detection for {customer} customer in {active_pcb}")
                
                # Process only the active PCB with standard detection
                active_original_crop, active_resized_crop = self.pcb_cropper.crop_and_resize_pcb_by_name(
                    full_image, active_pcb, target_size=(240, 240)
                )
                
                if active_original_crop is None or active_resized_crop is None:
                    raise ValueError(f"Failed to crop {active_pcb} from image")
                
                # Process with detector using context
                active_processed_crop, active_detection_results = self.detector.process_frame_with_context(
                    active_resized_crop, customer, project_config
                )
                
                # Create result structure compatible with wire detection
                active_pcb_result = {
                    'pcb_name': active_pcb,
                    'barcode': barcode_data,
                    'project': project,
                    'project_config': project_config,
                    'detected_objects': active_detection_results.get('detected_objects', []),
                    'detected_counts': active_detection_results.get('detected_counts', {}),
                    'processed_image': active_processed_crop,
                    'original_crop': active_original_crop,
                    'resized_crop': active_resized_crop,
                    'total_objects': active_detection_results.get('total_objects', 0),
                    'timestamp': datetime.datetime.now().isoformat(),
                    'pcb_coordinates': self.pcb_cropper.get_pcb_crop_coordinates(active_pcb),
                    'detection_method': f'{active_pcb}_only_dual',
                    'order_valid': active_detection_results.get('is_valid', True),
                    'is_valid': active_detection_results.get('is_valid', True)
                }
            
            # Create inactive PCB result (marked as NG)
            inactive_pcb_result = {
                'pcb_name': inactive_pcb,
                'barcode': 'NG - Not Inspected',
                'project': 'Not Inspected',
                'project_config': {},
                'detected_objects': [],
                'detected_counts': {},
                'processed_image': None,
                'original_crop': None,
                'resized_crop': None,
                'total_objects': 0,
                'timestamp': datetime.datetime.now().isoformat(),
                'pcb_coordinates': self.pcb_cropper.get_pcb_crop_coordinates(inactive_pcb),
                'detection_method': f'{inactive_pcb}_marked_ng',
                'order_valid': False,
                'is_valid': False,
                'marked_as_ng': True,
                'ng_reason': 'PCB not selected for inspection'
            }
            
            # Create dual PCB results structure
            pcb_results = {
                active_pcb: active_pcb_result,
                inactive_pcb: inactive_pcb_result
            }
            
            # Create mapping structure
            pcb_mapping = {
                active_pcb: {
                    'barcode': barcode_data,
                    'project': project,
                    'config': project_config
                },
                inactive_pcb: {
                    'barcode': 'NG - Not Inspected',
                    'project': 'Not Inspected',
                    'config': {}
                }
            }
            
            # ✅ DETECTION METHOD SPECIFIC RESULTS
            if customer == 'LNK' and 'wire' in project_type.lower():
                # Wire detection specific results
                wire_validation = active_pcb_result.get('wire_validation', {})
                detected_colors = active_pcb_result.get('detected_colors', [])
                
                detection_results = {
                    'timestamp': datetime.datetime.now().isoformat(),
                    'barcode': barcode_data,
                    'project': project,
                    'customer': customer,
                    'project_config': project_config,
                    'detection_method': f'single_pcb_dual_mode_wire_{active_pcb}',
                    'barcode_source': 'manual_scanner',
                    
                    # Wire detection results
                    'detected_counts': active_pcb_result.get('detected_counts', {}),
                    'detected_objects': active_pcb_result.get('detected_objects', []),
                    'detected_colors': detected_colors,
                    'is_valid': active_pcb_result.get('order_valid', True),
                    'total_objects_detected': active_pcb_result.get('total_objects', 0),
                    
                    # Wire validation summary
                    'wire_validation_summary': {
                        f'{active_pcb}_valid': wire_validation.get('sequence_correct', True),
                        f'{inactive_pcb}_valid': False,
                        'both_valid': False,  # Only one PCB processed
                        'total_wires': len(detected_colors),
                        'color_distribution': active_pcb_result.get('detected_counts', {})
                    },
                    
                    # Validation details for wire detection
                    'validation_details': {
                        f'wire_sequence_{active_pcb}': {
                            'required': 'Red < Yellow < Grey < Purple',
                            'detected': wire_validation.get('sequence_correct', True),
                            'valid': wire_validation.get('sequence_correct', True)
                        },
                        f'wire_sequence_{inactive_pcb}': {
                            'required': 'Red < Yellow < Grey < Purple',
                            'detected': False,
                            'valid': False
                        }
                    }
                }
            else:
                # Standard component detection results
                detection_results = {
                    'timestamp': datetime.datetime.now().isoformat(),
                    'barcode': barcode_data,
                    'project': project,
                    'customer': customer,
                    'project_config': project_config,
                    'detection_method': f'single_pcb_dual_mode_standard_{active_pcb}',
                    'barcode_source': 'manual_scanner',
                    
                    # Standard detection results
                    'detected_counts': active_pcb_result.get('detected_counts', {}),
                    'detected_objects': active_pcb_result.get('detected_objects', []),
                    'is_valid': active_pcb_result.get('is_valid', True),
                    'total_objects_detected': active_pcb_result.get('total_objects', 0),
                    'missing_components': active_pcb_result.get('missing_components', [])
                }
            
            # Add common dual PCB structure fields
            detection_results.update({
                # Dual PCB structure
                'pcb_mapping': pcb_mapping,
                'pcb_results': pcb_results,
                'pcb1_objects': len(pcb_results.get('pcb1', {}).get('detected_objects', [])),
                'pcb2_objects': len(pcb_results.get('pcb2', {}).get('detected_objects', [])),
                'pcb_areas_processed': 1,  # Only one PCB actually processed
                
                # Special flags for single PCB dual mode
                'single_pcb_dual_mode': True,
                'active_pcb': active_pcb,
                'inactive_pcb': inactive_pcb,
                'inactive_pcb_marked_ng': True,
                
                # Compatibility fields
                'color_valid': True,
                'color_name': None,
                'project_color': None,
                'hsv_values': {},
            })
            
            # Create processed frame with overlaid results
            processed_frame = full_image.copy()
            
            # Overlay the active PCB processed crop
            coords = self.pcb_cropper.get_pcb_crop_coordinates(active_pcb)
            if coords:
                x, y, w, h = coords
                
                # Get processed image from result
                if customer == 'LNK' and 'wire' in project_type.lower():
                    processed_crop = active_pcb_result.get('processed_image')
                else:
                    processed_crop = active_pcb_result.get('processed_image')
                
                if processed_crop is not None:
                    processed_crop_resized = cv2.resize(processed_crop, (w, h))
                    processed_frame[y:y+h, x:x+w] = processed_crop_resized
                
                # Draw active PCB border with status
                if detection_results['is_valid']:
                    cv2.rectangle(processed_frame, (x, y), (x + w, y + h), (0, 255, 0), 3)
                    cv2.putText(processed_frame, f"{active_pcb.upper()}: OK", 
                            (x, y - 10), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 255, 0), 2)
                else:
                    cv2.rectangle(processed_frame, (x, y), (x + w, y + h), (0, 165, 255), 3)
                    cv2.putText(processed_frame, f"{active_pcb.upper()}: NG", 
                            (x, y - 10), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 165, 255), 2)
            
            # Draw inactive PCB border (red) and mark as NG
            inactive_coords = self.pcb_cropper.get_pcb_crop_coordinates(inactive_pcb)
            if inactive_coords:
                x, y, w, h = inactive_coords
                cv2.rectangle(processed_frame, (x, y), (x + w, y + h), (0, 0, 255), 3)
                cv2.putText(processed_frame, f"{inactive_pcb.upper()}: NG", 
                        (x, y - 10), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 0, 255), 2)
                cv2.putText(processed_frame, "NOT INSPECTED", 
                        (x + 10, y + h//2), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 0, 255), 2)
            
            self.logger.info(f"Successfully processed single PCB dual mode: {active_pcb} active ({customer} {project_type}), {inactive_pcb} marked as NG")
            return processed_frame, detection_results
            
        except Exception as e:
            self.logger.error(f"Error in single PCB dual mode processing: {e}")
            import traceback
            self.logger.error(f"Full traceback: {traceback.format_exc()}")
            return full_image, None
        
    def complete_single_pcb_dual_scan_success(self, processed_frame, detection_results):
        """Complete successful single PCB dual mode scan - NEW METHOD"""
        try:
            # Close barcode popup
            if self.barcode_popup:
                self.barcode_popup.destroy()
                self.barcode_popup = None
            
            # Convert frame for display
            frame_rgb = cv2.cvtColor(processed_frame, cv2.COLOR_BGR2RGB)
            
            # Put in queue for display
            self.queue.put((frame_rgb, detection_results))
            
            # Save detection results
            image_path = self.detector.save_inspection_image(processed_frame, detection_results, self.latest_frame_full)
            self.last_image_path = image_path
            
            # Log to database if logger is enabled
            if self.detector.db_logger:
                # Log only the active PCB to database
                active_pcb = detection_results['active_pcb']
                active_pcb_result = detection_results['pcb_results'][active_pcb]
                
                # Create component counts in expected format
                component_counts = {}
                for component, count in active_pcb_result.get('detected_counts', {}).items():
                    component_counts[component] = {
                        'expected': 1,  # Default expected count
                        'actual': count
                    }
                
                # Log individual inspection for active PCB only
                self.detector.db_logger.log_inspection(
                    barcode=detection_results['barcode'],
                    project=detection_results['project'],
                    valid=detection_results['is_valid'],
                    color_name=None,
                    color_valid=True,
                    component_counts=component_counts,
                    hsv_values={},
                    image_path=image_path,
                    notes=f"Single PCB dual mode - {active_pcb.upper()} only"
                )
            
            # Show dual PCB results popup (with one PCB marked as NG)
            self.show_dual_serial_result_popup(detection_results, image_path)
            
            self.latest_detection_results = detection_results
            
        except Exception as e:
            self.logger.error(f"Error completing single PCB dual scan: {e}")
            messagebox.showerror("Error", f"Error completing single PCB dual inspection: {e}")
        
    def run_dual_pcb_single_serial_inspection(self):
        """Run inspection with single barcode for both PCBs"""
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
            
            self.logger.info("Starting dual PCB single serial inspection")
            
            # Reset cancel flag
            self.barcode_scan_cancelled = False
            
            # Create and show barcode scanning popup
            self.barcode_popup = self.create_barcode_scanning_popup()
            
            # Create a background task to run barcode scanning and update UI after
            def run_dual_pcb_single_scan_task():
                try:
                    # Check if manual scanner is enabled
                    if self.use_manual_scanner.get():
                        # === MANUAL SCANNER MODE ===
                        try:
                            # Update popup to show manual scanner mode
                            if self.barcode_popup and hasattr(self, 'time_remaining_var'):
                                self.after(10, lambda: self.time_remaining_var.set("Ready for scanner input... (Dual PCB Mode)"))
                            
                            # Configure manual scanner
                            self.detector.manual_scanner.set_serial_config(
                                port=self.selected_serial_port.get(),
                                baudrate=9600,
                                timeout=0.1
                            )
                            
                            # Wait for barcode scan
                            barcode_data, project, project_config, scan_success = self.detector.manual_scanner.wait_for_barcode_input(30)
                            
                            # Check if scan was cancelled
                            if self.barcode_scan_cancelled:
                                return
                            
                            if scan_success and barcode_data:
                                # Show barcode immediately
                                self.after(1, lambda bd=barcode_data: self.update_barcode_display(bd, "Barcode received!"))
                                
                                # Use default project if not found
                                if not project:
                                    project = "Default_Project"
                                    project_config = {
                                        "customer": "AXC",
                                        "description": "Default Project"
                                    }
                                
                                # Auto-configure processing mode based on project
                                self.auto_configure_processing_mode(project, project_config)
                                
                                # Process dual PCB with single barcode
                                self.after(1, lambda: self.time_remaining_var.set("Processing both PCB areas..."))
                                
                                processed_frame, detection_results = self.process_dual_pcb_with_single_barcode(
                                    self.latest_frame_full,
                                    barcode_data,
                                    project,
                                    project_config
                                )
                                
                                success = detection_results is not None
                                    
                            else:
                                success = False
                                detection_results = {
                                    'timestamp': datetime.datetime.now().isoformat(),
                                    'barcode': None,
                                    'barcode_scan_failed': True,
                                    'error_message': 'Barcode scan failed or timed out'
                                }
                                processed_frame = None
                                
                        except Exception as manual_error:
                            self.logger.error(f"Manual scanner error: {manual_error}")
                            success = False
                            detection_results = {
                                'timestamp': datetime.datetime.now().isoformat(),
                                'barcode': None,
                                'barcode_scan_failed': True,
                                'error_message': f'Manual scanner error: {str(manual_error)}'
                            }
                            processed_frame = None
                            
                    else:
                        # === CAMERA BARCODE MODE ===
                        def progress_callback(progress):
                            if not self.barcode_scan_cancelled:
                                self.after(10, lambda p=progress: self.update_barcode_progress(p))
                        
                        # Use the camera barcode method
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
                    self.logger.error(f"Error in dual PCB single scan task: {e}")
                    if not self.barcode_scan_cancelled:
                        error_msg = str(e)
                        self.after(10, lambda msg=error_msg: self.complete_barcode_scan_error(msg))
            
            # Run barcode scanning in a separate thread
            threading.Thread(target=run_dual_pcb_single_scan_task, daemon=True).start()
                
        except Exception as e:
            messagebox.showerror("Inspection Error", f"Error starting dual PCB single serial inspection: {e}")
        return None
        
    


    def run_single_pcb_inspection(self, pcb_mode):
        """Run inspection for single PCB (PCB1 or PCB2 only)"""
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
            
            self.logger.info(f"Starting single PCB inspection in mode: {pcb_mode}")
            
            # Reset cancel flag
            self.barcode_scan_cancelled = False
            
            # Create and show barcode scanning popup
            self.barcode_popup = self.create_barcode_scanning_popup()
            
            # Create a background task to run barcode scanning and update UI after
            def run_single_pcb_scan_task():
                try:
                    # Check if manual scanner is enabled
                    if self.use_manual_scanner.get():
                        # === MANUAL SCANNER MODE ===
                        try:
                            # Update popup to show manual scanner mode
                            if self.barcode_popup and hasattr(self, 'time_remaining_var'):
                                self.after(10, lambda: self.time_remaining_var.set(f"Ready for scanner input... ({pcb_mode.upper()})"))
                            
                            # Configure manual scanner
                            self.detector.manual_scanner.set_serial_config(
                                port=self.selected_serial_port.get(),
                                baudrate=9600,
                                timeout=0.1
                            )
                            
                            # Update progress to show we're ready
                            self.after(10, lambda: self.update_barcode_progress(5))
                            
                            # Wait for barcode scan
                            barcode_data, project, project_config, scan_success = self.detector.manual_scanner.wait_for_barcode_input(30)
                            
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
                                    project = "Default_Project"
                                    project_config = {
                                        "customer": "AXC",
                                        "description": "Default Project"
                                    }
                                    self.logger.warning(f"Using default project for barcode: {barcode_data}")
                                
                                # Auto-configure processing mode based on project
                                self.auto_configure_processing_mode(project, project_config)
                                
                                # Process single PCB
                                self.after(1, lambda: self.time_remaining_var.set(f"Processing {pcb_mode.upper()} area..."))
                                
                                processed_frame, detection_results = self.process_single_pcb_with_serial(
                                    self.latest_frame_full,
                                    barcode_data,
                                    project,
                                    project_config,
                                    'pcb1' if pcb_mode == 'pcb1_only' else 'pcb2'
                                )
                                
                                success = detection_results is not None
                                    
                            else:
                                success = False
                                detection_results = {
                                    'timestamp': datetime.datetime.now().isoformat(),
                                    'barcode': None,
                                    'barcode_scan_failed': True,
                                    'error_message': 'Barcode scan failed or timed out'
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
                        # === CAMERA BARCODE MODE ===
                        def progress_callback(progress):
                            if not self.barcode_scan_cancelled:
                                self.after(10, lambda p=progress: self.update_barcode_progress(p))
                        
                        # Use the camera barcode method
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
                    self.logger.error(f"Error in single PCB scan task: {e}")
                    if not self.barcode_scan_cancelled:
                        error_msg = str(e)
                        self.after(10, lambda msg=error_msg: self.complete_barcode_scan_error(msg))
            
            # Run barcode scanning in a separate thread
            threading.Thread(target=run_single_pcb_scan_task, daemon=True).start()
                
        except Exception as e:
            messagebox.showerror("Inspection Error", f"Error starting single PCB inspection: {e}")
            return None
        
    def process_single_pcb_with_serial(self, full_image, barcode_data, project, project_config, pcb_name):
        """Process single PCB inspection with serial mapping using PCBCropper"""
        try:
            # Get customer from project config
            customer = project_config.get('customer', 'AXC')
            
            # Get PCB coordinates from config manager using the current project
            current_project = self.current_project_name or project
            pcb_coordinates = self.detector.config_manager.get_pcb_coordinates(current_project)
            
            # Update PCB cropper with coordinates from config
            if pcb_coordinates:
                for pcb, coords in pcb_coordinates.items():
                    self.pcb_cropper.set_pcb_crop_coordinates(pcb, coords)
                self.logger.info(f"Updated PCB cropper coordinates from project {current_project}")
            
            # Use PCB cropper to crop and resize the specific PCB
            original_crop, resized_crop = self.pcb_cropper.crop_and_resize_pcb_by_name(
                full_image, pcb_name, target_size=(240, 240)
            )
            
            if original_crop is None or resized_crop is None:
                raise ValueError(f"Failed to crop {pcb_name} from image")
            
            # ✅ USE CONTEXT-AWARE PROCESSING
            processed_crop, detection_results = self.detector.process_frame_with_context(
                resized_crop, customer, project_config
            )
            
            # Add serial mapping information
            detection_results['barcode'] = barcode_data
            detection_results['project'] = project
            detection_results['project_config'] = project_config
            detection_results['pcb_name'] = pcb_name
            detection_results['pcb_coordinates'] = self.pcb_cropper.get_pcb_crop_coordinates(pcb_name)
            detection_results['detection_method'] = f'{pcb_name}_only'
            detection_results['original_crop'] = original_crop
            detection_results['resized_crop'] = resized_crop
            detection_results['processed_crop'] = processed_crop
            
            # Create a full image with the processed crop overlaid
            processed_frame = full_image.copy()
            
            # Get coordinates for overlay
            coords = self.pcb_cropper.get_pcb_crop_coordinates(pcb_name)
            if coords:
                x, y, w, h = coords
                # Resize processed crop back to original crop size
                processed_crop_resized = cv2.resize(processed_crop, (w, h))
                processed_frame[y:y+h, x:x+w] = processed_crop_resized
            
            self.logger.info(f"Successfully processed {pcb_name} with customer {customer} and coordinates {coords}")
            return processed_frame, detection_results
            
        except Exception as e:
            self.logger.error(f"Error in single PCB with serial processing: {e}")
            return full_image, None
        
    def run_standard_inspection(self):
        """Run standard single PCB inspection (legacy mode)"""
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
            
            self.logger.info("Starting standard inspection mode (legacy)")
            
            # Create and show working popup
            working_popup = self.create_working_popup()
            
            # Create a background task to run inference and update UI after
            def run_standard_inference_task():
                try:
                    # Process frame with detector (standard single PCB mode)
                    processed_frame, detection_results = self.detector.process_frame(self.latest_raw_frame)
                    
                    # Add standard processing metadata
                    detection_results['detection_method'] = 'standard_single_pcb'
                    detection_results['barcode_source'] = 'none'
                    detection_results['processing_mode'] = 'legacy'
                    
                    self.logger.info('Finished standard process_frame')
                    
                    # Convert to RGB for Tkinter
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
                    
                    # Schedule UI updates (on main thread)
                    # First destroy working popup
                    self.after(100, lambda: self.safe_destroy(working_popup))
                    # Then show results popup
                    self.after(200, lambda: self.show_result_popup(detection_results, image_path))
                    
                    self.latest_detection_results = detection_results
                    return detection_results
                    
                except Exception as e:
                    # Close working popup and show error
                    err_msg = f"Error running standard inspection: {e}"
                    self.logger.error(err_msg)
                    self.after(100, lambda: self.safe_destroy(working_popup))
                    self.after(200, lambda msg=err_msg: messagebox.showerror("Inspection Error", msg))
                    return None
            
            # Run inference in a separate thread to avoid freezing the UI
            threading.Thread(target=run_standard_inference_task, daemon=True).start()
                
        except Exception as e:
            messagebox.showerror("Inspection Error", f"Error starting standard inspection: {e}")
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
        """Update the side panel with inspection results - Use detector validation"""
        if not results:
            return
            
        # Format timestamp
        timestamp = format_iso_datetime(results['timestamp'])
        self.time_var.set(timestamp)
        
        # Barcode
        self.barcode_var.set(results['barcode'] or "Not detected")
        
        # Project
        self.project_var.set(results['project'] or "Unknown")
        
        # ✅ USE DETECTOR VALIDATION instead of hardcoded logic
        overall_valid = results.get('is_valid', False)
        color_valid = results.get('color_valid', True)
        
        # Update result indicator
        if overall_valid and color_valid:
            self.result_indicator.config(text="PASS", fg="green", bg="#e6ffe6")
            self.status_frame.config(bg="#e6ffe6")
        else:
            self.result_indicator.config(text="FAIL", fg="red", bg="#ffe6e6")
            self.status_frame.config(bg="#ffe6e6")
        
        # ✅ GET VALIDATION FROM DETECTOR RESULTS instead of hardcoding
        customer = results.get('customer', 'AXC')
        project_config = results.get('project_config', {})
        
        # Clear existing component frames
        for widget in self.counts_frame.winfo_children():
            widget.destroy()
        
        # ✅ USE DETECTOR'S COMPONENT VALIDATION
        component_validation = results.get('component_validation', {})
        expected_counts = results.get('expected_counts', {})
        detected_counts = results.get('detected_counts', {})
        
        row = 0
        for component, count in detected_counts.items():
            expected = expected_counts.get(component, 0)
            is_valid = component_validation.get(component, {}).get('valid', False)
            
            # ✅ USE DETECTOR METHOD for display name
            display_name = self.detector.get_component_display_name(component, customer)
            
            ttk.Label(self.counts_frame, text=f"{display_name}:").grid(
                row=row, column=0, sticky="w", padx=5, pady=2)
            
            count_text = f"{count}/{expected}"
            count_color = "green" if is_valid else "red"
            count_label = ttk.Label(self.counts_frame, text=count_text, foreground=count_color)
            count_label.grid(row=row, column=1, sticky="w", padx=5, pady=2)
            row += 1
        
        # ✅ USE DETECTOR'S WIRE VALIDATION for LNK
        if customer == 'LNK':
            wire_validation = results.get('wire_validation', {})
            
            # Add wire sequence status from detector results
            if wire_validation:
                row += 1
                ttk.Label(self.counts_frame, text="Wire Sequence:").grid(
                    row=row, column=0, sticky="w", padx=5, pady=2)
                
                sequence_correct = wire_validation.get('sequence_correct', False)
                sequence_text = "OK" if sequence_correct else "NG"
                sequence_color = "green" if sequence_correct else "red"
                sequence_label = ttk.Label(self.counts_frame, text=sequence_text, foreground=sequence_color)
                sequence_label.grid(row=row, column=1, sticky="w", padx=5, pady=2)
        
        # ✅ USE DETECTOR'S COLOR VALIDATION
        color_validation = results.get('color_validation', {})
        if color_validation.get('enabled', False):
            # Show color frame
            if not self.color_frame.winfo_manager():
                self.color_frame.pack(fill="x", pady=5, after=self.counts_frame)
                
            # Clear existing widgets
            for widget in self.color_frame.winfo_children():
                widget.destroy()
                
            # Add color info from detector results
            expected_color = color_validation.get('expected')
            detected_color = color_validation.get('detected')
            is_color_valid = color_validation.get('valid', False)
            
            ttk.Label(self.color_frame, text="Expected:").grid(row=0, column=0, sticky="w", padx=5, pady=2)
            ttk.Label(self.color_frame, text=expected_color or "None").grid(row=0, column=1, sticky="w", padx=5, pady=2)
            
            ttk.Label(self.color_frame, text="Detected:").grid(row=1, column=0, sticky="w", padx=5, pady=2)
            ttk.Label(self.color_frame, text=detected_color or "Not detected").grid(row=1, column=1, sticky="w", padx=5, pady=2)
            
            ttk.Label(self.color_frame, text="Status:").grid(row=2, column=0, sticky="w", padx=5, pady=2)
            color_status = "OK" if is_color_valid else "NG"
            color_label = ttk.Label(self.color_frame, text=color_status,
                                foreground="green" if is_color_valid else "red")
            color_label.grid(row=2, column=1, sticky="w", padx=5, pady=2)
        else:
            # Hide color frame
            if self.color_frame.winfo_manager():
                self.color_frame.pack_forget()
        
        # Rest of the method remains the same...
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