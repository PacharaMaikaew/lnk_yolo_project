#src/gui/config_editor.py
import os
import sys
import tkinter as tk
from tkinter import ttk, filedialog, messagebox, colorchooser
import cv2
import numpy as np
from PIL import Image, ImageTk
import logging

# Add parent directory to path for imports
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from config_manager import ConfigManager

class ColorHSVFrame(ttk.Frame):
    """Frame for editing HSV color ranges"""
    
    def __init__(self, parent, color_name, h_range, s_range, v_range, on_update=None):
        super().__init__(parent, padding=10)
        self.parent = parent
        self.color_name = color_name
        self.h_range = h_range
        self.s_range = s_range
        self.v_range = v_range
        self.on_update = on_update
        
        # Create widgets
        ttk.Label(self, text=f"Color: {color_name}", font=('', 12, 'bold')).grid(row=0, column=0, columnspan=4, sticky='w')
        
        # H range
        ttk.Label(self, text="Hue Range:").grid(row=1, column=0, sticky='w')
        self.h_min_var = tk.IntVar(value=h_range[0])
        self.h_max_var = tk.IntVar(value=h_range[1])
        self.h_min_scale = ttk.Scale(self, from_=0, to=180, orient='horizontal', variable=self.h_min_var, command=self.update_preview)
        self.h_max_scale = ttk.Scale(self, from_=0, to=180, orient='horizontal', variable=self.h_max_var, command=self.update_preview)
        self.h_min_scale.grid(row=1, column=1, sticky='ew')
        self.h_max_scale.grid(row=1, column=3, sticky='ew')
        ttk.Label(self, text="Min:").grid(row=1, column=2, sticky='w')
        ttk.Spinbox(self, from_=0, to=180, width=5, textvariable=self.h_min_var, command=self.update_preview).grid(row=1, column=2, sticky='e')
        ttk.Spinbox(self, from_=0, to=180, width=5, textvariable=self.h_max_var, command=self.update_preview).grid(row=1, column=4, sticky='w')
        
        # S range
        ttk.Label(self, text="Saturation Range:").grid(row=2, column=0, sticky='w')
        self.s_min_var = tk.IntVar(value=s_range[0])
        self.s_max_var = tk.IntVar(value=s_range[1])
        self.s_min_scale = ttk.Scale(self, from_=0, to=255, orient='horizontal', variable=self.s_min_var, command=self.update_preview)
        self.s_max_scale = ttk.Scale(self, from_=0, to=255, orient='horizontal', variable=self.s_max_var, command=self.update_preview)
        self.s_min_scale.grid(row=2, column=1, sticky='ew')
        self.s_max_scale.grid(row=2, column=3, sticky='ew')
        ttk.Label(self, text="Min:").grid(row=2, column=2, sticky='w')
        ttk.Spinbox(self, from_=0, to=255, width=5, textvariable=self.s_min_var, command=self.update_preview).grid(row=2, column=2, sticky='e')
        ttk.Spinbox(self, from_=0, to=255, width=5, textvariable=self.s_max_var, command=self.update_preview).grid(row=2, column=4, sticky='w')
        
        # V range
        ttk.Label(self, text="Value Range:").grid(row=3, column=0, sticky='w')
        self.v_min_var = tk.IntVar(value=v_range[0])
        self.v_max_var = tk.IntVar(value=v_range[1])
        self.v_min_scale = ttk.Scale(self, from_=0, to=255, orient='horizontal', variable=self.v_min_var, command=self.update_preview)
        self.v_max_scale = ttk.Scale(self, from_=0, to=255, orient='horizontal', variable=self.v_max_var, command=self.update_preview)
        self.v_min_scale.grid(row=3, column=1, sticky='ew')
        self.v_max_scale.grid(row=3, column=3, sticky='ew')
        ttk.Label(self, text="Min:").grid(row=3, column=2, sticky='w')
        ttk.Spinbox(self, from_=0, to=255, width=5, textvariable=self.v_min_var, command=self.update_preview).grid(row=3, column=2, sticky='e')
        ttk.Spinbox(self, from_=0, to=255, width=5, textvariable=self.v_max_var, command=self.update_preview).grid(row=3, column=4, sticky='w')
        
        # Preview canvas
        self.preview_canvas = tk.Canvas(self, width=100, height=50, bg='white')
        self.preview_canvas.grid(row=4, column=0, columnspan=5, pady=5)
        
        # Update button
        ttk.Button(self, text="Update", command=self.on_update_click).grid(row=5, column=3, columnspan=2, sticky='e', pady=5)
        
        # Use variable trace to update preview when values change
        self.h_min_var.trace_add('write', lambda *args: self.update_preview())
        self.h_max_var.trace_add('write', lambda *args: self.update_preview())
        self.s_min_var.trace_add('write', lambda *args: self.update_preview())
        self.s_max_var.trace_add('write', lambda *args: self.update_preview())
        self.v_min_var.trace_add('write', lambda *args: self.update_preview())
        self.v_max_var.trace_add('write', lambda *args: self.update_preview())
        
        # Configure grid
        self.columnconfigure(1, weight=1)
        self.columnconfigure(3, weight=1)
        
        # Initial preview
        self.update_preview()
    
    def update_preview(self, *args):
        """Update color preview based on HSV values"""
        # Create HSV color swatch
        h_mid = (self.h_min_var.get() + self.h_max_var.get()) // 2
        s_mid = (self.s_min_var.get() + self.s_max_var.get()) // 2
        v_mid = (self.v_min_var.get() + self.v_max_var.get()) // 2
        
        # Create HSV color image
        hsv = np.zeros((50, 100, 3), dtype=np.uint8)
        hsv[:, :, 0] = h_mid
        hsv[:, :, 1] = s_mid
        hsv[:, :, 2] = v_mid
        
        # Convert to BGR and then to RGB for display
        bgr = cv2.cvtColor(hsv, cv2.COLOR_HSV2BGR)
        rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
        
        # Create PhotoImage
        img = Image.fromarray(rgb)
        self.preview_img = ImageTk.PhotoImage(image=img)
        
        # Update canvas
        self.preview_canvas.create_image(0, 0, anchor='nw', image=self.preview_img)
    
    def on_update_click(self):
        """Called when the update button is clicked"""
        if self.on_update:
            h_range = [self.h_min_var.get(), self.h_max_var.get()]
            s_range = [self.s_min_var.get(), self.s_max_var.get()]
            v_range = [self.v_min_var.get(), self.v_max_var.get()]
            self.on_update(self.color_name, h_range, s_range, v_range)
    
    def get_hsv_ranges(self):
        """Get current HSV ranges"""
        return [
            [self.h_min_var.get(), self.h_max_var.get()],
            [self.s_min_var.get(), self.s_max_var.get()],
            [self.v_min_var.get(), self.v_max_var.get()]
        ]
    
    def get_color_name(self):
        """Get color name"""
        return self.color_name


