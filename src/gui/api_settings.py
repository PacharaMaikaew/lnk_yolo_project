#src/gui/api_settings.py
import tkinter as tk
from tkinter import ttk, messagebox
import os
import sys
import threading

# Add parent directory to path for imports
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

class ProjectMappingFrame(ttk.Frame):
    """Frame for mapping API project names to internal configurations"""
    
    def __init__(self, parent, config_manager, api_client=None):
        super().__init__(parent, padding=10)
        self.parent = parent
        self.config_manager = config_manager
        self.api_client = api_client
        
        # Get current API configuration with mappings
        self.api_config = self.config_manager.get_api_config()
        self.project_mappings = self.api_config.get('project_mappings', {})
        
        # Get available projects and colors for selection
        self.available_projects = list(self.config_manager.get_all_projects().keys())
        self.available_colors = list(self.config_manager.get_all_colors().keys()) + ["None"]
        
        # Create widgets
        self.create_widgets()
    
    def create_widgets(self):
        """Create mapping widgets"""
        # Header label
        ttk.Label(self, text="API Project Mappings", font=('', 11, 'bold')).pack(anchor="w", pady=(0, 5))
        
        # Help text
        help_text = ("Map API project names (e.g., 'LDL01E-221735LF') to internal project configurations. "
                    "When a barcode is scanned and the API returns a project, these mappings determine "
                    "how it's interpreted by the inspection system.")
        help_label = ttk.Label(self, text=help_text, wraplength=600, justify='left')
        help_label.pack(fill="x", pady=(0, 10))
        
        # Controls frame
        control_frame = ttk.Frame(self)
        control_frame.pack(fill="x", pady=5)
        
        # API Project Name Entry
        ttk.Label(control_frame, text="API Project Name:").grid(row=0, column=0, sticky="w", padx=5, pady=5)
        self.api_project_var = tk.StringVar()
        self.api_project_entry = ttk.Entry(control_frame, textvariable=self.api_project_var, width=30)
        self.api_project_entry.grid(row=0, column=1, sticky="ew", padx=5, pady=5)
        
        # Local Project Selector
        ttk.Label(control_frame, text="Map to Project:").grid(row=1, column=0, sticky="w", padx=5, pady=5)
        self.local_project_var = tk.StringVar()
        self.local_project_combo = ttk.Combobox(control_frame, textvariable=self.local_project_var, 
                                             values=self.available_projects, width=30)
        self.local_project_combo.grid(row=1, column=1, sticky="ew", padx=5, pady=5)
        
        # Or create custom configuration
        ttk.Label(control_frame, text="Or Create Custom Configuration:").grid(row=2, column=0, columnspan=2, 
                                                                           sticky="w", padx=5, pady=(10, 5))
        
        # Color selection
        ttk.Label(control_frame, text="Color:").grid(row=3, column=0, sticky="w", padx=5, pady=5)
        self.color_var = tk.StringVar(value="None")
        self.color_combo = ttk.Combobox(control_frame, textvariable=self.color_var, 
                                      values=self.available_colors, width=20)
        self.color_combo.grid(row=3, column=1, sticky="w", padx=5, pady=5)
        
        # Label count
        ttk.Label(control_frame, text="Label Count:").grid(row=4, column=0, sticky="w", padx=5, pady=5)
        self.label_count_var = tk.IntVar(value=2)
        self.label_count_spin = ttk.Spinbox(control_frame, from_=0, to=10, textvariable=self.label_count_var, width=5)
        self.label_count_spin.grid(row=4, column=1, sticky="w", padx=5, pady=5)
        
        # Spacer count
        ttk.Label(control_frame, text="Spacer Count:").grid(row=5, column=0, sticky="w", padx=5, pady=5)
        self.spacer_count_var = tk.IntVar(value=3)
        self.spacer_count_spin = ttk.Spinbox(control_frame, from_=0, to=10, textvariable=self.spacer_count_var, width=5)
        self.spacer_count_spin.grid(row=5, column=1, sticky="w", padx=5, pady=5)
        
        # Add/Update button
        self.add_btn = ttk.Button(control_frame, text="Add/Update Mapping", command=self.add_mapping)
        self.add_btn.grid(row=6, column=1, sticky="e", padx=5, pady=5)
        
        # Configure grid
        control_frame.columnconfigure(1, weight=1)
        
        # Create mappings list frame
        mappings_frame = ttk.LabelFrame(self, text="Current Mappings")
        mappings_frame.pack(fill="both", expand=True, pady=10)
        
        # Create treeview for mappings
        columns = ("api_project", "mapped_to", "config")
        self.mappings_tree = ttk.Treeview(mappings_frame, columns=columns, show="headings", 
                                       selectmode="browse", height=10)
        
        # Configure columns
        self.mappings_tree.heading("api_project", text="API Project Name")
        self.mappings_tree.heading("mapped_to", text="Mapped To")
        self.mappings_tree.heading("config", text="Configuration")
        
        self.mappings_tree.column("api_project", width=200)
        self.mappings_tree.column("mapped_to", width=150)
        self.mappings_tree.column("config", width=250)
        
        # Add scrollbar
        scrollbar = ttk.Scrollbar(mappings_frame, orient="vertical", command=self.mappings_tree.yview)
        self.mappings_tree.configure(yscrollcommand=scrollbar.set)
        
        # Pack tree and scrollbar
        scrollbar.pack(side="right", fill="y")
        self.mappings_tree.pack(fill="both", expand=True)
        
        # Tree actions
        self.mappings_tree.bind("<Double-1>", self.on_mapping_double_click)
        
        # Add delete button below tree
        ttk.Button(mappings_frame, text="Delete Selected Mapping", 
                  command=self.delete_mapping).pack(side="right", padx=5, pady=5)
        
        # Populate current mappings
        self.refresh_mappings()
    
    def refresh_mappings(self):
        """Refresh the mappings treeview"""
        # Clear tree
        for item in self.mappings_tree.get_children():
            self.mappings_tree.delete(item)
            
        # Add current mappings
        for api_project, config in self.project_mappings.items():
            # Determine mapped to text
            if isinstance(config, dict):
                if "mapped_project" in config:
                    mapped_to = config["mapped_project"]
                else:
                    mapped_to = "Custom Config"
                    
                # Format configuration info
                color = config.get("color", "None")
                if color is None:
                    color = "None"
                    
                label_count = config.get("label_count", 2)
                spacer_count = config.get("spacer_count", 3)
                
                config_text = f"Color: {color}, Labels: {label_count}, Spacers: {spacer_count}"
            else:
                mapped_to = str(config)
                config_text = "Unknown"
            
            # Add to tree
            self.mappings_tree.insert("", "end", values=(api_project, mapped_to, config_text))
    
    def add_mapping(self):
        """Add or update a mapping"""
        api_project = self.api_project_var.get().strip()
        if not api_project:
            messagebox.showerror("Error", "Please enter an API project name.")
            return
        
        # Check if we're mapping to an existing project or creating custom config
        local_project = self.local_project_var.get()
        if local_project:
            # Get configuration from existing project
            project_data = self.config_manager.get_all_projects().get(local_project, {})
            
            # Create a copy and add reference to original project
            config = project_data.copy()
            config["mapped_project"] = local_project
            
        else:
            # Create custom configuration
            color = self.color_var.get()
            if color == "None":
                color = None
                
            config = {
                "color": color,
                "label_count": self.label_count_var.get(),
                "spacer_count": self.spacer_count_var.get(),
                "mapped_project": "Custom Config"
            }
        
        # Update mapping
        if 'project_mappings' not in self.api_config:
            self.api_config['project_mappings'] = {}
            
        self.api_config['project_mappings'][api_project] = config
        self.project_mappings = self.api_config['project_mappings']
        
        # Update API client if available
        if self.api_client:
            self.api_client.add_project_mapping(api_project, config)
        
        # Refresh view
        self.refresh_mappings()
        
        # Clear form
        self.api_project_var.set("")
        self.local_project_var.set("")
        self.color_var.set("None")
        self.label_count_var.set(2)
        self.spacer_count_var.set(3)
        
        messagebox.showinfo("Success", f"Mapping added for '{api_project}'")
    
    def on_mapping_double_click(self, event):
        """Handle double click on mapping"""
        selection = self.mappings_tree.selection()
        if not selection:
            return
            
        item = self.mappings_tree.item(selection[0])
        api_project = item['values'][0]
        
        # Load mapping into form
        config = self.project_mappings.get(api_project, {})
        
        self.api_project_var.set(api_project)
        
        if isinstance(config, dict):
            mapped_project = config.get("mapped_project", "")
            
            if mapped_project and mapped_project != "Custom Config" and mapped_project in self.available_projects:
                self.local_project_var.set(mapped_project)
                # Clear custom config
                self.color_var.set("None")
                self.label_count_var.set(2)
                self.spacer_count_var.set(3)
            else:
                self.local_project_var.set("")
                # Set custom config
                color = config.get("color", None)
                self.color_var.set(color if color else "None")
                self.label_count_var.set(config.get("label_count", 2))
                self.spacer_count_var.set(config.get("spacer_count", 3))
    
    def delete_mapping(self):
        """Delete selected mapping"""
        selection = self.mappings_tree.selection()
        if not selection:
            messagebox.showinfo("Info", "Please select a mapping to delete.")
            return
            
        item = self.mappings_tree.item(selection[0])
        api_project = item['values'][0]
        
        if messagebox.askyesno("Confirm Delete", f"Delete mapping for '{api_project}'?"):
            if api_project in self.project_mappings:
                del self.project_mappings[api_project]
                self.refresh_mappings()
                messagebox.showinfo("Success", f"Mapping for '{api_project}' deleted.")
    
    def save_mappings(self):
        """Save mappings to configuration"""
        # Update API config with current mappings
        self.api_config['project_mappings'] = self.project_mappings
        return True