class ProjectFrame(ttk.Frame):
    """Frame for editing project configuration"""
    
    def __init__(self, parent, project_name, project_data, available_colors, on_update=None):
        super().__init__(parent, padding=10)
        self.parent = parent
        self.project_name = project_name
        self.project_data = project_data  # Store full project data
        self.on_update = on_update
        
        # Create widgets
        ttk.Label(self, text=f"Project: {project_name}", font=('', 12, 'bold')).grid(row=0, column=0, columnspan=3, sticky='w')
        
        # Color selector
        ttk.Label(self, text="Color:").grid(row=1, column=0, sticky='w')
        color = project_data.get('color')
        self.color_var = tk.StringVar(value=color if color else "None")
        color_menu = ttk.Combobox(self, textvariable=self.color_var, values=["None"] + available_colors)
        color_menu.grid(row=1, column=1, columnspan=2, sticky='ew')
        
        # Label count selector
        ttk.Label(self, text="Required Labels:").grid(row=2, column=0, sticky='w')
        self.label_count_var = tk.IntVar(value=project_data.get('label_count', 0))
        ttk.Spinbox(self, from_=0, to=10, width=5, textvariable=self.label_count_var).grid(row=2, column=1, sticky='w')
        
        # Customer selector
        ttk.Label(self, text="Customer:").grid(row=3, column=0, sticky='w')
        self.customer_var = tk.StringVar(value=project_data.get('customer', 'AXC'))
        customer_menu = ttk.Combobox(self, textvariable=self.customer_var, 
                                   values=["AXC", "LNK", "LDL"], width=10)
        customer_menu.grid(row=3, column=1, sticky='w')
        customer_menu.bind('<<ComboboxSelected>>', self._on_customer_change)
        
        # ✅ NEW: PCB Inspection Configuration Section (MOVED TO THE TOP)
        pcb_config_frame = ttk.LabelFrame(self, text="PCB Inspection Configuration", padding=10)
        pcb_config_frame.grid(row=4, column=0, columnspan=3, sticky='ew', pady=(10, 0))
        
        # ✅ PCB Inspection Selection
        pcb_selection_frame = ttk.Frame(pcb_config_frame)
        pcb_selection_frame.grid(row=0, column=0, columnspan=2, sticky='ew', pady=(5, 0))
        
        ttk.Label(pcb_selection_frame, text="PCB Inspection Selection:", 
                 font=('', 10, 'bold')).grid(row=0, column=0, columnspan=3, sticky='w', pady=(0, 5))
        
        # PCB1 Inspection Checkbox
        self.pcb1_enabled_var = tk.BooleanVar(value=project_data.get('pcb1_enabled', True))
        self.pcb1_chk = ttk.Checkbutton(pcb_selection_frame, text="Enable PCB1 Inspection", 
                                       variable=self.pcb1_enabled_var, command=self._on_pcb_selection_change)
        self.pcb1_chk.grid(row=1, column=0, sticky='w', padx=(20, 10))
        
        # PCB2 Inspection Checkbox
        self.pcb2_enabled_var = tk.BooleanVar(value=project_data.get('pcb2_enabled', True))
        self.pcb2_chk = ttk.Checkbutton(pcb_selection_frame, text="Enable PCB2 Inspection", 
                                       variable=self.pcb2_enabled_var, command=self._on_pcb_selection_change)
        self.pcb2_chk.grid(row=1, column=1, sticky='w', padx=(10, 0))
        
        # PCB Selection Status Display
        self.pcb_status_var = tk.StringVar()
        self.pcb_status_label = ttk.Label(pcb_selection_frame, textvariable=self.pcb_status_var, 
                                        font=('', 9, 'italic'), foreground='blue')
        self.pcb_status_label.grid(row=2, column=0, columnspan=3, sticky='w', padx=(20, 0), pady=(5, 0))
        
        # Wire Detection Configuration (for LNK projects)
        self.wire_config_frame = ttk.LabelFrame(self, text="Wire Detection Configuration", padding=10)
        
        # Required Colors
        ttk.Label(self.wire_config_frame, text="Required Wire Colors:").grid(row=0, column=0, sticky='w')
        required_colors = project_data.get('required_colors', ['Red', 'Yellow', 'Grey', 'Purple'])
        self.required_colors_var = tk.StringVar(value=', '.join(required_colors))
        colors_entry = ttk.Entry(self.wire_config_frame, textvariable=self.required_colors_var, width=30)
        colors_entry.grid(row=0, column=1, sticky='ew', padx=(5, 0))
        
        # Wire Sequence Required
        self.wire_sequence_var = tk.BooleanVar(value=project_data.get('wire_sequence_required', True))
        ttk.Checkbutton(self.wire_config_frame, text="Wire Sequence Validation Required", 
                       variable=self.wire_sequence_var).grid(row=1, column=0, columnspan=2, sticky='w', pady=(5, 0))
        
        # Update button
        ttk.Button(self, text="Update Project", command=self.on_update_click).grid(row=6, column=2, sticky='e', pady=10)
        
        # Configure grid columns
        self.columnconfigure(1, weight=1)
        pcb_config_frame.columnconfigure(1, weight=1)
        pcb_selection_frame.columnconfigure(0, weight=1)
        pcb_selection_frame.columnconfigure(1, weight=1)
        self.wire_config_frame.columnconfigure(1, weight=1)
        
        # Initial UI updates
        self._on_customer_change()
        self._update_pcb_status()

    def _on_customer_change(self, event=None):
        """Handle customer selection change"""
        customer = self.customer_var.get()
        
        # Show/hide wire configuration for LNK customers
        if customer == 'LNK':
            self.wire_config_frame.grid(row=5, column=0, columnspan=3, sticky='ew', pady=(10, 0))
        else:
            self.wire_config_frame.grid_remove()

    def _on_dual_pcb_change(self):
        """Handle dual PCB mode change"""
        dual_pcb_enabled = self.dual_pcb_var.get()
        
        # Enable/disable PCB selection checkboxes
        state = 'normal' if dual_pcb_enabled else 'disabled'
        self.pcb1_chk.config(state=state)
        self.pcb2_chk.config(state=state)
        
        if not dual_pcb_enabled:
            # If dual PCB is disabled, disable dual serial too
            self.dual_serial_var.set(False)
            # Reset PCB selection to both enabled
            self.pcb1_enabled_var.set(True)
            self.pcb2_enabled_var.set(True)
        
        self._update_pcb_status()

    def _on_dual_serial_change(self):
        """Handle dual serial mode change"""
        dual_serial_enabled = self.dual_serial_var.get()
        
        if dual_serial_enabled and not self.dual_pcb_var.get():
            # Auto-enable dual PCB if dual serial is enabled
            self.dual_pcb_var.set(True)
            self._on_dual_pcb_change()
        
        self._update_pcb_status()

    def _on_pcb_selection_change(self):
        """Handle PCB selection change"""
        pcb1_enabled = self.pcb1_enabled_var.get()
        pcb2_enabled = self.pcb2_enabled_var.get()
        
        # Ensure at least one PCB is selected
        if not pcb1_enabled and not pcb2_enabled:
            # Re-enable the last one that was unchecked
            self.pcb1_enabled_var.set(True)
            self.pcb2_enabled_var.set(True)
            messagebox.showwarning("Invalid Selection", 
                                 "At least one PCB must be enabled for inspection.")
        
        self._update_pcb_status() 

    def _update_pcb_status(self):
        """Update PCB status display - Modified for new single PCB dual mode"""
        pcb1_enabled = self.pcb1_enabled_var.get()
        pcb2_enabled = self.pcb2_enabled_var.get()
        
        if pcb1_enabled and pcb2_enabled:
            status = "Dual PCB Mode: Both PCB1 and PCB2 active"
            color = "blue"
        elif pcb1_enabled:
            status = "PCB1 Only Dual Mode: PCB1 active, PCB2 marked as NG"
            color = "orange"
        elif pcb2_enabled:
            status = "PCB2 Only Dual Mode: PCB2 active, PCB1 marked as NG"
            color = "orange"
        else:
            status = "No PCB selected"
            color = "red"
        
        self.pcb_status_var.set(status)
        self.pcb_status_label.config(foreground=color)

    def on_update_click(self):
        """Called when the update button is clicked"""
        if self.on_update:
            # Get color
            color = self.color_var.get()
            color = None if color == "None" else color
            
            # Get label count
            label_count = self.label_count_var.get()
            
            # Get customer
            customer = self.customer_var.get()
            
            # Get PCB configuration
            pcb1_enabled = self.pcb1_enabled_var.get()
            pcb2_enabled = self.pcb2_enabled_var.get()
            
            # Get wire configuration (for LNK)
            wire_config = {}
            if customer == 'LNK':
                required_colors = [c.strip() for c in self.required_colors_var.get().split(',')]
                wire_config = {
                    'required_colors': required_colors,
                    'wire_sequence_required': self.wire_sequence_var.get()
                }
            
            # Call update with all parameters
            self.on_update(self.project_name, color, label_count, customer, 
                         pcb1_enabled, pcb2_enabled, wire_config)

    
    def get_project_config(self):
        """Get current project configuration"""
        color = self.color_var.get()
        color = None if color == "None" else color
        
        config = {
            'color': color,
            'label_count': self.label_count_var.get(),
            'customer': self.customer_var.get(),
            'dual_pcb': self.dual_pcb_var.get(),
            'dual_serial_support': self.dual_serial_var.get(),
            'pcb1_enabled': self.pcb1_enabled_var.get(),
            'pcb2_enabled': self.pcb2_enabled_var.get(),
        }
        
        # Add wire configuration for LNK
        if self.customer_var.get() == 'LNK':
            required_colors = [c.strip() for c in self.required_colors_var.get().split(',')]
            config.update({
                'required_colors': required_colors,
                'wire_sequence_required': self.wire_sequence_var.get()
            })
        
        return config
    
    def get_project_name(self):
        """Get project name"""
        return self.project_name