class APISettingsFrame(ttk.Frame):
    """Frame for configuring API settings"""
    
    def __init__(self, parent, config_manager):
        super().__init__(parent, padding=10)
        self.parent = parent
        self.config_manager = config_manager
        
        # Load current API configuration
        self.api_config = self.config_manager.get_api_config()
        
        # Create main container - a basic scrollable frame
        # Create the outer container frame
        container = ttk.Frame(self)
        container.pack(fill="both", expand=True)
        
        # Create a canvas
        self.canvas = tk.Canvas(container)
        self.canvas.pack(side="left", fill="both", expand=True)
        
        # Add a scrollbar
        scrollbar = ttk.Scrollbar(container, orient="vertical", command=self.canvas.yview)
        scrollbar.pack(side="right", fill="y")
        
        # Configure the canvas
        self.canvas.configure(yscrollcommand=scrollbar.set)
        
        # Create a frame inside the canvas
        self.content_frame = ttk.Frame(self.canvas)
        self.canvas_window = self.canvas.create_window((0, 0), window=self.content_frame, anchor="nw")
        
        # Update scrollregion when frame size changes
        self.content_frame.bind("<Configure>", self._on_frame_configure)
        
        # Ensure the canvas also resizes horizontally with the window
        self.canvas.bind("<Configure>", self._on_canvas_configure)
        
        # Set up mouse wheel scrolling
        self._bind_mousewheel(self.canvas)

        self.report_results_var = tk.BooleanVar(value=self.api_config.get('report_results', False))

        # Create the widgets within the content frame
        self.create_widgets()
    
    def _on_frame_configure(self, event):
        """Update scroll region when the inner frame changes size"""
        self.canvas.configure(scrollregion=self.canvas.bbox("all"))
    
    def _on_canvas_configure(self, event):
        """Resize the inner frame when the canvas changes size"""
        # Set the frame width to match the canvas width
        self.canvas.itemconfig(self.canvas_window, width=event.width)
    
    def _bind_mousewheel(self, widget):
        """Bind mouse wheel events to scroll the canvas"""
        # Different operating systems use different bindings
        widget.bind("<MouseWheel>", self._on_mousewheel)  # Windows
        widget.bind("<Button-4>", self._on_mousewheel_linux)  # Linux scroll up
        widget.bind("<Button-5>", self._on_mousewheel_linux)  # Linux scroll down
    
    def _on_mousewheel(self, event):
        """Handle mousewheel scrolling for Windows"""
        self.canvas.yview_scroll(-1 * (event.delta // 120), "units")
    
    def _on_mousewheel_linux(self, event):
        """Handle mousewheel scrolling for Linux"""
        if event.num == 4:
            self.canvas.yview_scroll(-1, "units")
        elif event.num == 5:
            self.canvas.yview_scroll(1, "units")
    
    def create_widgets(self):
        """Create settings widgets"""
        # Enable API checkbox
        enable_frame = ttk.Frame(self.content_frame)
        enable_frame.pack(fill="x", pady=5)
        
        self.enable_var = tk.BooleanVar(value=self.api_config.get('enabled', False))
        enable_check = ttk.Checkbutton(enable_frame, text="Enable API Integration", 
                                      variable=self.enable_var, command=self.on_enable_toggle)
        enable_check.pack(side="left", pady=5)
        
        # Status indicator
        self.status_var = tk.StringVar(value="Inactive")
        status_label = ttk.Label(enable_frame, textvariable=self.status_var, 
                                width=20, anchor="e")
        status_label.pack(side="right", padx=5)
        
        # API connection details frame
        self.details_frame = ttk.LabelFrame(self.content_frame, text="API Connection Details")
        self.details_frame.pack(fill="x", pady=10, padx=5)
        
        # API URL
        ttk.Label(self.details_frame, text="API URL:").grid(row=0, column=0, sticky="w", padx=5, pady=5)
        self.url_var = tk.StringVar(value=self.api_config.get('api_url', ''))
        url_entry = ttk.Entry(self.details_frame, textvariable=self.url_var, width=40)
        url_entry.grid(row=0, column=1, sticky="ew", padx=5, pady=5)
        
        # Auth endpoint
        ttk.Label(self.details_frame, text="Auth Endpoint:").grid(row=1, column=0, sticky="w", padx=5, pady=5)
        self.auth_var = tk.StringVar(value=self.api_config.get('auth_endpoint', '/auth'))
        auth_entry = ttk.Entry(self.details_frame, textvariable=self.auth_var, width=40)
        auth_entry.grid(row=1, column=1, sticky="ew", padx=5, pady=5)
        
        # Project endpoint
        ttk.Label(self.details_frame, text="Project Endpoint:").grid(row=2, column=0, sticky="w", padx=5, pady=5)
        self.project_var = tk.StringVar(value=self.api_config.get('project_endpoint', '/projects/barcode'))
        project_entry = ttk.Entry(self.details_frame, textvariable=self.project_var, width=40)
        project_entry.grid(row=2, column=1, sticky="ew", padx=5, pady=5)
            
        # Result endpoint - add this
        ttk.Label(self.details_frame, text="Result Endpoint:").grid(row=3, column=0, sticky="w", padx=5, pady=5)
        self.result_endpoint_var = tk.StringVar(value=self.api_config.get('result_endpoint', '/inspection/result'))
        result_entry = ttk.Entry(self.details_frame, textvariable=self.result_endpoint_var, width=40)
        result_entry.grid(row=3, column=1, sticky="ew", padx=5, pady=5)
        
        

        # Authentication frame
        auth_frame = ttk.LabelFrame(self.details_frame, text="Authentication")
        auth_frame.grid(row=4, column=0, columnspan=2, sticky="ew", padx=5, pady=10)
        
        # Username
        ttk.Label(auth_frame, text="Username:").grid(row=0, column=0, sticky="w", padx=5, pady=5)
        self.username_var = tk.StringVar(value=self.api_config.get('username', ''))
        username_entry = ttk.Entry(auth_frame, textvariable=self.username_var, width=30)
        username_entry.grid(row=0, column=1, sticky="ew", padx=5, pady=5)
        
        # Password
        ttk.Label(auth_frame, text="Password:").grid(row=1, column=0, sticky="w", padx=5, pady=5)
        self.password_var = tk.StringVar(value=self.api_config.get('password', ''))
        password_entry = ttk.Entry(auth_frame, textvariable=self.password_var, width=30, show="*")
        password_entry.grid(row=1, column=1, sticky="ew", padx=5, pady=5)
        
        # Cache settings
        cache_frame = ttk.LabelFrame(self.content_frame, text="Cache Settings")
        cache_frame.pack(fill="x", pady=10, padx=5)
        
        ttk.Label(cache_frame, text="Cache Duration (hours):").grid(row=0, column=0, sticky="w", padx=5, pady=5)
        self.cache_var = tk.IntVar(value=self.api_config.get('project_cache_duration', 24))
        cache_spin = ttk.Spinbox(cache_frame, from_=1, to=168, textvariable=self.cache_var, width=5)
        cache_spin.grid(row=0, column=1, sticky="w", padx=5, pady=5)
        # Report Frame
        report_frame = ttk.LabelFrame(self.content_frame, text="Routing Settings")
        report_frame.pack(fill="x", pady=5, padx=5)
        
        ttk.Label(report_frame, text="Inspection Result Reporting:").pack(side="left", padx=5, pady=5)
        ttk.Checkbutton(report_frame, text="Send inspection results to API", 
                    variable=self.report_results_var).pack(side="left", padx=5, pady=5)
        
        # Help text for reporting
        report_help = ttk.Label(report_frame, 
                            text="When enabled, inspection results will be sent to the API when a barcode is scanned.",
                            wraplength=400, font=('', 9, 'italic'))
        report_help.pack(side="left", padx=5, pady=5)
        # Cache management buttons
        ttk.Button(cache_frame, text="Clear API Cache", command=self.clear_cache).grid(
            row=0, column=2, padx=10, pady=5)
        
        # Test connection button
        test_frame = ttk.Frame(self.content_frame)
        test_frame.pack(fill="x", pady=10)
        
        ttk.Button(test_frame, text="Test Connection", command=self.test_connection).pack(
            side="left", padx=5)
        
        # Save button
        ttk.Button(test_frame, text="Save Settings", command=self.save_settings).pack(
            side="right", padx=5)
        
        # Configure column weights
        self.details_frame.columnconfigure(1, weight=1)
        auth_frame.columnconfigure(1, weight=1)
            
        # Add project mapping frame
        self.mapping_frame = ProjectMappingFrame(self.content_frame, self.config_manager, self.api_client)
        self.mapping_frame.pack(fill="both", expand=True, pady=10)

        # Update widget states based on current enable setting
        self.on_enable_toggle()
    
    def on_enable_toggle(self):
        """Enable or disable settings widgets based on checkbox"""
        enabled = self.enable_var.get()
        state = "normal" if enabled else "disabled"
        
        # Update all widgets in the details frame
        for child in self.details_frame.winfo_children():
            try:
                child.configure(state=state)
                
                # If it's a container, also update its children
                if isinstance(child, (ttk.LabelFrame, ttk.Frame)):
                    for subchild in child.winfo_children():
                        subchild.configure(state=state)
            except:
                pass  # Some widgets might not have a state option
        
        # Update status indicator
        if enabled:
            if self.api_config.get('enabled', False):
                self.status_var.set("Configured")
            else:
                self.status_var.set("Not Configured")
        else:
            self.status_var.set("Disabled")
    
    def save_settings(self):
        """Save API settings to configuration"""
        try:
            # Save mappings first
            self.mapping_frame.save_mappings()
            
            # Get updated project mappings
            project_mappings = self.mapping_frame.project_mappings
            
            # Update configuration
            result = self.config_manager.update_api_config(
                enabled=self.enable_var.get(),
                api_url=self.url_var.get(),
                auth_endpoint=self.auth_var.get(),
                project_endpoint=self.project_var.get(),
                username=self.username_var.get(),
                password=self.password_var.get(),
                cache_duration=self.cache_var.get(),
                report_results=self.report_results_var.get()  # Add this line
            )
            
            # Also save project mappings directly
            if 'api' in self.config_manager.config:
                self.config_manager.config['api']['project_mappings'] = project_mappings
                self.config_manager.save_config()
            
            if result:
                messagebox.showinfo("Settings Saved", "API settings saved successfully.")
                
                # Update status
                if self.enable_var.get():
                    self.status_var.set("Configured")
                else:
                    self.status_var.set("Disabled")
                    
                # Reload configuration
                self.api_config = self.config_manager.get_api_config()
            else:
                messagebox.showerror("Error", "Failed to save API settings.")
                
        except Exception as e:
            messagebox.showerror("Error", f"Error saving settings: {e}")
    
    def clear_cache(self):
        """Clear API cache"""
        if self.config_manager.clear_api_cache():
            messagebox.showinfo("Cache Cleared", "API cache has been cleared successfully.")
        else:
            messagebox.showinfo("Not Available", "API cache clearing is only available when API is enabled.")
    
    def test_connection(self):
        """Test API connection"""
        # Show a progress dialog
        progress = tk.Toplevel(self)
        progress.title("Testing Connection")
        progress.geometry("300x100")
        progress.transient(self.parent)
        progress.grab_set()
        
        ttk.Label(progress, text="Testing API connection...").pack(pady=10)
        progress_bar = ttk.Progressbar(progress, mode="indeterminate")
        progress_bar.pack(fill="x", padx=20, pady=10)
        progress_bar.start()
        
        # Collect current settings (without saving)
        test_config = {
            'enabled': True,
            'api_url': self.url_var.get(),
            'auth_endpoint': self.auth_var.get(),
            'project_endpoint': self.project_var.get(),
            'username': self.username_var.get(),
            'password': self.password_var.get(),
            'token_cache_file': self.api_config.get('token_cache_file', 'data/token_cache.json'),
            'project_cache_file': self.api_config.get('project_cache_file', 'data/project_cache.json'),
            'project_cache_duration': self.cache_var.get()
        }
        
        # Run test in a separate thread
        def run_test():
            test_result = False
            error_message = ""
            
            try:
                # Import APIClient
                from api_client import APIClient
                
                # Create temporary client with test settings
                client = APIClient(test_config)
                
                # Test authentication
                test_result = client._authenticate()
                
                if not test_result:
                    error_message = "Authentication failed. Check credentials and API URL."
                
            except Exception as e:
                error_message = str(e)
            
            # Update UI in main thread
            self.after(100, lambda: self.complete_test(progress, test_result, error_message))
        
        # Start the test thread
        threading.Thread(target=run_test, daemon=True).start()
    
    def complete_test(self, progress_dialog, success, error_message=""):
        """Complete the connection test and show results"""
        progress_dialog.destroy()
        
        if success:
            messagebox.showinfo("Connection Test", "API connection successful!")
        else:
            messagebox.showerror("Connection Test Failed", 
                                f"Could not connect to the API.\n\n{error_message}")
    
    @property
    def api_client(self):
        """Get the API client from config manager"""
        return self.config_manager.api_client


if __name__ == "__main__":
    # For testing the module directly
    from config_manager import ConfigManager
    
    root = tk.Tk()
    root.title("API Settings")
    root.geometry("600x500")
    
    config_manager = ConfigManager()
    api_settings = APISettingsFrame(root, config_manager)
    api_settings.pack(fill="both", expand=True)
    
    root.mainloop()