class ConfigEditor(ttk.Frame):
    """Main configuration editor interface"""
    
    def __init__(self, parent, config_manager=None):
        super().__init__(parent, padding=10)
        self.parent = parent
        self.logger = logging.getLogger(self.__class__.__name__)  # ADD
        self.camera_frame = None
        self._pending_project_for_camera = None
        
        if config_manager is None:
            self.config_manager = ConfigManager()
        else:
            self.config_manager = config_manager
        
        self.create_widgets()
    
    def attach_camera_frame(self, camera_frame):
        """Attach CameraFrame so we can auto-configure modes."""
        self.camera_frame = camera_frame
        # If user already chose a project before camera was attached, apply now
        if self._pending_project_for_camera:
            proj = self._pending_project_for_camera
            self.logger.info(f"Applying deferred auto-config for project: {proj}")
            self.auto_configure_camera_processing_modes(proj)
            self._pending_project_for_camera = None

    def create_widgets(self):
        """Create all widgets"""
        # Create notebook for tabs
        self.notebook = ttk.Notebook(self)
        self.notebook.pack(fill='both', expand=True)
        
        # Create tabs
        self.general_tab = ttk.Frame(self.notebook, padding=10)
        self.projects_tab = ttk.Frame(self.notebook, padding=10)
        self.colors_tab = ttk.Frame(self.notebook, padding=10)
        self.database_tab = ttk.Frame(self.notebook, padding=10)
        self.api_tab = ttk.Frame(self.notebook, padding=10)
        
        self.notebook.add(self.general_tab, text='General')
        self.notebook.add(self.projects_tab, text='Projects')
        self.notebook.add(self.colors_tab, text='Colors')
        self.notebook.add(self.database_tab, text='Database')
        self.notebook.add(self.api_tab, text='API Integration')

        # Setup each tab
        self.setup_general_tab()
        self.setup_projects_tab()
        self.setup_colors_tab()
        self.setup_database_tab()
        self.setup_api_tab()

        # Action buttons at the bottom
        button_frame = ttk.Frame(self)
        button_frame.pack(fill='x', pady=10)
        
        ttk.Button(button_frame, text="Save All Changes", command=self.save_all_changes).pack(side='right', padx=5)
        ttk.Button(button_frame, text="Import Config", command=self.import_config).pack(side='right', padx=5)
        ttk.Button(button_frame, text="Export Config", command=self.export_config).pack(side='right', padx=5)
    
    def setup_general_tab(self):
        """Setup general configuration tab"""
        # YOLO Model configuration
        model_frame = ttk.LabelFrame(self.general_tab, text="YOLO Model", padding=10)
        model_frame.pack(fill='x', pady=5)
        
        model_config = self.config_manager.get_model_config()
        
        ttk.Label(model_frame, text="Model Path:").grid(row=0, column=0, sticky='w')
        self.model_path_var = tk.StringVar(value=model_config["path"])
        model_path_entry = ttk.Entry(model_frame, textvariable=self.model_path_var, width=40)
        model_path_entry.grid(row=0, column=1, padx=5, sticky='ew')
        ttk.Button(model_frame, text="Browse", command=self.browse_model_path).grid(row=0, column=2)

        self.auto_select_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(
            model_frame,
            text="Auto select model by project",
            variable=self.auto_select_var
        ).grid(row=0, column=3, padx=5, sticky='w')
        
        ttk.Label(model_frame, text="Confidence Threshold:").grid(row=1, column=0, sticky='w')
        self.confidence_var = tk.DoubleVar(value=model_config["confidence"])
        confidence_scale = ttk.Scale(model_frame, from_=0.1, to=1.0, variable=self.confidence_var, orient='horizontal')
        confidence_scale.grid(row=1, column=1, padx=5, sticky='ew')
        ttk.Label(model_frame, textvariable=self.confidence_var).grid(row=1, column=2)
        
        # Camera configuration
        camera_frame = ttk.LabelFrame(self.general_tab, text="Camera Settings", padding=10)
        camera_frame.pack(fill='x', pady=5)
        
        camera_config = self.config_manager.get_camera_config()
        
        ttk.Label(camera_frame, text="Capture Resolution:").grid(row=0, column=0, sticky='w')
        self.capture_width_var = tk.IntVar(value=camera_config["capture_shape"][0])
        self.capture_height_var = tk.IntVar(value=camera_config["capture_shape"][1])
        ttk.Spinbox(camera_frame, from_=640, to=8000, width=6, textvariable=self.capture_width_var).grid(row=0, column=1)
        ttk.Label(camera_frame, text="x").grid(row=0, column=2)
        ttk.Spinbox(camera_frame, from_=480, to=6000, width=6, textvariable=self.capture_height_var).grid(row=0, column=3)
        
        ttk.Label(camera_frame, text="Display Resolution:").grid(row=1, column=0, sticky='w')
        self.resize_width_var = tk.IntVar(value=camera_config["resize_shape"][0])
        self.resize_height_var = tk.IntVar(value=camera_config["resize_shape"][1])
        ttk.Spinbox(camera_frame, from_=320, to=4000, width=6, textvariable=self.resize_width_var).grid(row=1, column=1)
        ttk.Label(camera_frame, text="x").grid(row=1, column=2)
        ttk.Spinbox(camera_frame, from_=240, to=3000, width=6, textvariable=self.resize_height_var).grid(row=1, column=3)
        
        ttk.Label(camera_frame, text="Flip Image:").grid(row=2, column=0, sticky='w')
        self.vflip_var = tk.BooleanVar(value=camera_config["transform"]["vflip"])
        self.hflip_var = tk.BooleanVar(value=camera_config["transform"]["hflip"])
        ttk.Checkbutton(camera_frame, text="Vertical Flip", variable=self.vflip_var).grid(row=2, column=1, columnspan=2, sticky='w')
        ttk.Checkbutton(camera_frame, text="Horizontal Flip", variable=self.hflip_var).grid(row=2, column=3, sticky='w')
        
        # Barcode configuration
        barcode_frame = ttk.LabelFrame(self.general_tab, text="Barcode Scanner", padding=10)
        barcode_frame.pack(fill='x', pady=5)
        
        barcode_config = self.config_manager.get_barcode_config()
        
        ttk.Label(barcode_frame, text="Barcode Length:").grid(row=0, column=0, sticky='w')
        self.barcode_length_var = tk.IntVar(value=barcode_config["length"])
        ttk.Spinbox(barcode_frame, from_=1, to=50, width=5, textvariable=self.barcode_length_var).grid(row=0, column=1, sticky='w')
        
        ttk.Label(barcode_frame, text="Max Rotation Angle:").grid(row=1, column=0, sticky='w')
        self.max_angle_var = tk.IntVar(value=barcode_config["max_rotation_angle"])
        ttk.Spinbox(barcode_frame, from_=0, to=90, width=5, textvariable=self.max_angle_var).grid(row=1, column=1, sticky='w')
        
        ttk.Label(barcode_frame, text="Rotation Step:").grid(row=2, column=0, sticky='w')
        self.step_var = tk.IntVar(value=barcode_config["rotation_step"])
        ttk.Spinbox(barcode_frame, from_=1, to=10, width=5, textvariable=self.step_var).grid(row=2, column=1, sticky='w')
        
        # Configure grid columns
        self.general_tab.columnconfigure(1, weight=1)
        model_frame.columnconfigure(1, weight=1)
        camera_frame.columnconfigure(1, weight=1)
        barcode_frame.columnconfigure(1, weight=1)
    
    def setup_projects_tab(self):
        """Setup projects configuration tab"""
        # Project list frame
        control_frame = ttk.Frame(self.projects_tab)
        control_frame.pack(fill='x', pady=5)
        
        ttk.Label(control_frame, text="Select Project:").pack(side='left', padx=5)
        
        # Create a list of projects
        projects = list(self.config_manager.get_all_projects().keys())
        self.project_var = tk.StringVar()
        if projects:
            self.project_var.set(projects[0])
        
        self.project_combobox = ttk.Combobox(control_frame, textvariable=self.project_var, values=projects, width=30)
        self.project_combobox.pack(side='left', padx=5)
        self.project_combobox.bind('<<ComboboxSelected>>', self.on_project_selected)
        
        ttk.Button(control_frame, text="Add New Project", command=self.add_new_project).pack(side='right', padx=5)
        ttk.Button(control_frame, text="Delete Project", command=self.delete_project).pack(side='right', padx=5)
        
        # Create a frame for project details
        self.project_details_frame = ttk.Frame(self.projects_tab)
        self.project_details_frame.pack(fill='both', expand=True, pady=10)
        
        # If we have projects, select the first one
        if projects:
            self.load_project(projects[0])
    
    def setup_colors_tab(self):
        """Setup colors configuration tab"""
        # Color list frame
        control_frame = ttk.Frame(self.colors_tab)
        control_frame.pack(fill='x', pady=5)
        
        ttk.Label(control_frame, text="Select Color:").pack(side='left', padx=5)
        
        # Create a list of colors
        colors = list(self.config_manager.get_all_colors().keys())
        self.color_var = tk.StringVar()
        if colors:
            self.color_var.set(colors[0])
        
        self.color_combobox = ttk.Combobox(control_frame, textvariable=self.color_var, values=colors, width=30)
        self.color_combobox.pack(side='left', padx=5)
        self.color_combobox.bind('<<ComboboxSelected>>', self.on_color_selected)
        
        ttk.Button(control_frame, text="Add New Color", command=self.add_new_color).pack(side='right', padx=5)
        ttk.Button(control_frame, text="Delete Color", command=self.delete_color).pack(side='right', padx=5)
        
        # Create a frame for color details
        self.color_details_frame = ttk.Frame(self.colors_tab)
        self.color_details_frame.pack(fill='both', expand=True, pady=10)
        
        # If we have colors, select the first one
        if colors:
            self.load_color(colors[0])
    
    def setup_database_tab(self):
        """Setup database configuration tab"""
        # Database configuration
        db_frame = ttk.LabelFrame(self.database_tab, text="Database Settings", padding=10)
        db_frame.pack(fill='x', pady=5)
        
        db_config = self.config_manager.get_database_config()
        
        ttk.Label(db_frame, text="Database Path:").grid(row=0, column=0, sticky='w')
        self.db_path_var = tk.StringVar(value=db_config["path"])
        db_path_entry = ttk.Entry(db_frame, textvariable=self.db_path_var, width=40)
        db_path_entry.grid(row=0, column=1, padx=5, sticky='ew')
        ttk.Button(db_frame, text="Browse", command=self.browse_db_path).grid(row=0, column=2)
        
        ttk.Label(db_frame, text="Auto Backup:").grid(row=1, column=0, sticky='w')
        self.auto_backup_var = tk.BooleanVar(value=db_config["auto_backup"])
        ttk.Checkbutton(db_frame, variable=self.auto_backup_var).grid(row=1, column=1, padx=5, sticky='w')
        
        ttk.Label(db_frame, text="Backup Interval (days):").grid(row=2, column=0, sticky='w')
        self.backup_interval_var = tk.IntVar(value=db_config["backup_interval_days"])
        ttk.Spinbox(db_frame, from_=1, to=30, width=5, textvariable=self.backup_interval_var).grid(row=2, column=1, sticky='w')
        
        # Database utilities
        util_frame = ttk.LabelFrame(self.database_tab, text="Database Utilities", padding=10)
        util_frame.pack(fill='x', pady=5)
        
        ttk.Button(util_frame, text="Backup Now", command=self.backup_database).pack(side='left', padx=5, pady=5)
        ttk.Button(util_frame, text="Export Data...", command=self.export_database).pack(side='left', padx=5, pady=5)
        ttk.Button(util_frame, text="View Statistics...", command=self.view_statistics).pack(side='left', padx=5, pady=5)
        
        # Configure grid columns
        db_frame.columnconfigure(1, weight=1)

    def setup_api_tab(self):
        """Setup API integration tab"""
        # Import the API settings frame
        from gui.api_settings import APISettingsFrame
        
        # Create API settings frame
        self.api_settings = APISettingsFrame(self.api_tab, self.config_manager)
        self.api_settings.pack(fill='both', expand=True)
        
        # Add help text
        help_text = ("Configure API integration to fetch project configuration from a central server based on barcode.\n"
                    "When enabled, the system will first check the API for project data before falling back to local configuration.")
        
        help_label = ttk.Label(self.api_tab, text=help_text, wraplength=600, justify='left', font=('', 9, 'italic'))
        help_label.pack(fill='x', pady=5, before=self.api_settings)

    def on_project_selected(self, event):
        """Called when a project is selected"""
        selected_project = self.project_var.get()
        self.load_project(selected_project)
        self.auto_select_model_for_project(selected_project)
        # If camera_frame not yet attached, defer
        if not self.camera_frame and not (hasattr(self.parent, 'camera_frame') and getattr(self.parent, 'camera_frame')):
            self.logger.info(f"Camera frame not ready; deferring auto-config for {selected_project}")
            self._pending_project_for_camera = selected_project
            return
        self.auto_configure_camera_processing_modes(selected_project)

    def auto_configure_camera_processing_modes(self, project_name):
        """Auto-configure camera processing modes based on selected project"""
        try:
            projects = self.config_manager.get_all_projects()
            if not projects or project_name not in projects:
                self.logger.warning(f"Project {project_name} not found for auto-config.")
                return
            project_config = projects[project_name]

            target_cam = None
            if self.camera_frame:
                target_cam = self.camera_frame
            elif hasattr(self.parent, 'camera_frame') and self.parent.camera_frame:
                target_cam = self.parent.camera_frame

            if target_cam:
                if not hasattr(target_cam, 'auto_configure_processing_mode'):
                    self.logger.error("CameraFrame missing auto_configure_processing_mode method.")
                    return
                target_cam.auto_configure_processing_mode(project_name, project_config)
                self.logger.info(f"Auto-configured processing modes for project: {project_name}")
            else:
                self.logger.warning("No camera_frame attached; queuing project.")
                self._pending_project_for_camera = project_name

        except Exception as e:
            self.logger.error(f"Error auto-configuring camera processing modes: {e}")
    
    def publish_project_change_event(self, project_name, project_config):
        """Publish project change event for other components to listen"""
        try:
            # Simple event system using parent window
            if hasattr(self.parent, 'on_project_change'):
                self.parent.on_project_change(project_name, project_config)
            
            self.logger.debug(f"Published project change event: {project_name}")
            
        except Exception as e:
            self.logger.error(f"Error publishing project change event: {e}")

    
    def auto_select_model_for_project(self, project_name: str):
        if not self.auto_select_var.get():
            return
        models = self.config_manager.get_all_models()
        proj = self.config_manager.get_all_projects().get(project_name, {})
        model_name = proj.get("model_name")
        if model_name and model_name in models:
            path = models[model_name]["path"]
            if self.model_path_var.get() != path:
                self.model_path_var.set(path)
                return
        # fallback to filename convention
        super_model = f"models/{project_name}.pt"
        if os.path.exists(super_model):
            if self.model_path_var.get() != super_model:
                self.model_path_var.set(super_model)
        else:
            # show expected path anyway
            self.model_path_var.set(super_model)
    
    def get_all_models(self):
        return self.config.get("models", {})

    def add_model(self, name, path, confidence=0.5):
        if "models" not in self.config:
            self.config["models"] = {}
        self.config["models"][name] = {"path": path, "confidence": confidence}
        return self.save_config()

    def get_model_for_project(self, project_name):
        """
        Get model configuration for a specific project
        
        Args:
            project_name: Name of the project
            
        Returns:
            dict: Model configuration with path and confidence
        """
        try:
            # Get project configuration
            projects = self.get_all_projects()
            if project_name not in projects:
                # Return default model config
                return self.get_model_config()
            
            project_config = projects[project_name]
            
            # Check if project has explicit model name
            model_name = project_config.get('model_name')
            if model_name:
                # Get model from models section
                models = self.config.get('models', {})
                if model_name in models:
                    return models[model_name]
            
            # Check if project has direct model path
            model_path = project_config.get('model_path')
            if model_path:
                return {
                    'path': model_path,
                    'confidence': project_config.get('confidence', 0.5)
                }
            
            # Fallback: try to find model file based on project name
            model_file = f"models/{project_name}.pt"
            if os.path.exists(model_file):
                return {
                    'path': model_file,
                    'confidence': 0.5
                }
            
            # Final fallback: return default model config
            return self.get_model_config()
            
        except Exception as e:
            self.logger.error(f"Error getting model for project {project_name}: {e}")
            return self.get_model_config()

    def load_project(self, project_name):
        """Load project details into the editor"""
        # Clear the frame
        for widget in self.project_details_frame.winfo_children():
            widget.destroy()
        
        # Get project details
        projects = self.config_manager.get_all_projects()
        if project_name not in projects:
            return
        
        project_data = projects[project_name]

        if self.auto_select_var.get():
            explicit = project_data.get("model_path")
            if explicit:
                if self.model_path_var.get() != explicit:
                    self.model_path_var.set(explicit)
            else:
                self.auto_select_model_for_project(project_name)
        
        # Create project frame with full project data
        available_colors = list(self.config_manager.get_all_colors().keys())
        project_frame = ProjectFrame(
            self.project_details_frame,
            project_name,
            project_data,  # Pass full project data instead of individual fields
            available_colors,
            on_update=self.update_project
        )
        project_frame.pack(fill='both', expand=True)
    
    def on_color_selected(self, event):
        """Called when a color is selected"""
        selected_color = self.color_var.get()
        self.load_color(selected_color)
    
    def load_color(self, color_name):
        """Load color details into the editor"""
        # Clear the frame
        for widget in self.color_details_frame.winfo_children():
            widget.destroy()
        
        # Get color details
        colors = self.config_manager.get_all_colors()
        if color_name not in colors:
            return
        
        color = colors[color_name]
        
        # Create color frame
        color_frame = ColorHSVFrame(
            self.color_details_frame,
            color_name,
            color["h"],
            color["s"],
            color["v"],
            on_update=self.update_color
        )
        color_frame.pack(fill='both', expand=True)
    
    def update_project(self, project_name, color, label_count, customer, 
                    pcb1_enabled, pcb2_enabled, wire_config=None):
        """Update project configuration - Single PCB now uses dual_pcb=true"""
        try:
            # Get current project config
            projects = self.config_manager.get_all_projects()
            if project_name not in projects:
                messagebox.showerror("Error", f"Project '{project_name}' not found.")
                return
            
            project_config = projects[project_name].copy()
            
            # Update basic fields
            project_config['color'] = color
            project_config['label_count'] = label_count
            project_config['customer'] = customer
            
            # ✅ MODIFIED PCB configuration logic - ALWAYS use dual_pcb=true for single PCB
            project_config['pcb1_enabled'] = pcb1_enabled
            project_config['pcb2_enabled'] = pcb2_enabled
            
            # ✅ NEW LOGIC: Single PCB OR dual PCB both use dual_pcb=true
            if pcb1_enabled and pcb2_enabled:
                # Both PCBs enabled - can use dual serial
                project_config['dual_pcb'] = True
                project_config['dual_serial_support'] = True  # Allow dual serial for both PCBs
            elif pcb1_enabled or pcb2_enabled:
                # ✅ CHANGED: Single PCB now ALWAYS uses dual_pcb=true, dual_serial=false
                project_config['dual_pcb'] = True
                project_config['dual_serial_support'] = False
            else:
                # No PCB selected (invalid) - fallback to standard
                project_config['dual_pcb'] = False
                project_config['dual_serial_support'] = False
            
            # Update wire configuration for LNK
            if customer == 'LNK' and wire_config:
                project_config.update(wire_config)
            
            # Update the project in config manager
            result = self.config_manager.update_project_full(project_name, project_config)
            
            if result:
                messagebox.showinfo("Success", f"Project '{project_name}' updated successfully.")
                
                # Auto-configure camera processing modes if attached
                if hasattr(self, 'camera_frame') and self.camera_frame:
                    self.camera_frame.auto_configure_processing_mode(project_name, project_config)
                
            else:
                messagebox.showerror("Error", f"Failed to update project '{project_name}'.")
                
        except Exception as e:
            self.logger.error(f"Error updating project: {e}")
            messagebox.showerror("Error", f"Error updating project: {e}")
                
    def update_color(self, color_name, h_range, s_range, v_range):
        """Update color configuration"""
        result = self.config_manager.update_color(color_name, h_range, s_range, v_range)
        if result:
            messagebox.showinfo("Success", f"Color '{color_name}' updated successfully.")
        else:
            messagebox.showerror("Error", f"Failed to update color '{color_name}'.")
    
    def add_new_project(self):
        """Add a new project"""
        name = simpledialog.askstring("New Project", "Enter project name:")
        if not name:
            return
        
        if name in self.config_manager.get_all_projects():
            messagebox.showerror("Error", f"Project '{name}' already exists.")
            return
        
        result = self.config_manager.add_project(name, None, 2, [])
        if result:
            # Update combobox values
            projects = list(self.config_manager.get_all_projects().keys())
            self.project_combobox['values'] = projects
            self.project_var.set(name)
            self.load_project(name)
            messagebox.showinfo("Success", f"Project '{name}' added successfully.")
        else:
            messagebox.showerror("Error", f"Failed to add project '{name}'.")
    
    def delete_project(self):
        """Delete the selected project"""
        project_name = self.project_var.get()
        if not project_name:
            return
        
        if messagebox.askyesno("Confirm Delete", f"Are you sure you want to delete project '{project_name}'?"):
            result = self.config_manager.delete_project(project_name)
            if result:
                # Update combobox values
                projects = list(self.config_manager.get_all_projects().keys())
                self.project_combobox['values'] = projects
                if projects:
                    self.project_var.set(projects[0])
                    self.load_project(projects[0])
                else:
                    # Clear the frame
                    for widget in self.project_details_frame.winfo_children():
                        widget.destroy()
                messagebox.showinfo("Success", f"Project '{project_name}' deleted successfully.")
            else:
                messagebox.showerror("Error", f"Failed to delete project '{project_name}'.")
    
    def add_new_color(self):
        """Add a new color"""
        name = simpledialog.askstring("New Color", "Enter color name:")
        if not name:
            return
        
        if name in self.config_manager.get_all_colors():
            messagebox.showerror("Error", f"Color '{name}' already exists.")
            return
        
        # Default HSV ranges for a new color
        h_range = [0, 10]
        s_range = [100, 255]
        v_range = [100, 255]
        
        result = self.config_manager.add_color(name, h_range, s_range, v_range)
        if result:
            # Update combobox values
            colors = list(self.config_manager.get_all_colors().keys())
            self.color_combobox['values'] = colors
            self.color_var.set(name)
            self.load_color(name)
            messagebox.showinfo("Success", f"Color '{name}' added successfully.")
        else:
            messagebox.showerror("Error", f"Failed to add color '{name}'.")
    
    def delete_color(self):
        """Delete the selected color"""
        color_name = self.color_var.get()
        if not color_name:
            return
        
        # Check if any projects are using this color
        projects_using_color = []
        for name, project in self.config_manager.get_all_projects().items():
            if project["color"] == color_name:
                projects_using_color.append(name)
        
        if projects_using_color:
            messagebox.showerror("Error", f"Cannot delete color '{color_name}' because it is used by projects: {', '.join(projects_using_color)}")
            return
        
        if messagebox.askyesno("Confirm Delete", f"Are you sure you want to delete color '{color_name}'?"):
            result = self.config_manager.delete_color(color_name)
            if result:
                # Update combobox values
                colors = list(self.config_manager.get_all_colors().keys())
                self.color_combobox['values'] = colors
                if colors:
                    self.color_var.set(colors[0])
                    self.load_color(colors[0])
                else:
                    # Clear the frame
                    for widget in self.color_details_frame.winfo_children():
                        widget.destroy()
                messagebox.showinfo("Success", f"Color '{color_name}' deleted successfully.")
            else:
                messagebox.showerror("Error", f"Failed to delete color '{color_name}'.")
    
    def browse_model_path(self):
        """Browse for YOLO model path"""
        path = filedialog.askopenfilename(
            title="Select YOLO Model",
            filetypes=[("PyTorch Models", "*.pt"), ("All Files", "*.*")]
        )
        if path:
            self.model_path_var.set(path)
    
    def browse_db_path(self):
        """Browse for database path"""
        path = filedialog.asksaveasfilename(
            title="Select Database Path",
            filetypes=[("SQLite Database", "*.db"), ("All Files", "*.*")],
            defaultextension=".db"
        )
        if path:
            self.db_path_var.set(path)
    
    def save_all_changes(self):
        """Save all configuration changes"""
        # Update model config
        self.config_manager.update_model_config(
            path=self.model_path_var.get(),
            confidence=self.confidence_var.get()
        )
        
        # Update camera config
        self.config_manager.update_camera_config(
            capture_shape=[self.capture_width_var.get(), self.capture_height_var.get()],
            resize_shape=[self.resize_width_var.get(), self.resize_height_var.get()],
            transform={"vflip": self.vflip_var.get(), "hflip": self.hflip_var.get()}
        )
        
        # Update barcode config
        self.config_manager.update_barcode_config(
            length=self.barcode_length_var.get(),
            max_rotation_angle=self.max_angle_var.get(),
            rotation_step=self.step_var.get()
        )
        
        # Update database config
        self.config_manager.update_database_config(
            path=self.db_path_var.get(),
            auto_backup=self.auto_backup_var.get(),
            backup_interval_days=self.backup_interval_var.get()
        )
            
        # Save API settings if the tab exists
        if hasattr(self, 'api_settings'):
            self.api_settings.save_settings()
        messagebox.showinfo("Success", "All configuration changes saved successfully.")
    
    def import_config(self):
        """Import configuration from file"""
        path = filedialog.askopenfilename(
            title="Import Configuration",
            filetypes=[("JSON Files", "*.json"), ("All Files", "*.*")]
        )
        if path:
            result = self.config_manager.import_config(path)
            if result:
                messagebox.showinfo("Success", "Configuration imported successfully.")
                # Reload the UI
                self.create_widgets()
            else:
                messagebox.showerror("Error", "Failed to import configuration.")
    
    def export_config(self):
        """Export configuration to file"""
        path = filedialog.asksaveasfilename(
            title="Export Configuration",
            filetypes=[("JSON Files", "*.json"), ("All Files", "*.*")],
            defaultextension=".json"
        )
        if path:
            result = self.config_manager.export_config(path)
            if result:
                messagebox.showinfo("Success", "Configuration exported successfully.")
            else:
                messagebox.showerror("Error", "Failed to export configuration.")
    
    def backup_database(self):
        """Perform manual database backup"""
        # This requires an instance of DatabaseLogger
        from database_logger import DatabaseLogger
        
        try:
            db_logger = DatabaseLogger(self.config_manager)
            result = db_logger._backup_database()
            messagebox.showinfo("Success", "Database backed up successfully.")
        except Exception as e:
            messagebox.showerror("Error", f"Failed to backup database: {e}")
    
    def export_database(self):
        """Export database data"""
        # This requires an instance of DatabaseLogger
        from database_logger import DatabaseLogger
        
        path = filedialog.asksaveasfilename(
            title="Export Database Data",
            filetypes=[("JSON Files", "*.json"), ("All Files", "*.*")],
            defaultextension=".json"
        )
        if path:
            try:
                db_logger = DatabaseLogger(self.config_manager)
                result = db_logger.export_data(path)
                if result:
                    messagebox.showinfo("Success", "Database data exported successfully.")
                else:
                    messagebox.showerror("Error", "Failed to export database data.")
            except Exception as e:
                messagebox.showerror("Error", f"Failed to export database data: {e}")
    
    def view_statistics(self):
        """Open statistics viewer"""
        messagebox.showinfo("Not Implemented", "Statistics viewer not implemented yet.")


if __name__ == "__main__":
    # For testing the module directly
    from tkinter import simpledialog
    
    root = tk.Tk()
    root.title("YOLO Detection System Configuration")
    root.geometry("800x600")
    
    config_manager = ConfigManager()
    editor = ConfigEditor(root, config_manager)
    editor.pack(fill='both', expand=True)
    
    root.mainloop()